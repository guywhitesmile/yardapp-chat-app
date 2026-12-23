# iter48 cleanup: delete records created during this run (id diff vs /tmp/snap_iter47.json), keep audit/system logs; reset demo users
import json
from lib import DB, call
SKIP = {"sessions", "audit_log", "audit", "processing_recovery_runs", "system_events", "client_reports"}
old = json.load(open("/tmp/snap_iter47.json"))
for n in DB.list_collection_names():
    if n in SKIP: continue
    o = set(old.get(n, []))
    new = [d["_id"] for d in DB[n].find({}, {"_id": 1}) if str(d["_id"]) not in o]
    if new:
        print("deleted", n, DB[n].delete_many({"_id": {"$in": new}}).deleted_count)
ids = DB.config.find_one({"key": "demo_accounts"})["value"]
DB.users.update_one({"user_id": ids["trainer"]}, {"$set": {"role": "pending"}})
for k in ("trainer", "admin_demo"):
    print(k, DB.users.find_one({"user_id": ids[k]}, {"_id": 0, "role": 1, "extra_roles": 1}))
print("horses left TEST_Iter48:", DB.horses.count_documents({"name": {"$regex": "^TEST_Iter48"}}), "| active horses", DB.horses.count_documents({"status": "active"}))
print("preview_role/config:", [c["key"] for c in DB.config.find({"key": {"$regex": "preview"}}, {"key": 1})], [ (c.get("key"), c.get("value")) for c in DB.config.find({"key": {"$regex": "preview"}}, {"_id":0})])
