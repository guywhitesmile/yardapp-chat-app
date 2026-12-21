"""YardApp independent intelligence test runner, used by GitHub Actions in `yardapp-intelligence-testing`.

It runs a fictional test package through YardApp's real pipeline. The import, replay processing, prompts, advanced model and
exports are the same code the app uses (scripts/fictional_dev_test.py and backend/). It works only against the isolated
fictional test database. Results are written unmodified: every failure, omission and question is kept.

Every AI request in an execution (extraction, images, transcription, retries, clarification matching, Ask YardApp) is checked
before it is sent against that execution's approved budget, which is approved_budget_usd per repeat.
The records are exported first, so a later failure (screens, Ask, screenshots) never loses them. Any failure makes the
execution "incomplete", with the reason.

  python scripts/independent_test.py --package tests/UT_002 --out results/UT_002 [--repeat-index 1]
"""
import argparse
import asyncio
import hashlib
import inspect
import json
import math
import os
import re
import subprocess
import sys
import time
import traceback
from datetime import date as Date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fictional_dev_test as fdt  # noqa: E402  (selects the fictional database)
from core import SIM_NOW, db, find_all, local_to_utc, real_now_iso, PERMS as ROLE_PERMS  # noqa: E402
import replay  # noqa: E402

SCHEMA = "yardapp-test-config-v1"
REQUIRED = ("schema", "test_id", "request_id", "authorised_by", "fully_fictional", "no_real_personal_or_confidential_information",
            "period", "groups", "reference_pack", "approved_budget_usd")
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SAFE_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.()&+-]{0,120}$")


class Refused(Exception):
    pass


def money(v, what: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise Refused(f"{what} must be a number")
    if not math.isfinite(f) or f <= 0:
        raise Refused(f"{what} must be a finite positive number")
    return f


def validate(cfg: dict, inputs: str, env: dict | None = None) -> dict:
    env = os.environ if env is None else env
    pkg = os.path.dirname(inputs)
    extra = sorted(set(os.listdir(pkg)) - {"config.json", "inputs"})
    if extra:  # blind testing: expected answers and assessment criteria never travel with a package
        raise Refused(f"a test package may contain only config.json and inputs/; remove {extra}")
    missing = [k for k in REQUIRED if k not in cfg]
    if missing:
        raise Refused(f"config.json is missing {missing}")
    if cfg["schema"] != SCHEMA:
        raise Refused(f"schema must be {SCHEMA}")
    for k in ("test_id", "request_id"):
        if not isinstance(cfg[k], str) or not SAFE_ID.match(cfg[k]):
            raise Refused(f"{k} must be 1-64 characters: letters, digits, '_', '-', '.', starting with a letter or digit")
    if cfg["test_id"] != os.path.basename(os.path.normpath(pkg)):
        raise Refused("test_id must equal the package folder name")
    if cfg["fully_fictional"] is not True or cfg["no_real_personal_or_confidential_information"] is not True:
        raise Refused("the package must be declared fully fictional with no real personal or confidential information")
    per = money(cfg["approved_budget_usd"], "approved_budget_usd (per repeat)")
    cap = money(env.get("MAX_BUDGET_USD"), "repository variable MAX_BUDGET_USD")
    if per > cap:
        raise Refused(f"approved_budget_usd {per} (per repeat) exceeds MAX_BUDGET_USD {cap}")
    reps = cfg.get("repeats", 1)
    if not isinstance(reps, int) or isinstance(reps, bool) or reps < 1:
        raise Refused("repeats must be a whole number of at least 1")
    if reps > 1:
        total = money(cfg.get("approved_total_budget_usd"), "approved_total_budget_usd (required when repeats > 1)")
        if total < per * reps:
            raise Refused(f"approved_total_budget_usd {total} is below approved_budget_usd x repeats ({per * reps})")
        tcap = money(env.get("MAX_TOTAL_BUDGET_USD"), "repository variable MAX_TOTAL_BUDGET_USD (required when repeats > 1)")
        if total > tcap:
            raise Refused(f"approved_total_budget_usd {total} exceeds MAX_TOTAL_BUDGET_USD {tcap}")
    p = cfg["period"]
    try:
        s, e = Date.fromisoformat(p["start"]), Date.fromisoformat(p["end"])
    except (KeyError, TypeError, ValueError):
        raise Refused("period.start and period.end must be YYYY-MM-DD")
    if e < s or (e - s).days > 62:
        raise Refused("period must run forwards and cover at most 63 days")
    cd = p.get("context_days", 0)
    if not isinstance(cd, int) or not 0 <= cd <= 60:
        raise Refused("context_days must be a whole number 0-60")
    allowed = [g for g in replay.GROUPS if g != replay.CONFIDENTIAL]
    files = sorted(os.listdir(inputs))
    for f in [*cfg["groups"], cfg["reference_pack"]]:
        if not isinstance(f, str) or not SAFE_FILE.match(f) or ".." in f:
            raise Refused(f"unsafe file name {f!r}")
    for f, g in cfg["groups"].items():
        if f not in files:
            raise Refused(f"groups lists {f}, which is not in inputs/")
        if g not in allowed:
            raise Refused(f"{f}: group {g!r} is not a YardApp group; use one of {allowed}")
    unmapped = [f for f in files if f.endswith(".zip") and f not in cfg["groups"]]
    if unmapped:
        raise Refused(f"zip files with no group: {unmapped}")
    if cfg["reference_pack"] not in files:
        raise Refused("reference_pack not found in inputs/")
    for q in cfg.get("ask") or []:
        if not isinstance(q, dict) or not isinstance(q.get("question"), str) or not q["question"].strip():
            raise Refused("each ask entry needs a question")
        if q.get("as_of_date"):
            Date.fromisoformat(q["as_of_date"])
    return cfg


def sha_inputs(inputs: str) -> dict:
    per = {f: hashlib.sha256(open(os.path.join(inputs, f), "rb").read()).hexdigest() for f in sorted(os.listdir(inputs))}
    return {"files": per, "dataset_sha256": hashlib.sha256(json.dumps(per, sort_keys=True).encode()).hexdigest()}


def app_commit() -> str | None:
    if os.environ.get("YARDAPP_COMMIT"):
        return os.environ["YARDAPP_COMMIT"]
    try:
        return subprocess.check_output(["git", "-C", HERE, "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return None


async def wipe():
    fdt.safe()
    for c in await db.list_collection_names():
        await db[c].delete_many({})


async def call(fn, member, **kw):
    """Calls an API route function exactly as the app's screens do, with the given user."""
    args = {}
    for n, prm in inspect.signature(fn).parameters.items():
        if n in kw:
            args[n] = kw[n]
        elif n == "member":
            args[n] = member
        elif prm.default is not inspect.Parameter.empty:
            d = prm.default
            args[n] = getattr(d, "default", d)
    return await fn(**args)


async def process(cfg: dict, inputs: str):
    await db.config.update_one({"key": "ai_routing"}, {"$set": {"key": "ai_routing", "value": "advanced_only"}}, upsert=True)
    await replay.fictional_declaration(replay.DeclarationIn(
        approved_by=cfg["authorised_by"], review_ref=cfg.get("dataset_review_ref") or f"{cfg['test_id']} / {cfg['request_id']}",
        fully_fictional=True, no_real_personal_or_confidential_information=True), fdt.DEV)
    pack = replay.pack_from_xlsx(open(os.path.join(inputs, cfg["reference_pack"]), "rb").read())
    pack["notes"] = f"{pack.get('notes') or ''} | approved_by set from config.authorised_by (original value: {pack.get('approved_by')!r})"
    pack["approved_by"], pack["approved_at"] = cfg["authorised_by"], real_now_iso()
    print("reference:", await replay.load_reference(fdt.DEV, pack, sample=False), flush=True)
    for f, g in sorted(cfg["groups"].items()):
        r = await replay.import_export(fdt.DEV, f, open(os.path.join(inputs, f), "rb").read(), g, sample=False)
        await db.replay_imports.update_one({"id": r["id"]}, {"$set": {"dataset_class": "fictional_test", "independent_runner": True}})
        print("import:", f, "->", g, {k: r.get(k) for k in ("messages", "new", "attachments", "missing")}, flush=True)
    p = cfg["period"]
    groups = sorted(set(cfg["groups"].values()))
    body = {"start": p["start"], "end": p["end"], "stage": p.get("stage", "day"), "context_days": int(p.get("context_days", 0)), "groups": groups,
            "approved_cost_usd": float(cfg["approved_budget_usd"])}
    est = await replay.estimate(p["start"], p["end"], groups, {})
    print("estimate:", json.dumps(est, default=str)[:400], flush=True)
    doc = await replay.api_start(body, fdt.DEV)
    rid = doc["id"] if isinstance(doc, dict) and "id" in doc else (await db.replay_runs.find_one({}, sort=[("created_at", -1)]))["id"]
    t0 = time.time()
    while True:
        r = await db.replay_runs.find_one({"id": rid}, {"_id": 0})
        print(f"[{int(time.time() - t0)}s] {r['status']} done={r.get('done')} failed={r.get('failed')} spent=${round(r.get('spent_usd') or 0, 4)}", flush=True)
        if r["status"] != "running":
            return est, r
        await asyncio.sleep(10)


def perms_of(u: dict) -> list:
    return sorted(p for p, roles in ROLE_PERMS.items() if u.get("role") in roles)


def write(out: str, files: dict):
    for k, v in files.items():
        os.makedirs(os.path.dirname(os.path.join(out, k)), exist_ok=True)
        open(os.path.join(out, k), "w").write(fdt.dump(v))


async def ui_views(cfg: dict, clock: str, out: str) -> dict:
    """What each role would see, from the same route functions the screens call, as at the end of the test. An Accounts view is
    only ever produced as a real Accounts user; when the pack has none, it is reported missing rather than shown as someone else."""
    from activities import attention
    from horses import list_horses, horse_detail
    from ledger import dailies2, accounts_daily, list_ops
    from accounts import list_candidates
    henry = await db.users.find_one({"role": "trainer"}, {"_id": 0})
    acc = await db.users.find_one({"role": "accounts"}, {"_id": 0})
    report = {"views": [], "missing_roles": [r for r, u in (("trainer", henry), ("accounts", acc)) if not u], "errors": []}
    end, start = Date.fromisoformat(cfg["period"]["end"]), Date.fromisoformat(cfg["period"]["start"])
    days = cfg.get("ui_dates") or [(start + timedelta(n)).isoformat() for n in range((end - start).days + 2)]
    tok = SIM_NOW.set(datetime.fromisoformat(clock))
    try:
        async def view(path, fn, user, **kw):
            try:
                write(out, {path: await call(fn, user, **kw)})
                report["views"].append({"file": path, "as_user": user.get("name"), "role": user.get("role"), "permissions": perms_of(user)})
            except Exception as e:
                report["errors"].append({"file": path, "error": f"{type(e).__name__}: {str(e)[:300]}"})
        if henry:
            for d in days:
                await view(f"ui_data/henry_dailies_{d}.json", dailies2, henry, date=d)
            await view("ui_data/henry_needs_attention.json", attention, henry)
            hs = await call(list_horses, henry)
            write(out, {"ui_data/horses.json": hs})
            for h in hs if isinstance(hs, list) else hs.get("items", []):
                await view(f"ui_data/horse_profiles/{h['id']}.json", horse_detail, henry, hid=h["id"])
            ops = await call(list_ops, henry)
            ops = ops if isinstance(ops, list) else ops.get("items", [])
            write(out, {"ui_data/outstanding_instructions.json": {
                "basis": "operations whose state (overall or for any horse) is planned, rescheduled or mixed, as at the end of the test",
                "as_user": henry.get("name"), "items": [o for o in ops if o.get("state") in ("planned", "rescheduled", "mixed", "instructed")]}})
        if acc:
            for d in days:
                await view(f"ui_data/accounts_daily_{d}.json", accounts_daily, acc, date=d)
            await view("ui_data/accounts_queue_outstanding.json", list_candidates, acc, cls="outstanding", limit=1000)
    finally:
        SIM_NOW.reset(tok)
    return report


async def ask_questions(cfg: dict, clock: str, run_id: str, out: str) -> dict:
    """Ask YardApp as Henry, inside the same approved budget as the replay. A keyword-fallback answer means the advanced model
    did not answer, so it is an advanced-intelligence failure, never a success."""
    from ai import BUDGET_RUN
    from ask import ask, AskIn
    henry = await db.users.find_one({"role": "trainer"}, {"_id": 0})
    res = {"asked_as": (henry or {}).get("name"), "role": "trainer", "answers": [], "advanced_failures": []}
    if not henry:
        res["error"] = "no trainer in the reference pack: Ask YardApp not run"
        write(out, {"ask/ask_yardapp_answers.json": res})
        return res
    tok, btok = SIM_NOW.set(datetime.fromisoformat(clock)), BUDGET_RUN.set(run_id)
    try:
        for q in cfg.get("ask") or []:
            entry = {"question": q["question"], "id": q.get("id"), "as_of_date": q.get("as_of_date")}
            try:
                a = await call(ask, henry, body=AskIn(question=q["question"], as_of=q.get("as_of_date")))
                entry["answer"] = a
                parser = str((a or {}).get("parser") or "")
                entry["interpreted_by"] = parser or None
                if "fallback" in parser.lower():
                    entry["advanced_intelligence_failure"] = True
                    res["advanced_failures"].append({"id": q.get("id"), "question": q["question"], "reason": parser})
            except Exception as e:
                entry["error"] = f"{type(e).__name__}: {str(e)[:300]}"
                res["advanced_failures"].append({"id": q.get("id"), "question": q["question"], "reason": entry["error"]})
            res["answers"].append(entry)
    finally:
        BUDGET_RUN.reset(btok)
        SIM_NOW.reset(tok)
    write(out, {"ask/ask_yardapp_answers.json": res})
    return res


async def spend(run_id: str | None) -> dict:
    """One total, from every recorded request (failed requests included at their conservative cost)."""
    rows = await find_all("ai_usage", {}, limit=None, proj={"_id": 0, "calc_cost_usd": 1, "ok": 1, "kind": 1, "cache_hit": 1, "model": 1, "provider_model": 1})
    run = await db.replay_runs.find_one({"id": run_id}, {"_id": 0}) if run_id else None
    total = round(sum(r.get("calc_cost_usd") or 0 for r in rows), 6)
    budget = round((run or {}).get("spent_usd") or 0, 6)
    return {"total_calculated_usd": total, "budget_ledger_spent_usd": budget, "consistent": abs(total - budget) < 1e-6,
            "requests": sum(1 for r in rows if not r.get("cache_hit")), "failed_requests": sum(1 for r in rows if r.get("ok") is False),
            "by_kind": {k: round(sum(r.get("calc_cost_usd") or 0 for r in rows if r.get("kind") == k), 6) for k in sorted({r.get("kind") for r in rows})},
            "configured_models": sorted({r["model"] for r in rows if r.get("model")}),
            "provider_reported_models": sorted({r["provider_model"] for r in rows if r.get("provider_model")}),
            "basis": "calculated from provider-reported tokens x configured list prices; failed requests counted conservatively; billed cost not available"}


async def main(a) -> int:
    inputs = os.path.join(a.package, "inputs")
    rq = a.request_id if a.request_id and SAFE_ID.match(a.request_id) else "unvalidated"
    label = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}__{rq}__r{int(a.repeat_index)}"
    out = os.path.join(a.out, label)
    if os.path.exists(out):
        print(f"REFUSED: {out} already exists; results are never overwritten", flush=True)
        return 2
    os.makedirs(out)
    fdt.OUT = a.out
    if a.github_output:
        with open(a.github_output, "a") as f:
            f.write(f"result_dir={out}\nlabel={label}\n")
    m = {"schema": "yardapp-test-result-v1", "repeat_index": a.repeat_index, "test_status": "incomplete", "steps": {}, "failures": [],
         "app_version": os.environ.get("YARDAPP_VERSION"), "app_commit": app_commit(), "submission": {k: os.environ.get(k) for k in ("SUBMISSION_REF", "SUBMISSION_SHA")},
         "started_at": real_now_iso(), "data_class": "fictional_test", "unmodified": True,
         "runner": {k: os.environ.get(k) for k in ("GITHUB_RUN_ID", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY")}}

    def save():
        m["finished_at"] = real_now_iso()
        open(os.path.join(out, "manifest.json"), "w").write(fdt.dump(m))

    def step(name, ok, detail=None):
        m["steps"][name] = {"ok": ok, **({"detail": detail} if detail else {})}
        if not ok:
            m["failures"].append({"step": name, "detail": detail})

    try:
        cfg = validate(json.load(open(os.path.join(a.package, "config.json"))), inputs)
        m.update({"test_id": cfg["test_id"], "request_id": cfg["request_id"], "approved_budget_usd_per_repeat": float(cfg["approved_budget_usd"]),
                  "approved_total_budget_usd": cfg.get("approved_total_budget_usd"), "repeats_requested": cfg.get("repeats", 1),
                  "dataset": sha_inputs(inputs), "config_sha256": hashlib.sha256(open(os.path.join(a.package, "config.json"), "rb").read()).hexdigest()})
        step("validate", True)
    except Exception as e:
        step("validate", False, str(e))
        m["test_status"] = "refused"
        save()
        print(f"REFUSED: {e}", flush=True)
        return 2
    run = {}
    try:
        fdt.safe()
        await wipe()
        est, run = await process(cfg, inputs)
        m.update({"estimate": est, "replay_status": run["status"], "paused_reason": run.get("paused_reason"),
                  "messages_done": run.get("done"), "messages_failed": run.get("failed")})
        step("process", run["status"] == "completed", None if run["status"] == "completed" else f"replay {run['status']}: {run.get('paused_reason')}")
    except Exception as e:
        step("process", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}")
    clock = run.get("clock") or local_to_utc(f"{cfg['period']['end']}T23:59")
    try:  # records first, so nothing processed is lost if a later step fails
        await fdt.export(argparse.Namespace(label=label))
        step("export_records", True)
    except Exception as e:
        step("export_records", False, f"{type(e).__name__}: {e}")
    if run:
        try:
            ask = await ask_questions(cfg, clock, run["id"], out)
            step("ask", not ask["advanced_failures"] and not ask.get("error"),
                 {"advanced_intelligence_failures": ask["advanced_failures"], "error": ask.get("error")} if ask["advanced_failures"] or ask.get("error") else None)
        except Exception as e:
            step("ask", False, f"{type(e).__name__}: {e}")
        try:
            v = await ui_views(cfg, clock, out)
            m["ui_data"] = v
            step("ui_data", not v["errors"] and not v["missing_roles"], {"errors": v["errors"], "missing_roles": v["missing_roles"]} if v["errors"] or v["missing_roles"] else None)
        except Exception as e:
            step("ui_data", False, f"{type(e).__name__}: {e}")
    try:
        from ai import DEFAULT_TIERS, PROMPT_VERSION
        from core import get_config
        m["prompt_version"] = PROMPT_VERSION
        m["model_configuration"] = {"tiers": {**DEFAULT_TIERS, **(await get_config("ai_models", {}) or {})}, "routing": "advanced_only",
                                    "provider_route": "direct provider API" if os.environ.get("ANTHROPIC_API_KEY") else "Emergent gateway"}
        m["expenditure"] = await spend(run.get("id"))
        if run.get("id") and m["expenditure"]["budget_ledger_spent_usd"] > m["approved_budget_usd_per_repeat"] + 1e-9:
            step("budget", False, "spend exceeded the approved per-repeat budget")
        if not m["expenditure"]["consistent"]:
            step("budget_consistency", False, "a request was recorded outside the execution budget")
        try:  # the replay's own AI usage export is rewritten so every file reports the same totals
            write(out, {"ai/ai_usage.json": await find_all("ai_usage", {}, limit=None, proj={"_id": 0}), "ai/ai_usage_summary.json": m["expenditure"]})
        except Exception:
            pass
    except Exception as e:
        step("manifest", False, f"{type(e).__name__}: {e}")
    m["test_status"] = "complete" if not m["failures"] else "incomplete"
    save()
    print(json.dumps({"result_dir": out, "test_status": m["test_status"], "failures": [f["step"] for f in m["failures"]]}), flush=True)
    return 0 if m["test_status"] == "complete" else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeat-index", type=int, default=1)
    ap.add_argument("--request-id", default=os.environ.get("REQUEST_ID"))
    ap.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    sys.exit(asyncio.run(main(ap.parse_args())))
