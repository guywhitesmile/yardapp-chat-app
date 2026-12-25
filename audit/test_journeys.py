"""End-to-end journeys through the real YardApp backend (audit server, fictional `_audit` database, no AI, no notifications).
Each test follows one workflow from the chat entry to Dailies, the portals, the horse record and Accounts, and records what the
code does today, including corrections, cancellations and repeated submissions. Run: python audit/audit_env.py test
Tests marked `xfail(strict=True)` document a known gap: they pass only while the gap exists."""
import os
import uuid
from datetime import date, timedelta

import pytest
import requests

HTTP = requests.Session()  # one kept-alive connection pool: the container has only ~1000 local ports
from pymongo import MongoClient

BASE = f"http://127.0.0.1:{os.environ.get('AUDIT_PORT', '8030')}"
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
assert DB.name.endswith("_audit")


def today():
    return HTTP.get(f"{BASE}/api/meds/day", headers=H("demo_trainer")).json()["date"]


def D(n=0):
    return (date.fromisoformat(today()) + timedelta(days=n)).isoformat()


_N = iter(range(10**9))


def H(user):
    # the suite sends thousands of requests from one address; each block of 500 uses its own address so the per-address limit
    # (600 a minute) is not what is being tested here
    return {"X-Audit-User": user, "X-Forwarded-For": f"10.77.{next(_N) // 500 % 250}.1"}


def call(user, method, path, **kw):
    return HTTP.request(method, BASE + path, headers=H(user), timeout=60, **kw)


def cid(name="Work"):
    return DB.channels.find_one({"name": name})["id"]


def horse(barn="A", skip=0):
    return list(DB.horses.find({"status": "active", "barn_id": barn}, {"_id": 0, "id": 1, "name": 1}).sort("name", -1).skip(skip).limit(1))[0]


def structured(user, kind, entries, channel="Work", client_id=None):
    return call(user, "POST", f"/api/channels/{cid(channel)}/structured", json={"client_id": client_id or f"AUDIT_{uuid.uuid4()}", "type": kind, "entries": entries})


def accounts(day=None):
    a = call("demo_trainer", "GET", f"/api/accounts/day?date={day or today()}").json()
    return {s["key"]: s for s in a["sections"]}, a


def meds_rows(day, user="demo_trainer"):
    m = call(user, "GET", f"/api/meds/day?date={day}").json()
    return [r for s in m["sections"] for r in s["rows"]]


# ---------------------------------------------------------------- sign-in and roles
class TestRoles:
    def test_unsigned_refused(self):
        assert requests.get(f"{BASE}/api/me").status_code == 401

    def test_pending_user_blocked(self):
        assert call("audit_pending", "GET", "/api/channels").status_code == 403

    @pytest.mark.parametrize("user,own,other", [("audit_visiting_vet", "/api/portal/vet", "/api/portal/farrier"),
                                                ("audit_farrier", "/api/portal/farrier", "/api/portal/vet"),
                                                ("audit_clipper", "/api/portal/clipping", "/api/portal/transport"),
                                                ("audit_driver", "/api/portal/transport", "/api/portal/clipping")])
    def test_portal_users_see_only_their_portal(self, user, own, other):
        assert call(user, "GET", own).status_code == 200
        assert call(user, "GET", other).status_code == 403
        for p in ("/api/channels", "/api/dailies2", "/api/accounts/day", "/api/meds/day"):
            assert call(user, "GET", p).status_code == 403, p

    def test_accounts_by_day_restricted(self):
        assert call("demo_staff_a", "GET", "/api/accounts/day").status_code == 403
        assert call("demo_accounts", "GET", "/api/accounts/day").status_code == 200


# ---------------------------------------------------------------- Peptizole / Antepsin
class TestPeptizoleAntepsin:
    def test_course_ticks_accounts_and_corrections(self):
        h = horse("A")
        r = structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": D(-1), "last_date": D(2)}])
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        assert structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": D(0), "last_date": D(2)}]).status_code == 200
        rows = {x["type"]: x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]}
        assert rows["peptizole"]["phase"] == "continuing" and rows["antepsin"]["phase"] == "starters"
        # an instruction alone is never a dose: Accounts-by-day has nothing until a tick
        assert not [x for x in accounts()[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"]]
        # the legacy Accounts list does get a 'potential' MED charge per owner straight from the instruction
        # rule changed 2026-12-21 (single Accounts system): the older Accounts list no longer gets a charge from an instruction
        legacy = list(DB.charge_candidates.find({"source.message_id": mid}, {"_id": 0}))
        assert legacy == []
        c1 = f"AUDIT_{uuid.uuid4()}"
        t = call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": c1, "instruction_id": rows["peptizole"]["instruction_id"], "date": today(), "status": "given", "tubes": 2})
        assert t.status_code == 200, t.text
        again = call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": c1, "instruction_id": rows["peptizole"]["instruction_id"], "date": today(), "status": "given", "tubes": 2})
        assert again.json().get("repeat") is True  # same tick re-sent (offline retry): one record
        other = call("demo_barn_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": rows["peptizole"]["instruction_id"], "date": today(), "status": "given"})
        assert other.status_code == 409  # a second person ticking the same horse/day is refused
        a = call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": rows["antepsin"]["instruction_id"], "date": today(), "status": "given"})
        assert a.status_code == 200
        items = {i["label"]: i for x in accounts()[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"] for i in x["items"]}
        assert items["Peptizole"]["qty"] == 2 and items["Peptizole"]["amount"] == 36 and items["Antepsin"]["amount"] == 6.25
        # future days cannot be ticked
        assert call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": rows["antepsin"]["instruction_id"], "date": D(1), "status": "given"}).status_code == 422
        # an accidental tick is withdrawn (kept as 'corrected') and leaves Accounts
        assert call("demo_staff_a", "POST", f"/api/meds/administrations/{a.json()['administration']['id']}/correct", json={"reason": "audit: wrong horse"}).status_code == 200
        items = {i["label"] for x in accounts()[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"] for i in x["items"]}
        assert "Antepsin" not in items
        # cancelling stops future days; the confirmed day stays
        assert call("demo_staff_a", "POST", f"/api/meds/courses/{rows['peptizole']['instruction_id']}/cancel", json={"reason": "audit"}).status_code == 403
        assert call("demo_trainer", "POST", f"/api/meds/courses/{rows['peptizole']['instruction_id']}/cancel", json={"reason": "audit"}).status_code == 200
        assert not [x for x in meds_rows(D(1)) if x["horse"]["id"] == h["id"] and x["type"] == "peptizole"]
        assert [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"] and x["type"] == "peptizole" and x["state"] == "given"]

    def test_race_date_plan_validated(self):
        h = horse("A", 1)
        race = D(20)
        last = (date.fromisoformat(race) - timedelta(days=4)).isoformat()
        start = (date.fromisoformat(last) - timedelta(days=11)).isoformat()
        ok = structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": start, "last_date": last, "race_date": race, "days": 12,
                                                       "antepsin_start": (date.fromisoformat(start) + timedelta(days=3)).isoformat(),
                                                       "antepsin_last": (date.fromisoformat(race) - timedelta(days=1)).isoformat()}])
        assert ok.status_code == 200, ok.text
        bad = structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": start, "last_date": D(30), "race_date": race, "days": 12}])
        assert bad.status_code == 422

    def test_duplicate_submission_same_client_id(self):
        h = horse("B")
        c = f"AUDIT_{uuid.uuid4()}"
        a = structured("demo_trainer", "temperatures", [{"horse_id": h["id"], "temperature": 38.2}], client_id=c)
        b = structured("demo_trainer", "temperatures", [{"horse_id": h["id"], "temperature": 38.2}], client_id=c)
        assert a.json()["id"] == b.json()["id"] and b.json().get("duplicate") is True
        assert DB.measurements.count_documents({"source.message_id": a.json()["id"]}) == 1

    def test_yard_staff_course_is_not_a_tick_list(self):
        h = horse("A", 2)
        r = structured("demo_staff_a", "peptizole", [{"horse_id": h["id"], "start_date": D(0), "last_date": D(1)}])
        assert r.status_code == 200
        assert not [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]]  # only trainer / vet / barn manager instructions are scheduled


# ---------------------------------------------------------------- Vet, Farrier, Clipping portals
@pytest.mark.parametrize("kind,form,values,portal,user,section", [
    ("vet", "vet_board", {"procedure": "Bloods", "status": "Requested"}, "vet", "audit_visiting_vet", "veterinary"),
    ("vet", "stomach_scope", {"mode": "Request scope"}, "vet", "audit_visiting_vet", "veterinary"),
    ("farrier", "farrier", {"activity": "Front shoes", "status": "Requested"}, "farrier", "audit_farrier", "farrier"),
    ("clipping", "clipping", {"status": "Needs clipping", "clip": "Hunter"}, "clipping", "audit_clipper", "clipping"),
])
def test_portal_journey(kind, form, values, portal, user, section):
    h = horse("D", {"vet_board": 0, "stomach_scope": 1, "farrier": 2, "clipping": 3}[form])  # barn D: no seeded clipping requests
    r = structured("demo_barn_c", form, [{"horse_id": h["id"], "values": {**values, "date": today()}}])
    assert r.status_code == 200, r.text
    rows = [x for x in call(user, "GET", f"/api/portal/{portal}?date={today()}").json()["rows"] if h["name"] in x["horses"]]
    assert len(rows) == 1
    secs = lambda: accounts()[0]
    if section == "farrier":  # farrier work is not charged to owners (rule confirmed 2026-12-21): never in Accounts
        assert "farrier" not in secs()
    else:
        assert not [j for j in secs()[section]["jobs"] if h["name"] in j["horses"]]  # nothing chargeable until ticked
    t = call(user, "POST", f"/api/portal/{portal}/done", json={"date": today(), "row_id": rows[0]["row_id"], "result": "AUDIT result"})  # results-based vet work needs a result (2026-12-22)
    assert t.status_code == 200
    if section != "farrier":
        job = [j for j in secs()[section]["jobs"] if h["name"] in j["horses"]]
        assert job and job[0]["amount"] is None and job[0]["chargeability"] == "rule_to_agree"
    d = call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()
    grp = "veterinary" if kind == "vet" else "services"
    assert [x for x in d["groups"][grp] if x["row_id"] == rows[0]["row_id"] and x.get("portal_done")]
    # unticking removes it from Accounts again
    call(user, "POST", f"/api/portal/{portal}/done", json={"date": today(), "row_id": rows[0]["row_id"], "done": False})
    if section != "farrier":
        assert not [j for j in secs()[section]["jobs"] if h["name"] in j["horses"]]


# (the former strict-xfail test_deleted_message_leaves_portal_charge is superseded by
#  test_audit_findings.py::test_deleted_message_keeps_the_confirmed_service_for_review: confirmed work is kept and marked for review)


# ---------------------------------------------------------------- Horse Monitoring cards
def test_monitoring_cards():
    a, b, c, d, e = (horse("B", i) for i in range(1, 6))
    msgs = []
    post = lambda *x: msgs.append(r.json()["id"]) or r if (r := structured("demo_trainer", *x)).status_code == 200 else r  # noqa: E731
    assert post("temperatures", [{"horse_id": a["id"], "temperature": 38.9}]).status_code == 200
    assert post("oats_left", [{"horse_id": b["id"]}]).status_code == 200
    assert post("weights", [{"horse_id": c["id"], "values": {"mode": "Request weights", "date": today()}}]).status_code == 200
    assert post("bandages", [{"horse_id": d["id"], "values": {"type": "Poultice", "location": "N/F", "start": D(-1), "last": D(1), "status": "Instruction"}}]).status_code == 200
    assert post("trot_up", [{"horse_id": e["id"], "values": {"mode": "Instruction", "when": "Morning", "date": today()}}]).status_code == 200
    assert post("leavers", [{"horse_id": a["id"], "amount_left": "1", "temperature": 38.1}]).status_code == 200
    cards = call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()["cards"]
    names = lambda k: {x["horse"]["name"] for x in cards[k]}
    assert a["name"] in names("temperatures") and b["name"] in names("oats_left") and c["name"] in names("weights")
    assert d["name"] in names("bandages") and e["name"] in names("trot_ups")
    assert [x for x in cards["weights"] if x["horse"]["id"] == c["id"] and x.get("requested")]
    assert structured("demo_trainer", "weights", [{"horse_id": c["id"], "values": {"mode": "Record weight", "kg": 501, "date": today()}}]).status_code == 200
    w = [x for x in call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()["cards"]["weights"] if x["horse"]["id"] == c["id"]]
    assert len(w) == 1 and not w[0].get("requested")
    # none of these are chargeable: no Accounts item comes from any of these messages (other tests may charge the same shared horses)
    _, raw = accounts()
    assert not [m for m in msgs if m in str(raw)]


def test_other_medication_doses():
    h = horse("A", 3)
    r = structured("demo_trainer", "other_medication", [{"horse_id": h["id"], "values": {"product": "AUDIT_Bute", "start": today(), "last": D(1), "dose": "2g", "frequency": "every 12 hours", "status": "Instructed"}}])
    assert r.status_code == 200, r.text
    rows = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"] and x["type"] == "other"]
    assert sorted(x["dose"] for x in rows) == [1, 2]
    for x in rows:
        assert call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": x["instruction_id"], "date": today(), "dose": x["dose"], "status": "given"}).status_code == 200
    items = [i for x in accounts()[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"] for i in x["items"]]
    assert len(items) == 2 and all(i["amount"] is None for i in items)


# ---------------------------------------------------------------- Going Racing / Transport / HRI
def test_going_racing_transport_hri():
    decl = list(DB.hri_declarations.find({"date": today(), "racecourse": "Leopardstown", "fixture": "audit"}, {"_id": 0}))
    staff = call("demo_trainer", "GET", "/api/portal/staff").json()[:2]
    undeclared = horse("D", 4)
    bad = structured("demo_racing", "going_racing", [{"horse_id": undeclared["id"], "race_date": today(), "racecourse": "Leopardstown"}], channel="Racing")
    assert bad.status_code == 422  # only HRI-declared horses can be sent racing
    r = structured("demo_racing", "going_racing", [{"horse_id": x["horse_id"], "race_date": today(), "racecourse": "Leopardstown", "staff_ids": [s["user_id"] for s in staff]} for x in decl], channel="Racing")
    assert r.status_code == 200, r.text
    trip = [t for t in call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()["trips"] if t["racecourse"] == "Leopardstown"][0]
    hri = {h["id"]: h["hri"] for h in trip["horses"]}
    assert {v["ran"] for v in hri.values()} == {True, False}  # fixture: one 2nd, one non-runner
    assert not [t for t in accounts()[0]["racing_transport"]["trips"] if t["racecourse"] == "Leopardstown"]  # nothing until the driver records who went (other tests' courses aside)
    for x in decl:
        assert call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Leopardstown", "kind": "horse", "id": x["horse_id"], "went": True}).status_code == 200
    call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Leopardstown", "kind": "horse", "id": decl[0]["horse_id"], "weight_kg": 512})
    if staff:
        call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Leopardstown", "kind": "staff", "id": staff[0]["user_id"], "went": True})
    assert not [t for t in accounts()[0]["racing_transport"]["trips"] if t["racecourse"] == "Leopardstown"]  # ticked but not yet confirmed complete
    lt = next(x for x in call("audit_driver", "GET", f"/api/portal/transport?date={today()}").json()["trips"] if x["id"] == f"{today()}|Leopardstown")
    for kind, rows in (("horse", lt["horses"]), ("staff", lt["staff"])):  # the driver marks anyone not ticked as not travelled
        for r in rows:
            if r.get("went") is None:
                assert call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Leopardstown", "trip_id": lt["id"], "kind": kind, "id": r["id"], "went": False}).status_code == 200
    assert call("audit_driver", "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": f"{today()}|Leopardstown", "action": "complete"}).status_code == 200
    t = next(t for t in accounts()[0]["racing_transport"]["trips"] if t["racecourse"] == "Leopardstown")
    assert t["racecourse"] == "Leopardstown" and t["km_return"] == 386.2 and t["driver"] and t["amount"] is None  # fixture distance was entered as 120 miles: shown as 193.1 km each way
    w = [x for x in call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()["cards"]["weights"] if x.get("racing") and x["horse"]["id"] == decl[0]["horse_id"]]
    assert w and w[0]["racecourse"] == "Leopardstown"


def test_free_text_message_not_read_without_ai():
    r = call("demo_staff_a", "POST", f"/api/channels/{cid()}/messages", json={"text": "AUDIT farrier fixed a shoe", "client_id": f"AUDIT_{uuid.uuid4()}"})
    assert r.status_code == 200
    job = DB.processing_jobs.find_one({"message_id": r.json()["id"]})
    assert job and job["status"] == "queued"  # stored and queued for the AI reader; no worker runs in the audit environment
