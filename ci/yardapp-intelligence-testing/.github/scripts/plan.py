"""Decides which test executions to start. A push runs each changed tests/<id>/config.json once per repeat, unless its request_id
has already been executed (duplicate protection). A manual dispatch runs the named test again on purpose."""
import json
import os
import subprocess
import sys


def load(tid):
    return json.load(open(f"tests/{tid}/config.json"))


def done(tid):
    p = f"results/{tid}/index.json"
    return {r.get("request_id") for r in (json.load(open(p)) if os.path.exists(p) else [])}


def days(cfg):
    from datetime import date, timedelta
    s, e = date.fromisoformat(cfg["period"]["start"]), date.fromisoformat(cfg["period"]["end"])
    return ",".join(cfg.get("ui_dates") or [(s + timedelta(n)).isoformat() for n in range((e - s).days + 2)])


ev = os.environ.get("EVENT")
if ev == "workflow_dispatch":
    tests, forced = [os.environ["INPUT_TEST"]], True
else:
    diff = subprocess.run(["git", "diff", "--name-only", "HEAD~1", "HEAD"], capture_output=True, text=True).stdout.split()
    tests, forced = sorted({p.split("/")[1] for p in diff if p.startswith("tests/") and p.endswith("/config.json")}), False
jobs = []
for t in tests:
    if not os.path.exists(f"tests/{t}/config.json"):
        print(f"skip {t}: no config.json", file=sys.stderr)
        continue
    cfg = load(t)
    if not forced and cfg.get("request_id") in done(t):
        print(f"skip {t}: request_id {cfg.get('request_id')} already executed (change request_id to run again)", file=sys.stderr)
        continue
    n = int(os.environ.get("INPUT_REPEATS") or 0) if forced else int(cfg.get("repeats") or 1)
    n = max(1, n or int(cfg.get("repeats") or 1))
    if n > int(os.environ.get("MAX_REPEATS") or 10):
        sys.exit(f"{t}: {n} repeats is above MAX_REPEATS")
    jobs += [{"test_id": t, "request_id": cfg["request_id"], "repeat_index": i + 1, "app_version": cfg.get("app_version") or "main",
              "screenshots": bool(cfg.get("screenshots")), "ui_dates": days(cfg)} for i in range(n)]
with open(os.environ["GITHUB_OUTPUT"], "a") as f:
    f.write(f"jobs={json.dumps(jobs)}\n")
print(json.dumps(jobs, indent=1))
