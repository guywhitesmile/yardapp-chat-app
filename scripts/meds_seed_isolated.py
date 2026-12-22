"""Fresh isolated test DB with Peptizole/Antepsin courses in every Dailies group for today (port 8002 backend only)."""
import os
import subprocess
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pymongo
import requests
from dotenv import load_dotenv

subprocess.run(["python", "/app/scripts/reliability_env.py", "stop"], capture_output=True)
subprocess.run(["python", "/app/scripts/reliability_env.py", "setup"], check=True)
subprocess.run(["python", "/app/scripts/reliability_env.py", "start"], check=True)
load_dotenv("/app/backend/.env")
db = pymongo.MongoClient(os.environ["MONGO_URL"])["test_database_reliability"]
db.users.update_one({"email": "owner@redacted.invalid"}, {"$set": {"preview_role": "trainer"}})
T = datetime.now(ZoneInfo("Europe/Dublin")).date()
D = lambda n: (T + timedelta(days=n)).isoformat()
work = db.channels.find_one({"name": "Work"})["id"]
hs = list(db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).limit(14))
plan = [("peptizole", hs[0:3], 0, 6), ("peptizole", hs[3:5], -2, 4), ("peptizole", hs[5:6], -5, 0),
        ("antepsin", hs[6:8], 0, 3), ("antepsin", hs[8:10], -1, 2), ("antepsin", hs[10:12], -3, 0)]
for k, hh, a, b in plan:
    r = requests.post(f"http://localhost:8002/api/channels/{work}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": k,
                      "entries": [{"horse_id": h["id"], "start_date": D(a), "last_date": D(b)} for h in hh]})
    print(k, [h["name"] for h in hh], D(a), D(b), r.status_code)
d = requests.get("http://localhost:8002/api/dailies2", params={"date": D(0)}).json()
print("treatments badge", d["counts"].get("treatments"), [(s["key"], len(s["rows"])) for s in d["meds"]["sections"]])
