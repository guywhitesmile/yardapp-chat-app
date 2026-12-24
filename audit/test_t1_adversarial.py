"""T1 (testing agent) adversarial checks against the audit server (:8030, fictional yardapp_audit DB, X-Audit-User auth).
Run: cd /app/audit && MONGO_URL=... DB_NAME=yardapp_audit python -m pytest -p no:xdist -p no:cacheprovider -c pytest.ini -q test_t1_adversarial.py"""
import uuid

from test_journeys import DB, D, accounts, call, cid, horse, meds_rows, structured, today


def _portal_rows(user, kind, h):
    return [r for r in call(user, "GET", f"/api/portal/{kind}?date={today()}").json()["rows"] if h["name"] in r["horses"]]


# Accounts: farrier tick never changes owner charges / totals
def test_farrier_tick_leaves_accounts_total_unchanged():
    before_secs, before = accounts()
    h = horse("B", 12)
    structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Remove shoes", "status": "Requested", "date": today()}}])
    row = _portal_rows("audit_farrier", "farrier", h)[0]
    t = call("audit_farrier", "POST", "/api/portal/farrier/done", json={"date": today(), "row_id": row["row_id"]})
    assert t.status_code == 200, t.text
    after_secs, after = accounts()
    assert "farrier" not in after_secs and [s["key"] for s in after["sections"]] == ["treatments", "veterinary", "clipping", "chiropractor", "physio", "racing_transport"]
    assert after["total"] == before["total"]
    assert not any(h["name"] in str(s) for s in after["sections"])  # the farrier horse appears in no Accounts section
    assert "farrier" not in after.get("prices", {}) or after["prices"].get("farrier") in (None, 0)


# Accounts: agreed prices (Peptizole 18/tube, 2 tubes -> 36) vs antibiotics (null)
def test_peptizole_priced_per_tube_and_antibiotics_unpriced():
    hp, ha = horse("A", 12), horse("A", 13)
    assert structured("demo_trainer", "peptizole", [{"horse_id": hp["id"], "start_date": today(), "last_date": D(1)}]).status_code == 200
    assert structured("demo_trainer", "antibiotics", [{"horse_id": ha["id"], "product": "Doxivet", "start_date": today(), "last_date": D(1)}]).status_code == 200
    ip = [x for x in meds_rows(today()) if x["horse"]["id"] == hp["id"]][0]["instruction_id"]
    ia = [x for x in meds_rows(today()) if x["horse"]["id"] == ha["id"]][0]["instruction_id"]
    assert call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ip, "date": today(), "tubes": 2}).status_code == 200
    assert call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ia, "date": today(), "tubes": 2}).status_code == 200
    tr = {x["horse"]["id"]: x["items"] for x in accounts()[0]["treatments"]["horses"]}
    p = tr[hp["id"]][0]
    a = tr[ha["id"]][0]
    assert p["unit_price"] == 18 and p["qty"] == 2 and p["amount"] == 36 and p["chargeability"] == "established"
    assert a["amount"] is None and a["unit_price"] is None and a["chargeability"] == "rule_to_agree" and a["qty"] is None


# Validation: tubes outside 1..2 refused (no negative / zero charge)
def test_invalid_tubes_rejected():
    h = horse("A", 14)
    structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": today(), "last_date": D(1)}])
    ins = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]][0]["instruction_id"]
    for bad in (0, -3, 50):
        r = call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "tubes": bad})
        assert r.status_code == 422, (bad, r.status_code)
    assert not DB.administrations.find_one({"instruction_id": ins})


# Recovery: a deleted structured message is not recreated by the reliability check
def test_deleted_structured_message_not_recreated_by_reliability_check():
    h = horse("B", 13)
    r = structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "X-ray", "status": "Requested", "date": today()}}])
    mid = r.json()["id"]
    assert _portal_rows("audit_visiting_vet", "vet", h)
    assert call("demo_trainer", "POST", f"/api/messages/{mid}/delete", json={"scope": "everyone"}).status_code == 200
    assert not _portal_rows("audit_visiting_vet", "vet", h)
    live_before = DB.plans.count_documents({"source.message_id": mid, "status": {"$nin": ["cancelled", "withdrawn"]}, "withdrawn": {"$ne": True}})
    chk = call("demo_admin_demo", "POST", "/api/admin/reliability/check")
    assert chk.status_code == 200, chk.text
    chk2 = call("demo_admin_demo", "POST", "/api/admin/reliability/check")
    assert chk2.status_code == 200
    assert not _portal_rows("audit_visiting_vet", "vet", h)  # the vet job does not come back
    assert DB.plans.count_documents({"source.message_id": mid, "status": {"$nin": ["cancelled", "withdrawn"]}, "withdrawn": {"$ne": True}}) == live_before
    assert DB.messages.find_one({"id": mid})["deleted"] is True


# Reliability check is admin only
def test_reliability_check_admin_only():
    assert call("demo_staff_a", "POST", "/api/admin/reliability/check").status_code == 403
    assert call("audit_farrier", "POST", "/api/admin/reliability/check").status_code == 403


# Idempotency: same client_id twice -> one message (plain text and structured)
def test_double_post_same_client_id_creates_one_message():
    c = f"AUDIT_{uuid.uuid4()}"
    a = call("demo_trainer", "POST", f"/api/channels/{cid()}/messages", json={"text": "TEST_dup", "client_id": c, "analyse": False})
    b = call("demo_trainer", "POST", f"/api/channels/{cid()}/messages", json={"text": "TEST_dup", "client_id": c, "analyse": False})
    assert a.status_code == 200 and b.status_code == 200 and a.json()["id"] == b.json()["id"] and b.json().get("duplicate") is True
    assert DB.messages.count_documents({"client_id": c}) == 1
    h = horse("B", 14)
    c2 = f"AUDIT_{uuid.uuid4()}"
    e = [{"horse_id": h["id"], "values": {"activity": "Trim", "status": "Requested", "date": today()}}]
    s1, s2 = structured("demo_trainer", "farrier", e, client_id=c2), structured("demo_trainer", "farrier", e, client_id=c2)
    assert s1.json()["id"] == s2.json()["id"]
    assert DB.messages.count_documents({"client_id": c2}) == 1 and len(_portal_rows("audit_farrier", "farrier", h)) == 1


# Withdrawn course via cancel endpoint -> stale tick 409
def test_cancelled_course_stale_tick_409():
    h = horse("A", 15)
    structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": today(), "last_date": D(2)}])
    ins = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]][0]["instruction_id"]
    assert call("demo_trainer", "POST", f"/api/meds/courses/{ins}/cancel", json={"reason": "TEST"}).status_code == 200
    t = call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today()})
    assert t.status_code == 409 and not DB.administrations.find_one({"instruction_id": ins})


# Roles: portal users and staff cannot read Accounts by day
def test_portal_users_cannot_read_accounts():
    for u in ("audit_farrier", "audit_driver", "audit_clipper", "audit_visiting_vet", "demo_staff_a"):
        assert call(u, "GET", "/api/accounts/day").status_code == 403, u


# Transport: racing weight alone never creates a trip charge line
def test_weight_only_no_trip_in_accounts():
    h = horse("C", 12)  # a horse no other test sends racing, declared at a course no other test uses (Tramore is also used by test_phase3)
    DB.hri_declarations.insert_one({"key": f"{today()}|Ballinrobe|{h['name'].casefold()}", "date": today(), "racecourse": "Ballinrobe", "race": "1", "off_time": "1:00PM",
                                    "race_name": "Fictional Race", "horse_name": h["name"], "horse_id": h["id"], "active": True, "fixture": "audit"})
    decl = {"horse_id": h["id"], "horse_name": h["name"]}
    structured("demo_racing", "going_racing", [{"horse_id": decl["horse_id"], "race_date": today(), "racecourse": "Ballinrobe"}], channel="Racing")
    w = call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Ballinrobe", "kind": "horse", "id": decl["horse_id"], "weight_kg": 480})
    assert w.status_code == 200, w.text
    trips = [t for t in accounts()[0]["racing_transport"]["trips"] if t["racecourse"] == "Ballinrobe"]
    assert not trips  # a weight alone is not travel
