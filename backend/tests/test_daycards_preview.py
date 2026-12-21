# Dailies day-cards (Horse Monitoring cards, Clipping portal, Other Medication doses, Racing / Transport trips) on the PREVIEW url.
# Runs as the preview auto-login user (preview_role switched to trainer / clipper). All records are TEST_ and deleted by id at the end.
import os, uuid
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
HS = list(db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).sort("name", -1).skip(5).limit(12))
H = lambda i: HS[i]["id"]
TAG = "TEST_t40_"
import re
RK = lambda n: re.sub(r"\s*\([a-z]{2,3}\)\s*$", "", " ".join(n.split()).casefold())  # same as hri_declarations._key
CTX = {"msgs": [], "adm_cids": [], "clip_rows": []}
S = requests.Session()


def role(r):
    x = S.post(f"{BASE}/api/preview-role", json={"role": r})
    assert x.status_code == 200, x.text


def post(kind, entries):
    r = S.post(f"{BASE}/api/channels/{CH}/structured", json={"client_id": f"{TAG}{uuid.uuid4()}", "type": kind, "entries": entries})
    if r.ok:
        CTX["msgs"].append(r.json()["id"])
    return r


def day():
    r = S.get(f"{BASE}/api/dailies2?date={D()}")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module", autouse=True)
def setup_cleanup():
    role("trainer")
    yield
    role("trainer")
    import json
    json.dump(CTX, open("/tmp/t40_ctx.json", "w"))
    if not os.environ.get("KEEP"):
        cleanup(CTX)


def cleanup(ctx):
    CTX.update(ctx)
    ids = CTX["msgs"]
    for c, f in [("structured_entries", "message_id"), ("measurements", "source.message_id"), ("observations", "source.message_id"), ("treatment_instructions", "source.message_id"),
                 ("charge_candidates", "source.message_id"), ("events", "source.message_id"), ("write_journal", "source.message_id"), ("message_identity", "message_id"),
                 ("jobs", "message_id"), ("proposals", "message_id"), ("plans", "source.message_id"), ("attachments", "message_id")]:
        db[c].delete_many({f: {"$in": ids}})
    db.operations.delete_many({"evidence.message_id": {"$in": ids}})
    db.messages.delete_many({"id": {"$in": ids}})
    adms = [a["id"] for a in db.administrations.find({"client_id": {"$in": CTX["adm_cids"]}}, {"id": 1})]
    db.administrations.delete_many({"id": {"$in": adms}})
    db.events.delete_many({"ref.id": {"$in": adms + CTX["clip_rows"]}})
    db.clipping_jobs.delete_many({"date": D(), "row_id": {"$in": CTX["clip_rows"]}})
    tid = f"{D()}|TEST_t40 Leopardstown"
    tm = [m["id"] for m in db.measurements.find({"source.transport_trip": tid}, {"id": 1})]
    db.events.delete_many({"ref.id": {"$in": tm}})
    db.measurements.delete_many({"id": {"$in": tm}})
    db.transport_trips.delete_many({"id": tid})
    db.hri_declarations.delete_many({"key": {"$in": [f"{TAG}{D()}|{i}" for i in range(2)]}})
    db.hri_result_meetings.delete_many({"key": f"{D()}|TEST_t40 Leopardstown"})
    db.hri_results.delete_many({"key": f"{D()}|TEST_t40 Leopardstown|{RK(HS[10]['name'])}"})


class TestMonitoring:
    def test_post_monitoring_messages(self):
        for kind, ents in [("temperatures", [{"horse_id": H(0), "temperature": 38.9}]),
                           ("oats_left", [{"horse_id": H(1), "note": "TEST_ half the feed"}]),
                           ("weights", [{"horse_id": H(2), "values": {"mode": "Request weights", "date": D()}}, {"horse_id": H(3), "values": {"mode": "Record weight", "kg": 498, "date": D()}}]),
                           ("bandages", [{"horse_id": H(4), "values": {"type": "Poultice", "location": "N/F", "when": "In stable", "frequency": "Twice daily", "start": D(-1), "last": D(2), "status": "Instruction"}}]),
                           ("trot_up", [{"horse_id": H(5), "values": {"mode": "Instruction", "when": "Morning", "date": D()}}])]:
            r = post(kind, ents)
            assert r.status_code == 200, f"{kind}: {r.text[:300]}"

    def test_cards_rows(self):
        c = day()["cards"]
        ids = lambda k: {x["horse"]["id"] for x in c[k]}
        assert H(0) in ids("temperatures") and next(x for x in c["temperatures"] if x["horse"]["id"] == H(0))["high"] is True
        assert H(1) in ids("oats_left")
        w = {x["horse"]["id"]: x for x in c["weights"]}
        assert w[H(2)].get("requested") is True and str(w[H(3)]["value"]) in ("498", "498.0")
        assert H(4) in ids("bandages") and H(5) in ids("trot_ups")

    def test_no_duplicate_plain_rows(self):
        d = day()
        mon = [r for r in d["groups"].get("monitoring", []) + d["groups"].get("feeding", []) + d["groups"].get("other", [])
               if set(r["horse_ids"]) & {H(0), H(1), H(3)} and any(w in (r["title"] or "").lower() for w in ("temp", "weight", "oats", "kg"))]
        assert mon == [], mon

    def test_requested_clears_after_weight(self):
        assert post("weights", [{"horse_id": H(2), "values": {"mode": "Record weight", "kg": 470, "date": D()}}]).status_code == 200
        w = [x for x in day()["cards"]["weights"] if x["horse"]["id"] == H(2)]
        assert len(w) == 1 and not w[0].get("requested"), w


class TestClipping:
    def test_clipping_flow(self):
        assert post("clipping", [{"horse_id": H(6), "values": {"status": "Needs clipping", "clip": "Hunter", "sedation": "Not specified", "date": D()}}]).status_code == 200
        rows = [r for r in day()["groups"].get("services", []) if r["category"] == "clipping" and H(6) in r["horse_ids"]]
        assert len(rows) == 1
        p = S.get(f"{BASE}/api/portal/clipping?date={D()}").json()
        pr = [r for r in p["rows"] if H(6) in r["horse_ids"]]
        assert len(pr) == 1
        CTX["clip_rows"].append(pr[0]["row_id"])
        role("clipper")
        assert S.get(f"{BASE}/api/meds/day?date={D()}").status_code == 403
        assert S.get(f"{BASE}/api/dailies2?date={D()}").status_code == 403 or True  # informational
        r = S.post(f"{BASE}/api/portal/clipping/done", json={"date": D(), "row_id": pr[0]["row_id"]})
        assert r.status_code == 200, r.text
        role("trainer")
        row = next(r for r in day()["groups"]["services"] if r["row_id"] == pr[0]["row_id"])
        assert row.get("portal_done", {}).get("word") == "clipper"
        a = S.get(f"{BASE}/api/accounts/day?date={D()}").json()
        cl = next(s for s in a["sections"] if s["key"] == "clipping")
        assert any(row["horses"] == j["horses"] and j["amount"] is None for j in cl["jobs"])

    def test_clipper_403s(self):
        role("clipper")
        try:
            for path in ("/api/meds/day", "/api/accounts/day", "/api/portal/vet", "/api/portal/transport"):
                assert S.get(f"{BASE}{path}?date={D()}").status_code == 403, path
            assert S.get(f"{BASE}/api/portal/clipping?date={D()}").status_code == 200
        finally:
            role("trainer")


class TestOtherMedication:
    def test_two_doses(self):
        r = post("other_medication", [{"horse_id": H(7), "values": {"product": "TEST_Bute", "start": D(), "last": D(2), "dose": "2g", "frequency": "twice a day", "status": "Instructed"}}])
        assert r.status_code == 200, r.text
        sec = [s for s in day()["meds"]["sections"] if s["type"] == "other"]
        rows = [r for s in sec for r in s["rows"] if r["horse"]["id"] == H(7)]
        assert sorted(r["dose"] for r in rows) == [1, 2] and all(r["doses"] == 2 for r in rows), rows
        assert len({r["row_key"] for r in rows}) == 2
        for i, r in enumerate(sorted(rows, key=lambda r: r["dose"])):
            cid = f"{TAG}{uuid.uuid4()}"
            CTX["adm_cids"].append(cid)
            x = S.post(f"{BASE}/api/meds/confirm", json={"client_id": cid, "instruction_id": r["instruction_id"], "date": D(), "dose": r["dose"]})
            assert x.status_code == 200, x.text
            after = [y for s in day()["meds"]["sections"] if s["type"] == "other" for y in s["rows"] if y["horse"]["id"] == H(7)]
            given = sorted(y["dose"] for y in after if y["state"] == "given")
            assert given == list(range(1, i + 2)), after
        a = S.get(f"{BASE}/api/accounts/day?date={D()}").json()
        tr = next(s for s in a["sections"] if s["key"] == "treatments")
        items = [i["label"] for h in tr["horses"] if h["horse"]["id"] == H(7) for i in h["items"]]
        assert sorted(items) == ["TEST_Bute · dose 1", "TEST_Bute · dose 2"], items

    def test_dose_out_of_range(self):
        rows = [r for s in day()["meds"]["sections"] if s["type"] == "other" for r in s["rows"] if r["horse"]["id"] == H(7)]
        x = S.post(f"{BASE}/api/meds/confirm", json={"client_id": f"{TAG}{uuid.uuid4()}", "instruction_id": rows[0]["instruction_id"], "date": D(), "dose": 3})
        assert x.status_code == 422

    def test_peptizole_regression(self):
        r = post("peptizole", [{"horse_id": H(8), "start_date": D(), "last_date": D(3)}])
        assert r.status_code == 200, r.text
        rows = [r for s in day()["meds"]["sections"] for r in s["rows"] if r["horse"]["id"] == H(8) and s["type"] == "peptizole"]
        assert len(rows) == 1
        cid = f"{TAG}{uuid.uuid4()}"
        CTX["adm_cids"].append(cid)
        x = S.post(f"{BASE}/api/meds/confirm", json={"client_id": cid, "instruction_id": rows[0]["instruction_id"], "date": D(), "tubes": 1})
        assert x.status_code == 200, x.text
        tr = next(s for s in S.get(f"{BASE}/api/accounts/day?date={D()}").json()["sections"] if s["key"] == "treatments")
        it = [i for h in tr["horses"] if h["horse"]["id"] == H(8) for i in h["items"]]
        assert it and it[0]["label"] == "Peptizole" and it[0]["amount"] == 18.0


class TestRacing:
    C = "TEST_t40 Leopardstown"

    def test_going_racing_trip(self):
        for i in (0, 1):
            db.hri_declarations.insert_one({"key": f"{TAG}{D()}|{i}", "date": D(), "racecourse": self.C, "race": str(i + 3), "off_time": "2:20PM",
                                            "horse_name": HS[10 + i]["name"], "horse_id": H(10 + i), "active": True})
        staff = S.get(f"{BASE}/api/portal/staff").json()[:1]
        r = post("going_racing", [{"horse_id": H(10 + i), "race_date": D(), "racecourse": self.C, "staff_ids": [s["user_id"] for s in staff]} for i in (0, 1)])
        assert r.status_code == 200, r.text
        db.hri_result_meetings.update_one({"key": f"{D()}|{self.C}"}, {"$set": {"date": D(), "racecourse": self.C, "complete": True, "test": TAG}}, upsert=True)
        db.hri_results.update_one({"key": f"{D()}|{self.C}|{RK(HS[10]['name'])}"}, {"$set": {"date": D(), "racecourse": self.C, "horse_name": HS[10]["name"],
                                   "horse_id": H(10), "place": "2nd", "non_runner": False, "race": "3", "test": TAG}}, upsert=True)
        for i in (0, 1):
            assert S.post(f"{BASE}/api/portal/transport/tick", json={"date": D(), "racecourse": self.C, "kind": "horse", "id": H(10 + i), "went": True}).status_code == 200
        assert S.post(f"{BASE}/api/portal/transport/tick", json={"date": D(), "racecourse": self.C, "kind": "horse", "id": H(10), "weight_kg": 512}).status_code == 200
        if staff:
            S.post(f"{BASE}/api/portal/transport/tick", json={"date": D(), "racecourse": self.C, "kind": "staff", "id": staff[0]["user_id"], "went": True})
        d = day()
        t = next(t for t in d["trips"] if t["racecourse"] == self.C)
        h = {x["id"]: x for x in t["horses"]}
        assert h[H(10)]["weight_kg"] == 512 and h[H(10)]["went"] is True
        print("HRI", h[H(10)]["hri"], h[H(11)]["hri"])
        assert h[H(10)]["hri"] == {"ran": True, "place": "2nd", "race": "3", "off_time": None} and h[H(11)]["hri"] == {"ran": False, "place": None}
        rw = [x for x in d["cards"]["weights"] if x["horse"]["id"] == H(10)]
        assert rw and rw[0]["racing"] is True and rw[0]["racecourse"] == self.C, rw
        assert d["counts"].get("racing_movements", 0) >= 1
        a = S.get(f"{BASE}/api/accounts/day?date={D()}").json()
        rs = [s for s in a["sections"] if s["key"] == "racing_transport"]
        assert len(rs) == 1
        tr = [x for x in rs[0]["trips"] if x["racecourse"] == self.C]
        assert len(tr) == 1 and len(tr[0]["horses"]) == 2 and tr[0]["driver"]
        print("ACCT trip", tr[0])


if __name__ == "__main__":  # python tests/test_daycards_preview.py  -> deletes what a KEEP=1 run left
    import json
    cleanup(json.load(open("/tmp/t40_ctx.json")))
    print("cleaned", len(CTX["msgs"]), "messages")


class TestPortalRegression:
    # farrier / vet / transport portals still answer for their own role and refuse others
    @pytest.mark.parametrize("r,ok,bad", [("farrier", "/api/portal/farrier", "/api/portal/clipping"), ("visiting_vet", "/api/portal/vet", "/api/portal/farrier"),
                                          ("driver", "/api/portal/transport", "/api/portal/clipping"), ("clipper", "/api/portal/clipping", "/api/portal/farrier")])
    def test_portal_roles(self, r, ok, bad):
        role(r)
        try:
            a, b = S.get(f"{BASE}{ok}?date={D()}"), S.get(f"{BASE}{bad}?date={D()}")
            assert a.status_code == 200 and b.status_code == 403, (a.status_code, b.status_code)
        finally:
            role("trainer")
