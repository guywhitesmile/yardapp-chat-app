# Accounts-by-day, Vet portal, Transport portal, Going Racing chat, portal role guard.
# Runs ONLY against the isolated backend (:8002, db test_database_reliability) using preview auto-login + POST /api/preview-role.
#   cd /app/backend && python -m pytest tests/test_portals_accounts_isolated.py -q -p no:xdist
import os
import uuid
from datetime import date, datetime, timedelta

import pytest
import requests

ISO = "http://localhost:8002/api"
try:
    from zoneinfo import ZoneInfo
    T = datetime.now(ZoneInfo("Europe/Dublin")).date()
except Exception:
    T = date.today()
D = lambda n: (T + timedelta(days=n)).isoformat()
S = requests.Session()


def role(r):
    x = S.post(f"{ISO}/preview-role", json={"role": r})
    assert x.status_code == 200, x.text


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
    hs = S.get(f"{ISO}/horses").json()
    hs = hs if isinstance(hs, list) else hs["horses"]
    md = S.get(f"{ISO}/meds/day", params={"date": D(0)}).json()
    busy = {r["horse"]["id"] for s in md["sections"] for r in s["rows"]}
    busy |= {h["id"] for t in S.get(f"{ISO}/portal/transport", params={"date": D(0)}).json()["trips"] for h in t["horses"]}
    free = [h for h in hs if h["id"] not in busy and h.get("status") == "active"]
    staff = S.get(f"{ISO}/portal/staff").json()
    return {"cid": next(c["id"] for c in chans if c["name"] == "Work"), "free": free, "staff": staff}


def declare(h, day, course):  # Going Racing needs an HRI declaration (rule added after this test was written)
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])["test_database_reliability"]
    db.hri_declarations.update_one({"key": f"{day}|{course}|{h['name'].casefold()}"}, {"$set": {"date": day, "racecourse": course, "race": "1", "off_time": "1:00PM",
                                   "race_name": "TEST race", "horse_name": h["name"], "horse_id": h["id"], "active": True, "fixture": "TEST"}}, upsert=True)


def post(cid, typ, entries):
    return S.post(f"{ISO}/channels/{cid}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": typ, "entries": entries})


def section(d, key):
    return next(s for s in d["sections"] if s["key"] == key)


# --- Accounts: treatments pricing ---
class TestAccountsTreatments:
    def test_peptizole_antepsin_prices(self, ctx):
        hp, ha = ctx["free"][0], ctx["free"][1]
        assert post(ctx["cid"], "peptizole", [{"horse_id": hp["id"], "start_date": D(0), "last_date": D(3)}]).status_code == 200
        assert post(ctx["cid"], "antepsin", [{"horse_id": ha["id"], "start_date": D(0), "last_date": D(3)}]).status_code == 200
        md = S.get(f"{ISO}/meds/day", params={"date": D(0)}).json()
        rows = {r["horse"]["id"]: r for s in md["sections"] for r in s["rows"]}
        for h in (hp, ha):
            r = S.post(f"{ISO}/meds/confirm", json={"client_id": f"TEST_{uuid.uuid4()}", "instruction_id": rows[h["id"]]["instruction_id"], "date": D(0), "status": "given", "tubes": 2})
            assert r.status_code == 200, r.text
        a = S.get(f"{ISO}/accounts/day", params={"date": D(0)}).json()
        tr = section(a, "treatments")
        byh = {x["horse"]["id"]: x["items"] for x in tr["horses"]}
        assert byh[hp["id"]][0]["unit_price"] == 18 and byh[hp["id"]][0]["amount"] == 36 and byh[hp["id"]][0]["qty"] == 2
        assert byh[ha["id"]][0]["unit_price"] == 6.25 and byh[ha["id"]][0]["amount"] == 12.5
        assert tr["total"] >= 48.5 and a["total"] == round(sum(s["total"] for s in a["sections"]), 2)
        assert [s["key"] for s in a["sections"]] == ["treatments", "veterinary", "clipping", "chiropractor", "physio", "racing_transport"]  # farrier is never an owner charge (2026-12-21)

    def test_accounts_role_guard(self):
        for r in ("barn_manager", "yard_staff", "driver", "visiting_vet"):
            role(r)
            x = S.get(f"{ISO}/accounts/day")
            assert x.status_code == 403, (r, x.status_code)
        for r in ("accounts", "admin", "trainer"):
            role(r)
            assert S.get(f"{ISO}/accounts/day").status_code == 200, r
        role("trainer")

    def test_bad_date(self):
        assert S.get(f"{ISO}/accounts/day", params={"date": "2026-13-45"}).status_code == 422


# --- Racecourse distances ---
class TestRacecourses:
    def test_set_miles(self):
        r = S.post(f"{ISO}/accounts/racecourses", json={"name": "Fairyhouse", "miles": 40})
        assert r.status_code == 200 and next(c for c in r.json() if c["name"] == "Fairyhouse")["miles"] == 40
        assert S.post(f"{ISO}/accounts/racecourses", json={"name": "Fairyhouse", "miles": -3}).status_code == 422
        assert S.post(f"{ISO}/accounts/racecourses", json={"name": "Fairyhouse", "miles": 5000}).status_code == 422
        role("yard_staff")
        assert S.post(f"{ISO}/accounts/racecourses", json={"name": "Fairyhouse", "miles": 41}).status_code == 403
        role("trainer")


# --- Going Racing + Transport portal ---
class TestGoingRacingTransport:
    def test_going_racing_validation(self, ctx):
        h = ctx["free"][2:4]
        assert post(ctx["cid"], "going_racing", [{"horse_id": h[0]["id"], "race_date": D(0), "racecourse": "Ascot", "staff_ids": []}]).status_code == 422
        r = post(ctx["cid"], "going_racing", [{"horse_id": h[0]["id"], "race_date": D(0), "racecourse": "Fairyhouse"},
                                             {"horse_id": h[1]["id"], "race_date": D(0), "racecourse": "Navan"}])
        assert r.status_code == 422
        assert post(ctx["cid"], "going_racing", [{"horse_id": h[0]["id"], "race_date": D(0), "racecourse": "Fairyhouse", "staff_ids": ["nope"]}]).status_code == 422

    def test_going_racing_and_ticks(self, ctx):
        h = ctx["free"][2:4]
        st = ctx["staff"][:2]
        for x in h:
            declare(x, D(0), "Fairyhouse")
        r = post(ctx["cid"], "going_racing", [{"horse_id": x["id"], "race_date": D(0), "racecourse": "Fairyhouse", "staff_ids": [s["user_id"] for s in st]} for x in h])
        assert r.status_code == 200, r.text
        m = r.json()
        assert "Staff:" in (m.get("text") or ""), m.get("text")
        t = next(x for x in S.get(f"{ISO}/portal/transport", params={"date": D(0)}).json()["trips"] if x["racecourse"] == "Fairyhouse")
        assert t["miles_one_way"] == 40 and t["miles_return"] == 80
        assert {x["id"] for x in h} <= {x["id"] for x in t["horses"]} and {s["user_id"] for s in st} <= {x["id"] for x in t["staff"]}
        role("driver")
        tk = lambda **k: S.post(f"{ISO}/portal/transport/tick", json={"date": D(0), "racecourse": "Fairyhouse", **k})
        assert tk(kind="horse", id=h[0]["id"], weight_kg=200).status_code == 422
        assert tk(kind="horse", id=h[0]["id"], weight_kg=900).status_code == 422
        assert tk(kind="staff", id=st[0]["user_id"], weight_kg=500).status_code == 422
        assert tk(kind="horse", id="nope", went=True).status_code == 404
        r = tk(kind="horse", id=h[0]["id"], weight_kg=505.4)
        assert r.status_code == 200, r.text
        hh = next(x for x in r.json()["horses"] if x["id"] == h[0]["id"])
        assert hh.get("went") is None and hh["weight_kg"] == 505.4  # a weight alone no longer counts as proof of travel (audit 2026-12-21)
        assert tk(kind="horse", id=h[0]["id"], went=True).status_code == 200
        assert tk(kind="horse", id=h[1]["id"], went=True).status_code == 200
        assert tk(kind="staff", id=st[0]["user_id"], went=True).status_code == 200
        future = post  # noqa
        assert S.get(f"{ISO}/portal/vet").status_code == 403
        role("trainer")
        d2 = S.get(f"{ISO}/dailies2", params={"date": D(0)}).json()
        assert any(w["horse"]["id"] == h[0]["id"] and float(w["value"]) == 505.4 and w["racing"] for w in d2["cards"]["weights"])  # racing weights now sit in the Weights card
        a = S.get(f"{ISO}/accounts/day", params={"date": D(0)}).json()
        tr = next(x for x in section(a, "racing_transport")["trips"] if x["racecourse"] == "Fairyhouse")  # racing + transport merged into one section
        assert tr["miles_return"] == 80 and st[0]["name"] in tr["staff"] and st[1]["name"] not in tr["staff"] and tr["amount"] is None
        assert {x["name"] for x in tr["horses"]} == {h[0]["name"], h[1]["name"]}
        hp = S.get(f"{ISO}/horses/{h[0]['id']}").json()
        assert "505.4" in str(hp), "racing weight not in horse profile"

    def test_future_tick_422(self, ctx):
        h = ctx["free"][4]
        declare(h, D(2), "Navan")
        assert post(ctx["cid"], "going_racing", [{"horse_id": h["id"], "race_date": D(2), "racecourse": "Navan"}]).status_code == 200
        r = S.post(f"{ISO}/portal/transport/tick", json={"date": D(2), "racecourse": "Navan", "kind": "horse", "id": h["id"], "went": True})
        assert r.status_code == 422


# --- Vet portal ---
class TestVetPortal:
    def test_scope_to_vet_portal_and_accounts(self, ctx):
        h = ctx["free"][5]
        r = post(ctx["cid"], "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Request scope", "date": D(0)}}])
        assert r.status_code == 200, r.text
        role("visiting_vet")
        v = S.get(f"{ISO}/portal/vet", params={"date": D(0)}).json()
        row = next(x for x in v["rows"] if h["id"] in x["horse_ids"])
        assert S.get(f"{ISO}/portal/transport").status_code == 403
        assert S.get(f"{ISO}/horses").status_code == 403
        assert S.get(f"{ISO}/me").status_code == 200
        assert S.post(f"{ISO}/portal/vet/done", json={"date": D(1), "row_id": row["row_id"]}).status_code == 422
        assert S.post(f"{ISO}/portal/vet/done", json={"date": D(0), "row_id": "nope"}).status_code == 404
        assert S.post(f"{ISO}/portal/vet/done", json={"date": D(0), "row_id": row["row_id"], "result": "TEST result"}).status_code == 200
        v2 = S.get(f"{ISO}/portal/vet", params={"date": D(0)}).json()
        assert next(x for x in v2["rows"] if x["row_id"] == row["row_id"])["done"]["done_by_name"]
        role("trainer")
        a = S.get(f"{ISO}/accounts/day", params={"date": D(0)}).json()
        assert any(h["name"] in j["horses"] and j["amount"] is None for j in section(a, "veterinary")["jobs"])
        d2 = S.get(f"{ISO}/dailies2", params={"date": D(0)}).json()
        vr = next(x for x in d2["groups"]["veterinary"] if x["row_id"] == row["row_id"])
        assert vr.get("portal_done")  # renamed from vet_done when the farrier and clipping portals were added
        # untick (soft)
        role("visiting_vet")
        assert S.post(f"{ISO}/portal/vet/done", json={"date": D(0), "row_id": row["row_id"], "done": False}).status_code == 200
        assert next(x for x in S.get(f"{ISO}/portal/vet", params={"date": D(0)}).json()["rows"] if x["row_id"] == row["row_id"])["done"] is None
        role("trainer")
        a = S.get(f"{ISO}/accounts/day", params={"date": D(0)}).json()
        assert not any(h["name"] in j["horses"] for j in section(a, "veterinary")["jobs"])
        # retick for UI checks
        role("visiting_vet")
        assert S.post(f"{ISO}/portal/vet/done", json={"date": D(0), "row_id": row["row_id"], "result": "TEST result"}).status_code == 200
        role("trainer")

    def test_vet_board_creates_row(self, ctx):
        h = ctx["free"][6]
        import structured_forms as sf  # noqa
        fields = sf.FORMS["vet_board"]["fields"]
        vals = {}
        for f in fields:
            if f.get("req") and f["kind"] == "chips":
                vals[f["k"]] = f["options"][0]
            if f["kind"] == "date":
                vals[f["k"]] = D(0)
        r = post(ctx["cid"], "vet_board", [{"horse_id": h["id"], "values": vals}])
        assert r.status_code == 200, r.text
        d2 = S.get(f"{ISO}/dailies2", params={"date": D(0)}).json()
        assert any(h["id"] in (x.get("horse_ids") or []) for x in d2["groups"].get("veterinary", []))


# --- Portal role guard ---
class TestPortalGuard:
    @pytest.mark.parametrize("r", ["driver", "visiting_vet"])
    def test_guard(self, r):
        role(r)
        try:
            for p in ("/horses", "/channels", "/dailies2?date=" + D(0), "/meds/day", "/users"):
                x = S.get(f"{ISO}{p}")
                assert x.status_code == 403 and "portal" in x.text, (r, p, x.status_code, x.text[:100])
            assert S.get(f"{ISO}/me").status_code == 200
        finally:
            role("trainer")
