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
    rx = {"$regex": "TEST_"}
    srs = [r["id"] async for r in db.service_requests.find({"$or": [{"notes": rx}, {"completion_notes": rx}, {"detail": rx}]}, {"id": 1})]
    tis = [t["id"] async for t in db.treatment_instructions.find({"product": rx}, {"id": 1})]
    adms = [a["id"] async for a in db.administrations.find({"$or": [{"product": rx}, {"instruction_id": {"$in": tis}}]}, {"id": 1})]
    n["test_charges"] = (await db.charge_candidates.delete_many({"$or": [{"source.service_request_id": {"$in": srs}}, {"description": rx}]})).deleted_count
    n["test_events"] = (await db.events.delete_many({"$or": [{"ref.id": {"$in": srs + tis + adms}}, {"summary": rx}]})).deleted_count
    n["test_jobs"] = (await db.jobs.delete_many({"payload.administration_id": {"$in": adms}, "status": "queued"})).deleted_count
    n["test_admins"] = (await db.administrations.delete_many({"id": {"$in": adms}})).deleted_count
    n["test_instructions"] = (await db.treatment_instructions.delete_many({"id": {"$in": tis}})).deleted_count
    n["test_service_requests"] = (await db.service_requests.delete_many({"id": {"$in": srs}})).deleted_count
    print(n)


from safety import require_preview  # noqa: E402

require_preview("cleanup_test_chat")
asyncio.run(main())
