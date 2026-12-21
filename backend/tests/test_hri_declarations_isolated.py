# Going Racing from HRI declarations: GET /portal/declarations, going_racing validation, driver staff, refresh/cron guards.
# ISOLATED backend only (:8002, db test_database_reliability). Seed first: python /app/scripts/decl_seed_isolated.py
#   cd /app/backend && python -m pytest tests/test_hri_declarations_isolated.py -q -p no:xdist
# NEVER call POST /portal/declarations/refresh as an allowed role (it logs in to the customer's real HRI account).
import os
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pymongo
import pytest
import requests
from dotenv import load_dotenv

ISO = "http://localhost:8002/api"
TOM = (datetime.now(ZoneInfo("Europe/Dublin")).date() + timedelta(days=1)).isoformat()
S = requests.Session()
load_dotenv("/app/backend/.env")
DB = pymongo.MongoClient(os.environ["MONGO_URL"])["test_database_reliability"]


def role(r):
    assert S.post(f"{ISO}/preview-role", json={"role": r}).status_code == 200


@pytest.fixture(scope="module", autouse=True)
def back_to_trainer():
    if S.get(f"{ISO}/health", timeout=5).status_code != 200:
        pytest.skip("isolated backend not running")
    role("trainer")
    yield
    role("trainer")


@pytest.fixture(scope="module")
def ctx():
    chans = S.get(f"{ISO}/channels").json()
    chans = chans if isinstance(chans, list) else chans["channels"]
    d = S.get(f"{ISO}/portal/declarations", params={"date": TOM}).json()
    m = {x["racecourse"]: x["horses"] for x in d["meetings"]}
    withdrawn = DB.hri_declarations.find_one({"key": {"$regex": "^TEST_"}, "date": TOM, "active": False})
    return {"cid": next(c["id"] for c in chans if c["name"] == "Work"), "decl": d, "m": m, "withdrawn": withdrawn}


def post(cid, entries):
    return S.post(f"{ISO}/channels/{cid}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "going_racing", "entries": entries})


# --- GET /portal/declarations ---
class TestDeclarations:
    def test_grouped_meetings(self, ctx):
        m = ctx["m"]
        assert set(m) == {"Leopardstown", "Limerick"}
        assert len(m["Leopardstown"]) == 3 and len(m["Limerick"]) == 3
        assert any(h["horse_id"] is None and h["name"] == "Not In Yard (IRE)" for h in m["Limerick"])
        for hs in m.values():
            for h in hs:
                assert {"horse_id", "name", "race", "off_time"} <= set(h)

    def test_withdrawn_excluded(self, ctx):
        names = {h["name"] for hs in ctx["m"].values() for h in hs}
        assert ctx["withdrawn"] and ctx["withdrawn"]["horse_name"] not in names

    def test_empty_day(self):
        d = S.get(f"{ISO}/portal/declarations", params={"date": "2026-12-30"}).json()
        assert d["meetings"] == []


# --- POST structured going_racing ---
class TestGoingRacing:
    def test_declared_ok(self, ctx):
        h = ctx["m"]["Limerick"][0]
        r = post(ctx["cid"], [{"horse_id": h["horse_id"], "race_date": TOM, "racecourse": "Limerick", "staff_ids": []}])
        assert r.status_code == 200, r.text
        body = r.json()
        txt = str(body)
        assert h["race"] in txt and h["off_time"] in txt, txt[:600]

    def test_undeclared(self, ctx):
        decl = {h["horse_id"] for hs in ctx["m"].values() for h in hs}
        other = next(h for h in S.get(f"{ISO}/horses").json() if h["id"] not in decl and h.get("status") == "active")
        r = post(ctx["cid"], [{"horse_id": other["id"], "race_date": TOM, "racecourse": "Limerick"}])
        assert r.status_code == 422 and "is not declared at Limerick" in r.text, r.text

    def test_withdrawn(self, ctx):
        w = ctx["withdrawn"]
        r = post(ctx["cid"], [{"horse_id": w["horse_id"], "race_date": TOM, "racecourse": "Limerick"}])
        assert r.status_code == 422 and "not declared" in r.text, r.text

    def test_wrong_course(self, ctx):
        h = ctx["m"]["Leopardstown"][0]
        r = post(ctx["cid"], [{"horse_id": h["horse_id"], "race_date": TOM, "racecourse": "Limerick"}])
        assert r.status_code == 422 and "not declared at Limerick" in r.text, r.text

    def test_wrong_date(self, ctx):
        h = ctx["m"]["Leopardstown"][0]
        r = post(ctx["cid"], [{"horse_id": h["horse_id"], "race_date": "2026-12-30", "racecourse": "Leopardstown"}])
        assert r.status_code == 422, r.text

    def test_two_meetings(self, ctx):
        a, b = ctx["m"]["Leopardstown"][1], ctx["m"]["Limerick"][1]
        r = post(ctx["cid"], [{"horse_id": a["horse_id"], "race_date": TOM, "racecourse": "Leopardstown"},
                              {"horse_id": b["horse_id"], "race_date": TOM, "racecourse": "Limerick"}])
        assert r.status_code == 422, r.text


# --- staff incl. drivers ---
class TestDriverStaff:
    def test_driver_in_staff_and_accepted(self, ctx):
        uid = f"TEST_driver_{uuid.uuid4().hex[:6]}"
        DB.users.insert_one({"user_id": uid, "name": "TEST_ Lorry Driver", "role": "driver", "active": True, "env": "preview"})
        try:
            st = S.get(f"{ISO}/portal/staff").json()
            me = next((s for s in st if s["user_id"] == uid), None)
            assert me and me["role"] == "driver", "driver missing from /portal/staff"
            h = ctx["m"]["Leopardstown"][2]
            r = post(ctx["cid"], [{"horse_id": h["horse_id"], "race_date": TOM, "racecourse": "Leopardstown", "staff_ids": [uid]}])
            assert r.status_code == 200, r.text
            assert "TEST_ Lorry Driver" in r.text
        finally:
            DB.users.delete_one({"user_id": uid})


# --- refresh / cron guards (no real HRI call) ---
class TestGuards:
    def test_refresh_forbidden_for_staff(self):
        role("yard_staff")
        try:
            assert S.post(f"{ISO}/portal/declarations/refresh").status_code == 403
        finally:
            role("trainer")

    def test_cron_no_bearer(self):
        assert S.post(f"{ISO}/cron/hri-declarations").status_code == 401
        assert S.post(f"{ISO}/cron/hri-declarations", headers={"Authorization": "Bearer wrong"}).status_code == 401
