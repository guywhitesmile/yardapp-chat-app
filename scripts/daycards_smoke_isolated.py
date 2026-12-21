"""Isolated smoke run (db test_database_reliability, backend :8002 only): every chat category -> Dailies card -> portal tick -> Accounts.
   python scripts/reliability_env.py start && python scripts/daycards_smoke_isolated.py"""
import os, subprocess, uuid, json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests, pymongo
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
ISO = "http://localhost:8002"
mc = pymongo.MongoClient(os.environ["MONGO_URL"])
db = mc["test_database_reliability"]
assert db.name.endswith("_reliability")
DEMO = mc[os.environ["DB_NAME"]].config.find_one({"key": "demo_accounts"})["value"]
T = datetime.now(ZoneInfo("Europe/Dublin")).date()
D = lambda n=0: (T + timedelta(days=n)).isoformat()
uid_ = DEMO["trainer"]
db.users.update_one({"user_id": uid_}, {"$set": {"user_id": uid_, "id": uid_, "role": "trainer", "name": "Henry de Bromhead", "active": True, "barn_ids": []}}, upsert=True)
ch = db.channels.find_one({"type": "group"}, {"_id": 0, "id": 1})["id"]
db.memberships.update_one({"channel_id": ch, "user_id": uid_}, {"$setOnInsert": {"id": str(uuid.uuid4()), "channel_id": ch, "user_id": uid_, "pinned": False, "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
se = requests.Session()
se.headers["Authorization"] = "Bearer " + subprocess.check_output(["python", "/app/scripts/demo_token.py", "trainer"], text=True).strip()
hs = list(db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).skip(40).limit(10))
H = lambda i: hs[i]["id"]


def post(kind, entries):
    r = se.post(f"{ISO}/api/channels/{ch}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": kind, "entries": entries})
    print(kind, r.status_code, "" if r.ok else r.text[:200])
    return r


post("temperatures", [{"horse_id": H(0), "temperature": 38.9}, {"horse_id": H(1), "temperature": 37.6}])
post("oats_left", [{"horse_id": H(2), "note": "TEST_ half the feed"}])
post("weights", [{"horse_id": H(3), "values": {"mode": "Request weights", "date": D()}}, {"horse_id": H(4), "values": {"mode": "Record weight", "kg": 498, "date": D()}}])
post("bandages", [{"horse_id": H(5), "values": {"type": "Poultice", "location": "N/F", "when": "In stable", "frequency": "Twice daily", "start": D(-1), "last": D(2), "status": "Instruction"}}])
post("trot_up", [{"horse_id": H(6), "values": {"mode": "Instruction", "when": "Morning", "date": D()}}])
post("clipping", [{"horse_id": H(7), "values": {"status": "Needs clipping", "clip": "Hunter", "sedation": "Not specified", "date": D()}}])
post("other_medication", [{"horse_id": H(8), "values": {"product": "TEST_Bute", "start": D(), "last": D(2), "dose": "2g", "frequency": "twice a day", "status": "Instructed"}}])
# Going Racing today at an isolated test meeting, then HRI results for it
db.hri_declarations.delete_many({"key": {"$regex": "^TEST_SMOKE"}})
for i in (0, 1):
    db.hri_declarations.insert_one({"key": f"TEST_SMOKE{D()}|Leopardstown|{i}", "date": D(), "racecourse": "Leopardstown", "race": str(i + 3), "off_time": "2:20PM", "horse_name": hs[i]["name"], "horse_id": H(i), "active": True})
staff = se.get(f"{ISO}/api/portal/staff").json()[:2]
post("going_racing", [{"horse_id": H(i), "race_date": D(), "racecourse": "Leopardstown", "staff_ids": [s["user_id"] for s in staff]} for i in (0, 1)])
key = lambda n: n.casefold()
db.hri_result_meetings.update_one({"key": f"{D()}|Leopardstown"}, {"$set": {"date": D(), "racecourse": "Leopardstown", "complete": True, "test": "TEST_SMOKE"}}, upsert=True)
db.hri_results.update_one({"key": f"{D()}|Leopardstown|{key(hs[0]['name'])}"}, {"$set": {"date": D(), "racecourse": "Leopardstown", "horse_name": hs[0]["name"], "horse_id": H(0),
                                                                                     "place": "2nd", "non_runner": False, "race": "3", "test": "TEST_SMOKE"}}, upsert=True)
# driver: both horses on the lorry, one weight, one staff member
for i in (0, 1):
    r = se.post(f"{ISO}/api/portal/transport/tick", json={"date": D(), "racecourse": "Leopardstown", "kind": "horse", "id": H(i), "went": True})
r = se.post(f"{ISO}/api/portal/transport/tick", json={"date": D(), "racecourse": "Leopardstown", "kind": "horse", "id": H(0), "weight_kg": 512})
print("trip weight", r.status_code)
if staff:
    se.post(f"{ISO}/api/portal/transport/tick", json={"date": D(), "racecourse": "Leopardstown", "kind": "staff", "id": staff[0]["user_id"], "went": True})
d = se.get(f"{ISO}/api/dailies2?date={D()}").json()
print("counts", d["counts"])
print("cards", {k: [(x["horse"]["name"], x.get("value"), x.get("racing"), x.get("requested")) for x in v] for k, v in d["cards"].items()})
print("trips", json.dumps(d["trips"], default=str)[:700])
clip = [r for r in d["groups"].get("services", []) if r["category"] == "clipping"]
print("clipping rows", [(r["title"], r["horses"]) for r in clip])
oth = [r for s in d["meds"]["sections"] if s["type"] == "other" for r in s["rows"]]
print("other med rows", [(r["product"], r["dose"], r["doses"], r["row_key"]) for r in oth])
cp = se.get(f"{ISO}/api/portal/clipping?date={D()}").json()
print("clipping portal", [(r["title"], r["horses"]) for r in cp["rows"]])
for r in cp["rows"]:
    print("clip tick", se.post(f"{ISO}/api/portal/clipping/done", json={"date": D(), "row_id": r["row_id"]}).status_code)
for r in oth:
    x = se.post(f"{ISO}/api/meds/confirm", json={"client_id": f"TEST_{uuid.uuid4()}", "instruction_id": r["instruction_id"], "date": D(), "dose": r["dose"]})
    print("dose", r["dose"], x.status_code, x.text[:120] if not x.ok else "")
a = se.get(f"{ISO}/api/accounts/day?date={D()}").json()
for s in a["sections"]:
    print("ACCT", s["key"], s["count"], json.dumps(s.get("jobs") or s.get("trips") or s.get("horses"), default=str)[:400])
d = se.get(f"{ISO}/api/dailies2?date={D()}").json()
print("clipping done tag", [r.get("portal_done") for r in d["groups"].get("services", []) if r["category"] == "clipping"])
print("other med after", [(r["dose"], r["state"]) for s in d["meds"]["sections"] if s["type"] == "other" for r in s["rows"]])
