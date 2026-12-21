"""Deterministic processing-queue scenarios, run in a subprocess against a dedicated throwaway database
(<autotest>_jobs) that no server worker uses. Prints one JSON object of results."""
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, "/app/backend")
assert os.environ["DB_NAME"].endswith("_autotest_jobs"), "harness must run in its own database"
import jobs  # noqa: E402
from core import db  # noqa: E402

T0 = datetime(2026, 10, 24, 7, 0, tzinfo=timezone.utc)


def at(minutes):
    return (T0 + timedelta(minutes=minutes)).isoformat()


async def wipe():
    for c in ("processing_jobs", "messages", "message_identity", "proposals", "processing_recovery_runs"):
        await db[c].delete_many({})


async def job(mid, ch, minutes, text="x", author="u1", **kw):
    msg = {"id": mid, "channel_id": ch, "created_at": at(minutes), "author_id": author, "text": text}
    await db.messages.insert_one(dict(msg))
    j = await jobs.enqueue(msg, {"user_id": author, "role": "barn_manager", "name": "U"}, **kw)
    await db.processing_jobs.update_one({"id": j["id"]}, {"$set": {"run_at": at(-10)}})
    return j


async def main():
    r = {}
    await wipe()
    a = await job("A", "work", 0)
    await job("B", "work", 1)
    c1 = await jobs.claim("w1")
    c2 = await jobs.claim("w2")
    r["same_group_in_order"] = c1["message_id"] == "A" and c2 is None
    await jobs.finish(c1, "done", None)
    c3 = await jobs.claim("w1")
    r["next_after_finish"] = bool(c3) and c3["message_id"] == "B"
    await jobs.finish(c3, "done", None)

    await wipe()
    await db.horses.delete_many({"id": "h-test"})
    await db.horses.insert_one({"id": "h-test", "name": "Harness Horse", "aliases": []})
    await job("W", "work", 0, "Harness Horse to trot up")
    await job("R", "racing", 5, "Harness Horse trotted up sound")   # same horse, 5 min later, other group: waits
    await job("O", "travel", 6, "lorry booked for Tuesday")        # unrelated, other group: runs in parallel
    await job("F", "clipping", 120, "Harness Horse clipped")       # same horse but 2 h later: outside the window
    w = await jobs.claim("w1")
    x = await jobs.claim("w2")
    y = await jobs.claim("w3")
    r["cross_group_same_horse_waits"] = w["message_id"] == "W" and {x["message_id"], y["message_id"]} == {"O", "F"}
    for c in (w, x, y):
        await jobs.finish(c, "done", None)
    await wipe()
    await db.horses.insert_one({"id": "h-test2", "name": "Other Horse", "aliases": []})
    await job("G1", "work", 0, "Harness Horse to trot up", author="a")
    await job("G2", "work", 1, "Other Horse lost a shoe", author="b")      # same group, different horse and author: parallel
    await job("G3", "work", 2, "cancel that", author="c")                  # names no horse: waits for everything earlier
    g = [await jobs.claim(f"g{i}") for i in range(3)]
    r["same_group_independent_parallel"] = [x and x["message_id"] for x in g] == ["G1", "G2", None]
    await db.horses.delete_many({"id": "h-test2"})
    await db.horses.delete_many({"id": "h-test"})

    await wipe()
    s = await job("S", "work", 0)
    first = await jobs.claim("old-worker")
    await db.processing_jobs.update_one({"id": s["id"]}, {"$set": {"lease_until": at(-60)}})  # lease expired
    second = await jobs.claim("new-worker")
    stale = await jobs.finish(first, "failed_permanent", "stale result")
    fresh = await jobs.finish(second, "done", None)
    d = await db.processing_jobs.find_one({"id": s["id"]})
    r["expired_worker_cannot_overwrite"] = (not stale) and fresh and d["status"] == "done" and second["attempts"] == 2

    await wipe()
    e = await job("E", "work", 0)
    for i in range(jobs.MAX_ATTEMPTS):
        cl = await jobs.claim(f"w{i}")
        await db.processing_jobs.update_one({"id": e["id"]}, {"$set": {"lease_until": at(-60)}})
    await jobs.claim("final")
    d = await db.processing_jobs.find_one({"id": e["id"]})
    r["repeated_expiry_stops"] = d["status"] == "failed_permanent" and "lease expired repeatedly" in (d.get("error") or "")

    await wipe()
    old = {"id": "OLD", "channel_id": "work", "created_at": (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(), "author_id": "u9", "text": "old message"}
    await db.messages.insert_one(dict(old))
    await db.message_identity.insert_one({"message_id": "OLD", "snapshot": {"user_id": "u9", "role": "vet", "name": "Vet then"}})
    await db.messages.insert_one({"id": "NOID", "channel_id": "work", "created_at": (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(), "author_id": "u8", "text": "no identity"})
    run = await jobs.recover_missing()
    j_old = await db.processing_jobs.find_one({"message_id": "OLD"})
    j_no = await db.processing_jobs.find_one({"message_id": "NOID"})
    r["recovery_beyond_72h"] = run["created"] == 2 and bool(j_old) and bool(j_no)
    r["recovery_uses_original_identity"] = j_old["member"]["role"] == "vet" and j_old["identity"] == "posting_snapshot"
    r["recovery_flags_missing_identity"] = j_no["member"] is None and j_no["identity"].startswith("current_role_fallback")
    r["recovery_run_recorded"] = await db.processing_recovery_runs.count_documents({}) == 1
    r["recovery_idempotent"] = (await jobs.recover_missing())["created"] == 0

    await wipe()
    mine = await job("M1", "work", 0)
    other = await job("M2", "racing", 200)
    await db.processing_jobs.update_one({"id": mine["id"]}, {"$set": {"status": "running", "worker": f"{jobs.HOST}/w-main-0:abc", "token": "t1"}})
    await db.processing_jobs.update_one({"id": other["id"]}, {"$set": {"status": "running", "worker": "other-host/w-main-0:def", "token": "t2", "lease_until": at(10000)}})
    n = await jobs.requeue_own_interrupted()
    o = await db.processing_jobs.find_one({"id": other["id"]})
    r["startup_requeues_only_own_host"] = n == 1 and o["status"] == "running" and o["token"] == "t2"
    await wipe()
    await db.messages.insert_one({"id": "LEG", "channel_id": "work", "created_at": at(0), "author_id": "u1", "text": "x"})
    await db.processing_jobs.insert_one({"id": "legacy", "key": "LEG|v0", "message_id": "LEG", "channel_id": "work", "status": "queued",
                                         "attempts": 0, "run_at": at(-5), "created_at": at(0)})  # pre-ordering job: no msg_at/token
    lg = await jobs.claim("w-legacy")
    r["legacy_job_without_msg_at_claimable"] = bool(lg) and lg["id"] == "legacy"
    await wipe()
    print(json.dumps(r))


asyncio.run(main())
