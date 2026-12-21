"""Inspect + delete data created by the iteration-3 UI test (by message id lineage only)."""
import sys
from dotenv import dotenv_values
from pymongo import MongoClient

E = dotenv_values("/app/backend/.env")
db = MongoClient(E["MONGO_URL"])[E["DB_NAME"]]
msgs = [m["id"] for m in db.messages.find({"text": {"$regex": "^TEST_ UI "}}, {"id": 1})]
pids = [p["id"] for p in db.proposals.find({"message_id": {"$in": msgs}}, {"id": 1})]
srs = [i for p in db.proposals.find({"id": {"$in": pids}}) for it in p.get("items", []) for i in (it.get("ref") or {}).get("ids", [])
       if (it.get("ref") or {}).get("collection") == "service_requests"]
ch = list(db.charge_candidates.find({"$or": [{"source.proposal_id": {"$in": pids}}, {"source.service_request_id": {"$in": srs}}]}, {"_id": 0, "id": 1, "horse_id": 1, "service_code": 1, "status": 1, "amount": 1}))
print("msgs", msgs, "pids", pids, "srs", srs)
print("charges", ch)
if len(sys.argv) > 1 and sys.argv[1] == "delete":
    db.charge_candidates.delete_many({"id": {"$in": [c["id"] for c in ch]}})
    db.events.delete_many({"$or": [{"ref.id": {"$in": srs}}, {"source.proposal_id": {"$in": pids}}]})
    db.tasks.delete_many({"source.proposal_id": {"$in": pids}})
    db.service_requests.delete_many({"id": {"$in": srs}})
    for p in pids:
        db.notifications.delete_many({"dedupe_key": {"$regex": f"^chg\\|{p}"}})
    db.proposals.delete_many({"id": {"$in": pids}})
    db.messages.delete_many({"id": {"$in": msgs}})
    print("deleted")
