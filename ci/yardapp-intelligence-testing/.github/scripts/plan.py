"""Plans test executions: validates every requested config BEFORE any job is created, pins the app version to an immutable
commit SHA, and records a claim for each execution on main, so a request is never executed twice by accident. This covers
interrupted runs and failed publication; a deliberate re-run uses a new request_id or a manual run with force.

Submission routes:
- push to main that changes tests/<ID>/config.json;
- push to a branch submit/<anything> whose changes, compared with main, are only inside ONE tests/<ID>/ folder. The package is
  read from that exact commit; nothing needs merging, and results are published to main;
- manual "Run workflow" with test_id, repeats and force.
"""
import json
import math
import os
import re
import subprocess
import sys

SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,99}$")


class Bad(Exception):
    pass


def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout


def money(v, what):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise Bad(f"{what} must be a number")
    if not math.isfinite(f) or f <= 0:
        raise Bad(f"{what} must be a finite positive number")
    return f


def check(cfg: dict, tid: str, env: dict, repeats: int) -> dict:
    if cfg.get("schema") != "yardapp-test-config-v1":
        raise Bad("schema must be yardapp-test-config-v1")
    if cfg.get("test_id") != tid:
        raise Bad("test_id must equal the folder name")
    if not isinstance(cfg.get("request_id"), str) or not SAFE_ID.match(cfg["request_id"]):
        raise Bad("request_id must be 1-64 characters: letters, digits, '_', '-', '.'")
    if cfg.get("fully_fictional") is not True or cfg.get("no_real_personal_or_confidential_information") is not True:
        raise Bad("the package must be declared fully fictional")
    if not isinstance(cfg.get("authorised_by"), str) or len(cfg["authorised_by"].strip()) < 3:
        raise Bad("authorised_by is required")
    ver = cfg.get("app_version") or "main"
    if not isinstance(ver, str) or not SAFE_REF.match(ver) or ".." in ver:
        raise Bad("app_version must be a branch, tag or commit")
    per = money(cfg.get("approved_budget_usd"), "approved_budget_usd (per repeat)")
    if per > money(env.get("MAX_BUDGET_USD"), "repository variable MAX_BUDGET_USD"):
        raise Bad("approved_budget_usd exceeds MAX_BUDGET_USD")
    if repeats < 1 or repeats > int(env.get("MAX_REPEATS") or 10):
        raise Bad(f"repeats must be 1-{env.get('MAX_REPEATS') or 10}")
    if repeats > 1:
        total = money(cfg.get("approved_total_budget_usd"), "approved_total_budget_usd (required when repeats > 1)")
        if total < per * repeats:
            raise Bad("approved_total_budget_usd is below approved_budget_usd x repeats")
        if total > money(env.get("MAX_TOTAL_BUDGET_USD"), "repository variable MAX_TOTAL_BUDGET_USD (required when repeats > 1)"):
            raise Bad("approved_total_budget_usd exceeds MAX_TOTAL_BUDGET_USD")
    if not isinstance(cfg.get("screenshots", False), bool):
        raise Bad("screenshots must be true or false")
    return cfg


def resolve(ver: str, env: dict) -> str:
    """The immutable commit of yardapp for a branch, tag or commit."""
    if re.fullmatch(r"[0-9a-f]{40}", ver):
        return ver
    url = f"https://x-access-token:{env['YARDAPP_READ_TOKEN']}@github.com/{env['GITHUB_REPOSITORY_OWNER']}/yardapp.git"
    out = subprocess.run(["git", "ls-remote", url, ver, f"{ver}^{{}}"], capture_output=True, text=True).stdout.split("\n")
    refs = {ln.split("\t")[1]: ln.split("\t")[0] for ln in out if "\t" in ln}
    sha = refs.get(f"refs/tags/{ver}^{{}}") or refs.get(f"refs/tags/{ver}") or refs.get(f"refs/heads/{ver}")
    if not sha:
        raise Bad(f"app_version {ver!r} not found in yardapp")
    return sha


def days(cfg):
    from datetime import date, timedelta
    s, e = date.fromisoformat(cfg["period"]["start"]), date.fromisoformat(cfg["period"]["end"])
    return ",".join(cfg.get("ui_dates") or [(s + timedelta(n)).isoformat() for n in range((e - s).days + 2)])


def requested(env: dict) -> tuple[list, str, bool, str]:
    """[(test_id, repeats_override)], the commit the package is read from, force flag, and the submission ref."""
    ev, ref, sha = env.get("EVENT"), env.get("GITHUB_REF_NAME", ""), env.get("GITHUB_SHA")
    if ev == "workflow_dispatch":
        tid = env.get("INPUT_TEST") or ""
        if not SAFE_ID.match(tid):
            raise Bad("test_id must be a folder name under tests/")
        return [(tid, int(env.get("INPUT_REPEATS") or 0))], sha, env.get("INPUT_FORCE") == "true", ref
    if ref.startswith("submit/"):
        changed = [p for p in git("diff", "--name-only", f"origin/main...{sha}").split() if p]
        ids = {p.split("/")[1] for p in changed if p.startswith("tests/") and p.count("/") >= 2}
        if not changed or len(ids) != 1 or any(not p.startswith(f"tests/{next(iter(ids))}/") for p in changed):
            raise Bad("a submit/ branch may change files in exactly one tests/<TEST_ID>/ folder and nothing else")
        return [(ids.pop(), 0)], sha, False, ref
    changed = git("diff", "--name-only", f"{sha}~1", sha).split()
    return [(t, 0) for t in sorted({p.split("/")[1] for p in changed if p.startswith("tests/") and p.endswith("/config.json") and p.count("/") == 2})], sha, False, ref


def claimed(tid: str, rq: str) -> bool:
    """A request is claimed if a claim file exists on main, or it already appears in the results index (runs before claims existed)."""
    if subprocess.run(["git", "cat-file", "-e", f"origin/main:results/{tid}/claims/{rq}.json"], capture_output=True).returncode == 0:
        return True
    idx = subprocess.run(["git", "show", f"origin/main:results/{tid}/index.json"], capture_output=True, text=True)
    try:
        return idx.returncode == 0 and any(r.get("request_id") == rq for r in json.loads(idx.stdout))
    except ValueError:
        return True  # an unreadable index is treated as claimed: never risk a duplicate execution


def plan(env: dict) -> list:
    tests, sha, force, ref = requested(env)
    jobs = []
    for tid, rep in tests:
        try:
            cfg = json.loads(git("show", f"{sha}:tests/{tid}/config.json"))
        except subprocess.CalledProcessError:
            raise Bad(f"tests/{tid}/config.json not found at {sha}")
        n = rep or cfg.get("repeats", 1)
        if not isinstance(n, int) or isinstance(n, bool):
            raise Bad("repeats must be a whole number")
        check(cfg, tid, env, n)
        if claimed(tid, cfg["request_id"]) and not force:
            print(f"skip {tid}: request_id {cfg['request_id']} was already claimed (change request_id, or run manually with force)", file=sys.stderr)
            continue
        app_sha = resolve(cfg.get("app_version") or "main", env)
        jobs += [{"test_id": tid, "request_id": cfg["request_id"], "repeat_index": i + 1, "app_version": cfg.get("app_version") or "main",
                  "app_sha": app_sha, "package_sha": sha, "submission_ref": ref, "screenshots": bool(cfg.get("screenshots")), "ui_dates": days(cfg),
                  "forced": force} for i in range(n)]
    return jobs


def main():
    env = dict(os.environ)
    try:
        jobs = plan(env)
    except Bad as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        sys.exit(2)
    for t in {(j["test_id"], j["request_id"]) for j in jobs}:
        d = f"results/{t[0]}/claims"
        os.makedirs(d, exist_ok=True)
        js = [j for j in jobs if (j["test_id"], j["request_id"]) == t]
        json.dump({"claimed_by_run": env.get("GITHUB_RUN_ID"), "jobs": js}, open(f"{d}/{t[1]}{'.forced-' + env.get('GITHUB_RUN_ID', '') if js[0]['forced'] else ''}.json", "w"), indent=1)
    with open(env["GITHUB_OUTPUT"], "a") as f:
        f.write(f"jobs={json.dumps(jobs)}\n")
    print(json.dumps(jobs, indent=1))


if __name__ == "__main__":
    main()
