# Race off time + HRI reserve ("Reserve N · TBC") flow on the PREVIEW url: declarations -> Going Racing message -> Driver Portal -> Racing Dailies,
# incl. driver tick + trip completion (snapshot keeps off_time/reserve). All TEST_ records deleted by id at the end (KEEP=1 keeps them for UI checks;
# then `python tests/test_race_time_reserve_preview.py` cleans up).
import os, uuid, json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest, requests, pymongo
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
db = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
T = datetime.now(ZoneInfo("Europe/Dublin")).date()
D = lambda n=0: (T + timedelta(days=n)).isoformat()
CH = db.channels.find_one({"type": "group", "name": "Work"}, {"_id": 0, "id": 1})["id"]
HS = list(db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).sort("name", 1).skip(3).limit(4))
TAG = "TEST_t62_"
C = "TEST_t62 Navan"
CTX_FILE = "/tmp/t62_ctx.json"
CTX = {"msgs": [], "decl_keys": [], "trip_dates": [D(0), D(1)], "horses": HS, "channel": CH}
S = requests.Session()


def role(r):
    x = S.post(f"{BASE}/api/preview-role", json={"role": r})
    assert x.status_code == 200, x.text


def cleanup(ctx):
    ids = ctx["msgs"]
    for c, f in [("structured_entries", "message_id"), ("events", "source.message_id"), ("write_journal", "source.message_id"), ("message_identity", "message_id"),
                 ("jobs", "message_id"), ("proposals", "message_id"), ("charge_candidates", "source.message_id"), ("plans", "source.message_id")]:
        db[c].delete_many({f: {"$in": ids}})
    db.operations.delete_many({"evidence.message_id": {"$in": ids}})
    db.messages.delete_many({"id": {"$in": ids}})
    tids = [t["id"] for t in db.transport_trips.find({"racecourse": C, "date": {"$in": ctx["trip_dates"]}}, {"id": 1})]
    db.events.delete_many({"ref.id": {"$in": tids}})
    db.measurements.delete_many({"source.transport_trip": {"$in": tids}})
    db.transport_trips.delete_many({"id": {"$in": tids}})
    db.hri_declarations.delete_many({"key": {"$in": ctx["decl_keys"]}})


@pytest.fixture(scope="module", autouse=True)
def setup_cleanup():
    role("trainer")
    # today: horse0 runs at 13:40, horse1 is reserve 2 (14:15); tomorrow (UI composer default day): horse2 13:40, horse3 reserve 1
    for d, i, off, res in [(D(0), 0, "13:40", None), (D(0), 1, "14:15", 2), (D(1), 2, "13:40", None), (D(1), 3, "1:05PM", 1)]:
        k = f"{TAG}{d}|{i}"
        CTX["decl_keys"].append(k)
        db.hri_declarations.insert_one({"key": k, "date": d, "racecourse": C, "race": str(i + 1), "off_time": off, "horse_name": HS[i]["name"],
                                        "horse_id": HS[i]["id"], "active": True, **({"reserve": res} if res else {})})
    yield
    role("trainer")
    json.dump(CTX, open(CTX_FILE, "w"))
    if not os.environ.get("KEEP"):
        cleanup(CTX)


def trip(date):
    r = S.get(f"{BASE}/api/portal/transport?date={date}")
    assert r.status_code == 200, r.text
    return next(t for t in r.json()["trips"] if t["racecourse"] == C)


def daily_trip(date):
    r = S.get(f"{BASE}/api/dailies2?date={date}")
    assert r.status_code == 200, r.text
    return next(t for t in r.json()["trips"] if t["racecourse"] == C)


class TestRaceTimeReserve:
    def test_declarations_carry_off_time_and_reserve(self):
        r = S.get(f"{BASE}/api/portal/declarations?date={D(0)}")
        assert r.status_code == 200
        m = next(m for m in r.json()["meetings"] if m["racecourse"] == C)
        h = {x["horse_id"]: x for x in m["horses"]}
        assert h[HS[0]["id"]]["off_time"] == "13:40" and h[HS[0]["id"]]["reserve"] is None
        assert h[HS[1]["id"]]["reserve"] == 2 and h[HS[1]["id"]]["off_time"] == "14:15"

    def test_post_going_racing_with_reserve(self):
        staff = S.get(f"{BASE}/api/portal/staff").json()[:1]
        r = S.post(f"{BASE}/api/channels/{CH}/structured", json={"client_id": f"{TAG}{uuid.uuid4()}", "type": "going_racing",
                   "entries": [{"horse_id": HS[i]["id"], "race_date": D(0), "racecourse": C, "staff_ids": [s["user_id"] for s in staff]} for i in (0, 1)]})
        assert r.status_code == 200, r.text
        msg = r.json()
        CTX["msgs"].append(msg["id"])
        ents = {e["horse_id"]: e for e in msg["structured"]["entries"]} if "structured" in msg else None
        stored = db.messages.find_one({"id": msg["id"]}, {"_id": 0})
        print("MSG keys", list(msg.keys()))
        ents = ents or {e["horse_id"]: e for e in (stored.get("structured") or {}).get("entries", [])}
        assert ents, stored
        assert ents[HS[0]["id"]]["values"]["off_time"] == "13:40" and "reserve" not in ents[HS[0]["id"]]["values"]
        assert ents[HS[1]["id"]]["values"]["reserve"] == 2 and ents[HS[1]["id"]]["values"]["off_time"] == "14:15"

    def test_driver_portal_trip_has_off_time_reserve(self):
        t = trip(D(0))
        h = {x["id"]: x for x in t["horses"]}
        assert h[HS[0]["id"]].get("off_time") == "13:40" and not h[HS[0]["id"]].get("reserve")
        assert h[HS[1]["id"]].get("reserve") == 2 and h[HS[1]["id"]].get("off_time") == "14:15"

    def test_racing_dailies_trip_has_off_time_reserve(self):
        t = daily_trip(D(0))
        h = {x["id"]: x for x in t["horses"]}
        assert h[HS[0]["id"]]["off_time"] == "13:40" and h[HS[0]["id"]]["reserve"] is None
        assert h[HS[1]["id"]]["reserve"] == 2 and h[HS[1]["id"]]["went"] is None

    def test_driver_ticks_reserve_went_and_completes(self):
        role("driver")
        try:
            t = trip(D(0))
            for i in (0, 1):
                r = S.post(f"{BASE}/api/portal/transport/tick", json={"date": D(0), "racecourse": C, "kind": "horse", "id": HS[i]["id"], "went": True, "trip_id": t["id"]})
                assert r.status_code == 200, r.text
            for s in t["staff"]:
                S.post(f"{BASE}/api/portal/transport/tick", json={"date": D(0), "racecourse": C, "kind": "staff", "id": s["id"], "went": True, "trip_id": t["id"]})
            r = S.post(f"{BASE}/api/portal/transport/action", json={"date": D(0), "trip_id": t["id"], "action": "complete", "client_id": f"{TAG}{uuid.uuid4()}"})
            print("complete", r.status_code, r.text[:300])
            assert r.status_code == 200, r.text
        finally:
            role("trainer")
        t = trip(D(0))
        assert t["completed"], t
        h = {x["id"]: x for x in t["horses"]}
        assert h[HS[1]["id"]]["went"] is True and h[HS[1]["id"]].get("reserve") == 2 and h[HS[1]["id"]].get("off_time") == "14:15"
        assert h[HS[0]["id"]].get("off_time") == "13:40"
        snap = db.transport_trips.find_one({"id": t["id"]}, {"_id": 0, "snapshot": 1})["snapshot"]
        sh = {x["id"]: x for x in snap["horses"]}
        assert sh[HS[1]["id"]].get("reserve") == 2 and sh[HS[0]["id"]].get("off_time") == "13:40"
        d = {x["id"]: x for x in daily_trip(D(0))["horses"]}
        assert d[HS[1]["id"]]["went"] is True and d[HS[1]["id"]]["reserve"] == 2  # stays Reserve N · TBC, tick is the record

    def test_undeclared_horse_rejected(self):
        r = S.post(f"{BASE}/api/channels/{CH}/structured", json={"client_id": f"{TAG}{uuid.uuid4()}", "type": "going_racing",
                   "entries": [{"horse_id": HS[2]["id"], "race_date": D(0), "racecourse": C, "staff_ids": []}]})
        if r.ok:
            CTX["msgs"].append(r.json()["id"])
        assert r.status_code == 422, r.text


if __name__ == "__main__":  # without pytest this uses the MAIN preview DB: `seed` (UI checks) / no arg = cleanup what seed left
    import sys
    if sys.argv[1:] == ["seed"]:
        g = setup_cleanup.__wrapped__()
        next(g)
        TestRaceTimeReserve().test_post_going_racing_with_reserve()
        json.dump(CTX, open(CTX_FILE, "w"))
        print("seeded", CTX)
    else:
        ctx = json.load(open(CTX_FILE))
        ctx["msgs"] += [m["id"] for m in db.messages.find({"client_id": {"$regex": f"^{TAG}"}}, {"id": 1})]  # UI-posted messages carry their own client ids; see ui list
        cleanup(ctx)
        print("cleaned")
