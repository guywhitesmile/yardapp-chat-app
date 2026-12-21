# Seed/clean a TEST_ farrier charge for the iteration-7 V3 UI test (accounts Yardman-manual flow)
import os, sys, json, subprocess, requests
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/frontend/.env"); load_dotenv("/app/backend/.env")
BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
F = "/tmp/ui_seed_iter7.json"


def tok(k):
    return subprocess.check_output(["python", "/app/scripts/demo_token.py", k], cwd="/app").decode().strip()


if sys.argv[1] == "seed":
    h = {"Authorization": f"Bearer {tok('trainer')}"}
    horse = DB.horses.find_one({"name": "Minella Machine"}, {"_id": 0, "id": 1})
    r = requests.post(f"{BASE}/api/services/requests", headers=h, json={"service": "farrier", "horse_ids": [horse["id"]], "detail": "TEST_ iter7 farrier", "notes": "TEST_ iter7"})
    print(r.status_code, r.text[:300])
    rid = (r.json()[0] if isinstance(r.json(), list) else r.json())["id"]
    c = requests.post(f"{BASE}/api/services/requests/{rid}/complete", headers=h, json={"outcome": "TEST_ iter7 done"})
    print(c.status_code, c.text[:200])
    cands = list(DB.charge_candidates.find({"source.service_request_id": rid}, {"_id": 0, "id": 1, "status": 1, "amount": 1, "source": 1}))
    print("charges", cands)
    ops = [d["id"] for d in DB.operations.find({"$or": [{"source_ids": rid}, {"refs.id": rid}, {"source_refs.id": rid}]}, {"id": 1})] if "operations" in DB.list_collection_names() else []
    json.dump({"rid": rid, "charges": [x["id"] for x in cands], "ops": [x.get("source", {}).get("op_id") for x in cands]}, open(F, "w"))
else:
    s = json.load(open(F))
    print("del charges", DB.charge_candidates.delete_many({"id": {"$in": s["charges"]}}).deleted_count)
    print("del sr", DB.service_requests.delete_many({"id": s["rid"]}).deleted_count)
    print("del ops", DB.operations.delete_many({"id": {"$in": [o for o in s["ops"] if o]}}).deleted_count)
    print("del events", DB.events.delete_many({"ref.id": s["rid"]}).deleted_count)
