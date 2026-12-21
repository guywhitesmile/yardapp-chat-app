"""Seed / clean one open Needs Attention item for iteration-6 UI tests. Usage: python ui_seed_iter6.py seed|clean"""
import json, sys, time, uuid
import requests
from dotenv import dotenv_values
from pymongo import MongoClient

E = dotenv_values("/app/backend/.env")
DB = MongoClient(E["MONGO_URL"])[E["DB_NAME"]]
B = dotenv_values("/app/frontend/.env")["REACT_APP_BACKEND_URL"].rstrip("/")
F = "/tmp/ui_seed_iter6.json"
WORK = DB.channels.find_one({"name": "Work"})["id"]

if sys.argv[1] == "seed":
    m = requests.post(f"{B}/api/channels/{WORK}/messages", json={"text": "TEST_ Copper Tide to have 2g bute twice a day for 5 days",
                                                                 "client_id": "TEST_" + uuid.uuid4().hex}, timeout=60).json()
    for _ in range(50):
        p = DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})
        if p and p["status"] not in ("processing", "pending_review"):
            break
        time.sleep(3)
    json.dump({"msgs": [m["id"]], "pids": [p["id"]], "idx": [i["idx"] for i in p["items"]], "status": [i["status"] for i in p["items"]]}, open(F, "w"))
    print(open(F).read())
else:
    s = json.load(open(F))
    for p in DB.proposals.find({"channel_id": WORK, "created_at": {"$gte": "2026-12-04T14:44"}}, {"message_id": 1, "id": 1, "source_text": 1}):
        if (p.get("source_text") or "").startswith("TEST_"):
            s["pids"].append(p["id"]); s["msgs"].append(p["message_id"])
    for mm in DB.messages.find({"channel_id": WORK, "created_at": {"$gte": "2026-12-04T14:44"}, "text": {"$regex": "^TEST_"}}, {"id": 1}):
        s["msgs"].append(mm["id"])
    src = {"$or": [{"source.message_id": {"$in": s["msgs"]}}, {"source.proposal_id": {"$in": s["pids"]}}]}
    ins = [i["id"] for i in DB.treatment_instructions.find(src, {"id": 1})]
    DB.administrations.delete_many({"instruction_id": {"$in": ins}})
    for c in ("plans", "events", "charge_candidates", "treatment_instructions"):
        print(c, DB[c].delete_many(src).deleted_count)
    DB.events.delete_many({"ref.id": {"$in": ins}})
    print("proposals", DB.proposals.delete_many({"id": {"$in": s["pids"]}}).deleted_count, "messages", DB.messages.delete_many({"id": {"$in": s["msgs"]}}).deleted_count)
