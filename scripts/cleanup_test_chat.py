"""Remove records created from TEST_ chat messages (messages, proposals and everything they created). Safe: only touches TEST_ sources."""
import asyncio
import sys

sys.path.insert(0, "/app/backend")
import core  # noqa: E402


async def main():
    db = core.db
    mids = [m["id"] async for m in db.messages.find({"text": {"$regex": "^TEST_"}}, {"id": 1})]
    pids = [p["id"] async for p in db.proposals.find({"message_id": {"$in": mids}}, {"id": 1})]
    src = {"$or": [{"source.message_id": {"$in": mids}}, {"source.proposal_id": {"$in": pids}}, {"source.text": {"$regex": "^TEST_"}}]}
    n = {}
    for c in ("plans", "events", "charge_candidates", "service_requests", "tasks", "measurements", "observations", "treatment_instructions", "requests"):
        n[c] = (await db[c].delete_many(src)).deleted_count
    n["notifications"] = (await db.notifications.delete_many({"dedupe_key": {"$regex": "|".join(pids) or "^$"}})).deleted_count if pids else 0
    n["proposals"] = (await db.proposals.delete_many({"id": {"$in": pids}})).deleted_count
    n["messages"] = (await db.messages.delete_many({"id": {"$in": mids}})).deleted_count
    print(n)


asyncio.run(main())
