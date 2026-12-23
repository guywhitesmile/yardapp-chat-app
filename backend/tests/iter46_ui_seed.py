"""Seed a vet_board X-ray + farrier job for a demo horse in the AUTOTEST db (X-Yard-Env) as preview admin, complete both in the portals."""
import uuid, requests
from datetime import datetime, timezone
from dotenv import dotenv_values
from pymongo import MongoClient

U = dotenv_values("/app/frontend/.env")["REACT_APP_BACKEND_URL"].rstrip("/")
B = dotenv_values("/app/backend/.env")
db = MongoClient(B["MONGO_URL"])[B["DB_NAME"] + "_autotest"]
H = {"X-Yard-Env": "autotest"}
T = datetime.now(timezone.utc).date().isoformat()
horse = db.horses.find_one({"id": {"$not": {"$regex": "^TEST_"}}, "archived": {"$ne": True}, "status": {"$nin": ["left", "archived"]}}, {"_id": 0, "id": 1, "name": 1})
ch = db.channels.find_one({"name": "Work"})["id"]
print("horse", horse)
for t, v in (("vet_board", {"procedure": "X-ray", "status": "Requested", "date": T}), ("farrier", {"activity": "Front shoes", "status": "Requested", "date": T})):
    r = requests.post(f"{U}/api/channels/{ch}/structured", headers=H, json={"client_id": f"TEST_{uuid.uuid4()}", "type": t, "entries": [{"horse_id": horse["id"], "values": v}]})
    print(t, r.status_code, r.text[:150])
for kind, kw in (("vet", {"result": "TEST_46 UI clear"}), ("farrier", {"notes": "TEST_46 UI LF"})):
    rows = [r for r in requests.get(f"{U}/api/portal/{kind}?date={T}", headers=H).json()["rows"] if horse["name"] in r["horses"]]
    r = requests.post(f"{U}/api/portal/{kind}/done", headers=H, json={"date": T, "row_id": rows[-1]["row_id"], **kw})
    print(kind, "done", r.status_code)
d = requests.get(f"{U}/api/horses/{horse['id']}", headers=H).json()
print("work", [(x["kind"], x["section"], x["status"], x.get("op_id")) for x in d["work"]])
open("/tmp/iter46_horse", "w").write(horse["id"])
