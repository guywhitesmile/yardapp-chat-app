"""Developer-run fictional test (temporary developer testing mode, authorised by the yard owner on 2026-12-05).

Runs an independently prepared FICTIONAL dataset through YardApp's real pipeline (unchanged prompts and logic) in the
isolated fictional test database ONLY, then writes a results package. It refuses to run against any other database.

  python scripts/fictional_dev_test.py run    --package DIR --label Fictional_Test_001 --date 2026-06-12 --budget 20
  python scripts/fictional_dev_test.py export --label Fictional_Test_001
"""
import argparse
import asyncio
import csv
import io
import json
import os
import sys
import time
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from core import CURRENT_ENV, ENVS, db, fictional_dev_mode, find_all, real_now_iso  # noqa: E402

CURRENT_ENV.set("fictional")
import replay  # noqa: E402

OUT = os.environ.get("YARDAPP_TEST_OUT") or "/app/audit_package/fictional_tests"
GROUP_BY_FILE = {"work": "Work", "racing": "Racing", "horses for clipping": "Horses for clipping", "ted_chiropractor": "Ted / Chiropractor",
                 "ted / chiropractor": "Ted / Chiropractor", "gallops and entries": "Gallops and Entries", "h de b travel": "H de B Travel"}
DEV = {"user_id": "dev-fictional-test", "name": "Developer-run fictional test (YardApp agent)", "role": "admin"}
APPROVAL = "Developer-run fictional test (YardApp agent), authorised by the yard owner in chat on 2026-12-05"


def safe():
    """Hard stop unless this is the preview's developer test mode and the target is the isolated fictional database."""
    if not fictional_dev_mode():
        sys.exit("REFUSED: FICTIONAL_DEV_MODE is off or this is not the development preview")
    if CURRENT_ENV.get() != "fictional" or db.name != ENVS["fictional"] or not db.name.endswith("_fictionaltest"):
        sys.exit(f"REFUSED: target database {db.name} is not the isolated fictional test database")


def group_of(fn: str) -> str:
    k = os.path.splitext(os.path.basename(fn))[0].split("_", 1)[-1].lower()
    if k not in GROUP_BY_FILE:
        sys.exit(f"REFUSED: can't map {fn} to a YardApp group")
    return GROUP_BY_FILE[k]


async def run(a):
    safe()
    if await db.replay_items.count_documents({}) or await db.replay_runs.count_documents({}):
        sys.exit("REFUSED: the fictional test database already holds a test; export it, then reset it from the replay screen first")
    for d in [os.path.join(a.package, f) for f in sorted(os.listdir(a.package))]:
        if not (d.endswith(".zip") or d.endswith(".xlsx")):
            sys.exit(f"REFUSED: unexpected file {d}")
    await db.config.update_one({"key": "ai_routing"}, {"$set": {"key": "ai_routing", "value": "advanced_only"}}, upsert=True)
    await replay.fictional_declaration(replay.DeclarationIn(
        approved_by=APPROVAL, review_ref=f"{a.label}: developer-run; the yard owner stated the dataset is fully fictional (no separate review reference supplied)",
        fully_fictional=True, no_real_personal_or_confidential_information=True), DEV)
    pack = replay.pack_from_xlsx(open(os.path.join(a.package, [f for f in os.listdir(a.package) if f.endswith(".xlsx")][0]), "rb").read())
    pack["notes"] = f"{pack.get('notes') or ''} | approved_by populated automatically by developer test mode (original value: {pack.get('approved_by')!r})"
    pack["approved_by"], pack["approved_at"] = APPROVAL, real_now_iso()
    print("reference:", await replay.load_reference(DEV, pack, sample=False))
    for f in sorted(x for x in os.listdir(a.package) if x.endswith(".zip")):
        r = await replay.import_export(DEV, f, open(os.path.join(a.package, f), "rb").read(), group_of(f), sample=False)
        await db.replay_imports.update_one({"id": r["id"]}, {"$set": {"dataset_class": "fictional_test", "developer_run": True}})
        print("import:", f, "->", group_of(f), {k: r.get(k) for k in ("messages", "new", "attachments", "missing")})
    body = {"start": a.date, "end": a.date, "stage": "day", "context_days": 0, "groups": [g for g in replay.GROUPS if g != replay.CONFIDENTIAL],
            "approved_cost_usd": a.budget}
    est = await replay.estimate(a.date, a.date, body["groups"], {})
    print("estimate:", json.dumps(est, default=str)[:600])
    run_doc = await replay.api_start(body, DEV)
    rid = run_doc["id"] if isinstance(run_doc, dict) and "id" in run_doc else (await db.replay_runs.find_one({}, sort=[("created_at", -1)]))["id"]
    t0 = time.time()
    while True:
        r = await db.replay_runs.find_one({"id": rid}, {"_id": 0})
        print(f"[{int(time.time() - t0)}s] {r['status']} done={r.get('done')} failed={r.get('failed')} spent=${round(r.get('spent_usd') or 0, 4)}", flush=True)
        if r["status"] != "running":
            break
        await asyncio.sleep(10)
    print("final:", r["status"], r.get("paused_reason") or "")


def dump(rows):
    return json.dumps(rows, indent=1, default=str)


async def reset(a):
    """Empties ONLY the isolated fictional test database (every collection, AI cache included, so nothing is reused);
    the reset is logged in the output folder. No other database is read or written."""
    safe()
    if not os.path.isdir(os.path.join(OUT, a.label)):
        sys.exit(f"REFUSED: export {a.label} first, so its results are preserved before the reset")
    n = {c: (await db[c].delete_many({})).deleted_count for c in await db.list_collection_names()}
    with open(os.path.join(OUT, a.label, "reset_after_export.json"), "w") as f:
        f.write(dump({"at": real_now_iso(), "database": db.name, "removed": n, "by": DEV["name"]}))
    print("reset:", db.name, sum(n.values()), "records removed")


async def export(a):
    safe()
    run = await db.replay_runs.find_one({}, {"_id": 0}, sort=[("created_at", -1)])
    d = os.path.join(OUT, a.label)
    os.makedirs(d, exist_ok=True)
    recs = await replay.export_records(run)
    files = {
        "assessment/assessment_export.json": dump({"schema": "yardapp-replay-assessment-v2", "data_class": "fictional_test", "label": replay.FICTIONAL_LABEL,
                                                    "run": run, "results": await replay.results(run), "records": recs}),
        "run/run.json": dump(run),
        "run/declaration.json": dump(await db.fictional_declarations.find({}, {"_id": 0}).to_list(None)),
        "run/imports.json": dump(await find_all("replay_imports", {}, limit=None, proj={"_id": 0})),
        "run/reference_pack_as_loaded.json": dump((await db.config.find_one({"key": "replay_reference"}, {"_id": 0}) or {}).get("value")),
        "records/operations.json": dump(await find_all("operations", {}, limit=None, proj={"_id": 0})),
        "records/horses.json": dump(await find_all("horses", {}, limit=None, proj={"_id": 0})),
        "records/potential_charges.json": dump(await find_all("charge_candidates", {}, limit=None, proj={"_id": 0})),
        "records/interpretations_and_clarifications.json": dump(await find_all("proposals", {}, limit=None, proj={"_id": 0})),
        "records/activities_plans.json": dump(await find_all("plans", {}, limit=None, proj={"_id": 0})),
        "records/observations.json": dump(await find_all("observations", {}, limit=None, proj={"_id": 0})),
        "records/measurements.json": dump(await find_all("measurements", {}, limit=None, proj={"_id": 0})),
        "records/service_bookings.json": dump(await find_all("service_requests", {}, limit=None, proj={"_id": 0})),
        "records/treatments.json": dump({c: await find_all(c, {}, limit=None, proj={"_id": 0}) for c in ("treatment_instructions", "administrations")}),
        "records/invoices.json": dump(await find_all("invoices", {}, limit=None, proj={"_id": 0})),
        "ai/ai_usage.json": dump(await find_all("ai_usage", {}, limit=None, proj={"_id": 0})),
        "processing/messages_status.json": dump([{k: r[k] for k in ("source_message_id", "position", "group", "occurred_local", "processing_status",
                                                                    "skipped_reason", "error", "failures", "attachments")} for r in recs]),
    }
    henry = await db.users.find_one({"role": "trainer"}, {"_id": 0})
    if henry:
        from activities import attention
        from datetime import datetime
        from core import SIM_NOW
        tok = SIM_NOW.set(datetime.fromisoformat(run["clock"])) if run.get("clock") else None  # as Henry sees it at the end of the test day
        files["records/needs_attention_trainer_view.json"] = dump({"as_of": run.get("clock"), "items": await attention({**henry, "user_id": henry["user_id"]})})
        if tok:
            SIM_NOW.reset(tok)
    use = await find_all("ai_usage", {}, limit=None, proj={"_id": 0})
    ok = [u for u in use if u.get("ok")]
    summ = {"requests_ok": len(ok), "requests_failed": len(use) - len(ok), "cache_hits": sum(1 for u in ok if u.get("cache_hit")),
            "models": sorted({u.get("model") for u in ok if u.get("model")}), "calculated_cost_usd": round(sum(u.get("calc_cost_usd") or 0 for u in use), 4),
            "input_tokens": sum(u.get("actual_input_tokens") or 0 for u in ok), "output_tokens": sum(u.get("actual_output_tokens") or 0 for u in ok),
            "billed_cost_usd": None, "note": "calculated from provider-reported tokens x configured list prices; billed cost not available"}
    files["ai/ai_usage_summary.json"] = dump(summ)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=replay.REVIEW_COLS)
    w.writeheader()
    for r in recs:
        w.writerow(replay._flat(r))
    files["assessment/assessment_export.csv"] = buf.getvalue()
    for k, v in files.items():
        os.makedirs(os.path.dirname(os.path.join(d, k)), exist_ok=True)
        open(os.path.join(d, k), "w").write(v)
    print(json.dumps({"dir": d, "records": len(recs), **summ}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "export", "reset"])
    ap.add_argument("--package")
    ap.add_argument("--label", required=True)
    ap.add_argument("--date")
    ap.add_argument("--budget", type=float, default=20)
    a = ap.parse_args()
    asyncio.run(run(a) if a.cmd == "run" else reset(a) if a.cmd == "reset" else export(a))
