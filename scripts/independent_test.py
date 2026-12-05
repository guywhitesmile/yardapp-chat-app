"""YardApp independent intelligence test runner, used by GitHub Actions in `yardapp-intelligence-testing`.

It runs a fictional test package through YardApp's real pipeline. The import, replay processing, prompts, advanced model and
exports are the same code the app uses (scripts/fictional_dev_test.py and backend/). It works only against the isolated
fictional test database. Results are written unmodified: every failure, omission and question is kept.

  python scripts/independent_test.py --package tests/UT_002 --out results/UT_002 [--repeat-index 1]
"""
import argparse
import asyncio
import hashlib
import inspect
import json
import os
import subprocess
import sys
import time
from datetime import date as Date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fictional_dev_test as fdt  # noqa: E402  (selects the fictional database)
from core import SIM_NOW, db, find_all, local_to_utc, real_now_iso  # noqa: E402
import replay  # noqa: E402

SCHEMA = "yardapp-test-config-v1"
REQUIRED = ("schema", "test_id", "request_id", "authorised_by", "fully_fictional", "no_real_personal_or_confidential_information",
            "period", "groups", "reference_pack", "approved_budget_usd")


def fail(msg: str):
    print(f"REFUSED: {msg}", flush=True)
    sys.exit(2)


def validate(cfg: dict, inputs: str) -> dict:
    extra = sorted(set(os.listdir(os.path.dirname(inputs))) - {"config.json", "inputs"})
    if extra:  # blind testing: expected answers and assessment criteria never travel with a package
        fail(f"a test package may contain only config.json and inputs/; remove {extra}")
    missing = [k for k in REQUIRED if k not in cfg]
    if missing:
        fail(f"config.json is missing {missing}")
    if cfg["schema"] != SCHEMA:
        fail(f"schema must be {SCHEMA}")
    if cfg["fully_fictional"] is not True or cfg["no_real_personal_or_confidential_information"] is not True:
        fail("the package must be declared fully fictional with no real personal or confidential information")
    cap = float(os.environ.get("MAX_BUDGET_USD") or 0)
    b = float(cfg["approved_budget_usd"])
    if b <= 0 or (cap and b > cap):
        fail(f"approved_budget_usd {b} must be > 0 and within the repository limit MAX_BUDGET_USD={cap or 'unset'}")
    p = cfg["period"]
    for k in ("start", "end"):
        Date.fromisoformat(p[k])
    if not 0 <= int(p.get("context_days", 0)) <= 60:
        fail("context_days must be 0-60")
    allowed = [g for g in replay.GROUPS if g != replay.CONFIDENTIAL]
    files = sorted(os.listdir(inputs))
    for f, g in cfg["groups"].items():
        if f not in files:
            fail(f"groups lists {f}, which is not in inputs/")
        if g not in allowed:
            fail(f"{f}: group {g!r} is not a YardApp group; use one of {allowed}")
    unmapped = [f for f in files if f.endswith(".zip") and f not in cfg["groups"]]
    if unmapped:
        fail(f"zip files with no group: {unmapped}")
    if cfg["reference_pack"] not in files:
        fail("reference_pack not found in inputs/")
    for q in cfg.get("ask") or []:
        if not q.get("question"):
            fail("each ask entry needs a question")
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


async def ui_and_ask(cfg: dict, run: dict, out: str):
    """What Henry (trainer) and Accounts would see, from the same route functions the screens call, as at the end of the test."""
    from activities import attention
    from ask import ask, AskIn
    from horses import list_horses, horse_detail
    from ledger import dailies2, accounts_daily, list_ops
    from accounts import list_candidates
    henry = await db.users.find_one({"role": "trainer"}, {"_id": 0})
    acc = await db.users.find_one({"role": "accounts"}, {"_id": 0}) or henry
    if not henry:
        return {"note": "no trainer in the reference pack: Henry's views not exported"}
    clock = run.get("clock") or local_to_utc(f"{cfg['period']['end']}T23:59")
    tok = SIM_NOW.set(datetime.fromisoformat(clock))
    files = {}
    try:
        end = Date.fromisoformat(cfg["period"]["end"])
        days = cfg.get("ui_dates") or [d.isoformat() for d in (Date.fromisoformat(cfg["period"]["start"]) + timedelta(n)
                                                                 for n in range((end - Date.fromisoformat(cfg["period"]["start"])).days + 2))]
        for d in days:
            files[f"ui_data/henry_dailies_{d}.json"] = await call(dailies2, henry, date=d)
            files[f"ui_data/accounts_daily_{d}.json"] = await call(accounts_daily, acc, date=d)
        files["ui_data/henry_needs_attention.json"] = await call(attention, henry)
        hs = await call(list_horses, henry)
        files["ui_data/horses.json"] = hs
        for h in hs if isinstance(hs, list) else hs.get("items", []):
            files[f"ui_data/horse_profiles/{h['id']}.json"] = await call(horse_detail, henry, hid=h["id"])
        files["ui_data/accounts_queue_outstanding.json"] = await call(list_candidates, acc, cls="outstanding", limit=1000)
        ops = await call(list_ops, henry)
        ops = ops if isinstance(ops, list) else ops.get("items", [])
        files["ui_data/outstanding_instructions.json"] = {
            "basis": "operations whose state (overall or for any horse) is planned, rescheduled or mixed, as at the end of the test",
            "items": [o for o in ops if o.get("state") in ("planned", "rescheduled", "mixed", "instructed")]}
        answers = []
        for q in cfg.get("ask") or []:
            try:
                res = await call(ask, henry, body=AskIn(question=q["question"], as_of=q.get("as_of_date")))
                answers.append({"question": q["question"], "id": q.get("id"), "as_of_date": q.get("as_of_date"), "answer": res})
            except Exception as e:
                answers.append({"question": q["question"], "id": q.get("id"), "error": str(e)[:300]})
        files["ask/ask_yardapp_answers.json"] = {"asked_as": henry.get("name"), "answers": answers}
    finally:
        SIM_NOW.reset(tok)
    for k, v in files.items():
        os.makedirs(os.path.dirname(os.path.join(out, k)), exist_ok=True)
        open(os.path.join(out, k), "w").write(fdt.dump(v))
    return {"files": sorted(files)}


async def main(a):
    inputs = os.path.join(a.package, "inputs")
    cfg = validate(json.load(open(os.path.join(a.package, "config.json"))), inputs)
    fdt.safe()
    started = real_now_iso()
    label = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}__{cfg['request_id']}__r{a.repeat_index}"
    fdt.OUT = a.out
    out = os.path.join(a.out, label)
    await wipe()
    est, run = await process(cfg, inputs)
    extra = await ui_and_ask(cfg, run, out)
    await fdt.export(argparse.Namespace(label=label))
    from ai import DEFAULT_TIERS, PROMPT_VERSION
    from core import get_config
    manifest = {"schema": "yardapp-test-result-v1", "test_id": cfg["test_id"], "request_id": cfg["request_id"], "repeat_index": a.repeat_index,
                "status": run["status"], "paused_reason": run.get("paused_reason"), "messages_done": run.get("done"), "messages_failed": run.get("failed"),
                "calculated_spend_usd": run.get("spent_usd"), "approved_budget_usd": cfg["approved_budget_usd"], "estimate": est,
                "app_version": os.environ.get("YARDAPP_VERSION"), "app_commit": app_commit(), "prompt_version": PROMPT_VERSION,
                "model_configuration": {"tiers": {**DEFAULT_TIERS, **(await get_config("ai_models", {}) or {})}, "routing": "advanced_only",
                                        "provider_route": "direct provider API" if os.environ.get("ANTHROPIC_API_KEY") else "Emergent gateway"},
                "dataset": sha_inputs(inputs), "config_sha256": hashlib.sha256(open(os.path.join(a.package, "config.json"), "rb").read()).hexdigest(),
                "started_at": started, "finished_at": real_now_iso(), "runner": {k: os.environ.get(k) for k in ("GITHUB_RUN_ID", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY")},
                "ui_data": extra, "data_class": "fictional_test", "unmodified": True}
    open(os.path.join(out, "manifest.json"), "w").write(fdt.dump(manifest))
    print(json.dumps({"result_dir": out, "status": run["status"], "spent": run.get("spent_usd")}), flush=True)
    if a.github_output:
        with open(a.github_output, "a") as f:
            f.write(f"result_dir={out}\nlabel={label}\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeat-index", type=int, default=1)
    ap.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    asyncio.run(main(ap.parse_args()))
