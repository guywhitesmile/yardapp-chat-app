"""Seed an antepsin course for the iter46 horse in the AUTOTEST db (preview admin), dose yesterday (no time) and today at 07:30 UTC."""
import uuid, requests
from datetime import datetime, timedelta, timezone
from dotenv import dotenv_values
from pymongo import MongoClient

U = dotenv_values("/app/frontend/.env")["REACT_APP_BACKEND_URL"].rstrip("/")
B = dotenv_values("/app/backend/.env")
db = MongoClient(B["MONGO_URL"])[B["DB_NAME"] + "_autotest"]
H = {"X-Yard-Env": "autotest"}
d0 = datetime.now(timezone.utc).date()
D = lambda n: (d0 + timedelta(days=n)).isoformat()  # noqa: E731
h = open("/tmp/iter46_horse").read().strip()
ch = db.channels.find_one({"name": "Work"})["id"]
r = requests.post(f"{U}/api/channels/{ch}/structured", headers=H, json={"client_id": f"TEST_{uuid.uuid4()}", "type": "antepsin",
                  "entries": [{"horse_id": h, "start_date": D(-1), "last_date": D(2)}]})
print("course", r.status_code, r.text[:120])
ins = db.treatment_instructions.find_one({"horse_id": h, "course.type": "antepsin"}, sort=[("created_at", -1)])
print("ins", ins and ins["id"])
for date, at in ((D(-1), None), (D(0), f"{D(0)}T07:30:00+00:00")):
    body = {"client_id": f"TEST_m-{uuid.uuid4()}", "instruction_id": ins["id"], "date": date}
    if at:
        body["administered_at"] = at
    c = requests.post(f"{U}/api/meds/confirm", headers=H, json=body)
    print("confirm", date, c.status_code, c.text[:150])
