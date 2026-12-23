"""Snapshot ids of every collection (before), then diff (after) to find records created by the iteration-47 UI test.
usage: python snap_iter47.py save | diff | delete"""
import os, sys, json, asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
F = "/tmp/snap_iter47.json"

async def main(cmd):
    db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    names = await db.list_collection_names()
    cur = {}
    for n in names:
        cur[n] = [str(d["_id"]) for d in await db[n].find({}, {"_id": 1}).to_list(None)]
    if cmd == "save":
        json.dump(cur, open(F, "w")); print("saved", len(names)); return
    old = json.load(open(F))
    new = {n: [i for i in ids if i not in set(old.get(n, []))] for n, ids in cur.items()}
    new = {n: v for n, v in new.items() if v}
    for n, ids in new.items():
        docs = await db[n].find({"_id": {"$in": [type_(i, db) for i in ids]}}).to_list(None) if False else None
        print(n, len(ids))
    if cmd == "delete":
        from bson import ObjectId
        for n, ids in new.items():
            if n in ("sessions", "audit_log", "processing_recovery_runs"): continue
            keys = [ObjectId(i) if ObjectId.is_valid(i) else i for i in ids]
            r = await db[n].delete_many({"_id": {"$in": keys}})
            print("deleted", n, r.deleted_count)

def type_(i, db): return i
asyncio.run(main(sys.argv[1]))
