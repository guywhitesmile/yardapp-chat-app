import asyncio,os,sys
from motor.motor_asyncio import AsyncIOMotorClient
async def m():
    d=AsyncIOMotorClient(os.environ.get("MONGO_URL","mongodb://localhost:27017"))[open('/app/backend/.env').read().split('DB_NAME="')[1].split('"')[0]]
    ids=[x["id"] async for x in d.messages.find({"$or":[{"client_id":{"$regex":"^TEST_s"}},{"id":{"$in":sys.argv[1:]}}]})]
    out={}
    for c,f in [("structured_entries","message_id"),("measurements","source.message_id"),("observations","source.message_id"),("treatment_instructions","source.message_id"),("charge_candidates","source.message_id"),("events","source.message_id"),("write_journal","source.message_id"),("message_identity","message_id"),("jobs","message_id"),("proposals","message_id"),("plans","source.message_id")]:
        out[c]=(await d[c].delete_many({f:{"$in":ids}})).deleted_count
    ops=[k for c in ("operations",) async for k in d[c].find({"evidence.message_id":{"$in":ids}},{"_id":0,"id":1})]
    out["operations"]=(await d.operations.delete_many({"id":{"$in":[o["id"] for o in ops]}})).deleted_count
    out["attachments"]=(await d.attachments.delete_many({"message_id":{"$in":ids}})).deleted_count
    out["message_deletions"]=(await d.message_deletions.delete_many({"message_id":{"$in":ids}})).deleted_count
    await d.channels.update_many({}, {"$pull":{"pinned_message_ids":{"$in":ids}}})
    out["messages"]=(await d.messages.delete_many({"id":{"$in":ids}})).deleted_count
    print(out)
asyncio.run(m())
