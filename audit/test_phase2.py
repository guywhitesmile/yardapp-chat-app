"""Phase 2 (2026-12-21): single Accounts system, racing-trip rules, separate lorries, ownership allocation, medication
permissions and the reconciliation engine. Runs only against the isolated fictional audit database (audit_env.py test)."""
import uuid

from test_journeys import DB, D, accounts, call, cid, horse, structured, today

ADMIN = "demo_admin_demo"


def declare(h, course, day=None):
    day = day or today()
    DB.hri_declarations.update_one({"key": f"{day}|{course}|{h['name'].casefold()}"}, {"$set": {"date": day, "racecourse": course, "race": "1", "off_time": "1:00PM",
                                    "race_name": "Fictional Race", "horse_name": h["name"], "horse_id": h["id"], "active": True, "fixture": "audit"}}, upsert=True)


def trip(course, journey=1):
    ts = call("audit_driver", "GET", f"/api/portal/transport?date={today()}").json()["trips"]
    return next((t for t in ts if t["racecourse"] == course and t["journey"] == journey), None)


def tick(t, kind, id_, **b):
    return call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": t["racecourse"], "trip_id": t["id"], "kind": kind, "id": id_, **b})


# ---- the legacy Accounts system is gone
def test_legacy_billing_routes_and_generation_are_gone():
    for p in ("/api/accounts/candidates", "/api/accounts/daily?date=" + today(), "/api/invoices", "/api/yardman/status", "/api/accounts/rules"):
        assert call(ADMIN, "GET", p).status_code == 404, p
    before = DB.charge_candidates.count_documents({})
    h = horse("D", 1)
    assert structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": today(), "last_date": D(1)}]).status_code == 200
    assert structured("demo_trainer", "clipping", [{"horse_id": h["id"], "values": {"status": "Clipped", "clip": "Full", "date": today()}}]).status_code == 200
    assert DB.charge_candidates.count_documents({}) == before  # nothing writes legacy billing rows any more


# ---- racing and transport
def test_staff_only_confirmations_never_reach_accounts():
    h = horse("D", 2)
    declare(h, "Kilbeggan")
    staff = call("demo_trainer", "GET", "/api/portal/staff").json()[:1]
    structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": "Kilbeggan", "staff_ids": [s["user_id"] for s in staff]}], channel="Racing")
    t = trip("Kilbeggan")
    assert tick(t, "staff", staff[0]["user_id"], went=True).status_code == 200
    assert not [x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == "Kilbeggan"]  # staff alone: no trip
    assert "staff_only" not in accounts()[0]["racing_transport"]
    assert tick(t, "horse", h["id"], went=True).status_code == 200
    assert call("audit_driver", "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": t["id"], "action": "complete"}).status_code == 200
    rows = [x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == "Kilbeggan"]
    assert len(rows) == 1 and staff[0]["name"] in rows[0]["staff"] and rows[0]["amount"] is None and rows[0]["chargeability"] == "rule_to_agree"


def test_all_horses_withdrawn_before_departure_means_no_trip():
    h = horse("D", 3)
    declare(h, "Bellewstown")
    r = structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": "Bellewstown"}], channel="Racing")
    assert trip("Bellewstown")
    call("demo_racing", "POST", f"/api/messages/{r.json()['id']}/delete", json={"scope": "everyone"})
    assert trip("Bellewstown") is None and not [x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == "Bellewstown"]


def test_travelled_but_did_not_run_keeps_travel_history():
    h = horse("D", 4)
    declare(h, "Laytown")
    structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": "Laytown"}], channel="Racing")
    tick(trip("Laytown"), "horse", h["id"], went=True)
    DB.hri_results.insert_one({"key": f"{today()}|Laytown|{h['name'].casefold()}", "date": today(), "racecourse": "Laytown", "horse_name": h["name"], "non_runner": True})
    DB.hri_result_meetings.update_one({"date": today(), "racecourse": "Laytown"}, {"$set": {"complete": True}}, upsert=True)
    assert call("audit_driver", "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": trip("Laytown")["id"], "action": "complete"}).status_code == 200
    row = next(x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == "Laytown")
    assert [x["name"] for x in row["horses"]] == [h["name"]]  # genuine travel stays even though the horse did not run


def test_two_separate_lorries_to_one_racecourse():
    a, b = horse("D", 5), horse("D", 6)
    for x in (a, b):
        declare(x, "Listowel")
    structured("demo_racing", "going_racing", [{"horse_id": a["id"], "race_date": today(), "racecourse": "Listowel"},
                                               {"horse_id": b["id"], "race_date": today(), "racecourse": "Listowel"}], channel="Racing")
    assert len(trip("Listowel")["horses"]) == 2  # routine: one lorry, no extra input
    mv = call("audit_driver", "POST", "/api/portal/transport/journey", json={"date": today(), "racecourse": "Listowel", "horse_id": b["id"], "journey": 2})
    assert mv.status_code == 410, mv.text  # lorry numbers retired: nobody can move a horse between journeys this way any more
    DB.transport_journeys.insert_one({"date": today(), "racecourse": "Listowel", "horse_id": b["id"], "journey": 2, "by": "historical lorry 2"})  # a lorry-2 placement made before the change
    t1, t2 = trip("Listowel"), trip("Listowel", 2)
    assert [x["id"] for x in t1["horses"]] == [a["id"]] and [x["id"] for x in t2["horses"]] == [b["id"]] and t1["id"] != t2["id"]  # historical journeys kept
    tick(t1, "horse", a["id"], went=True)
    tick(t2, "horse", b["id"], went=True)
    again = call("audit_driver", "POST", "/api/portal/transport/journey", json={"date": today(), "racecourse": "Listowel", "horse_id": b["id"], "journey": 1})
    assert again.status_code == 410  # a confirmed horse is never moved between journeys
    for x in (t1, t2):
        assert call("audit_driver", "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": x["id"], "action": "complete"}).status_code == 200
    rows = [x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == "Listowel"]
    assert sorted(x["journey"] for x in rows) == [1, 2] and len({x["id"] for x in rows}) == 2


# ---- medication pricing and permissions
def test_peptizole_is_priced_on_confirmed_tubes_only_and_portal_roles_cannot_confirm():
    h = horse("D", 7)
    structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": D(-1), "last_date": D(1)}])
    row = next(r for s in call("demo_trainer", "GET", f"/api/meds/day?date={today()}").json()["sections"] for r in s["rows"] if r["horse"]["id"] == h["id"])
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": row["instruction_id"], "date": today(), "status": "given", "tubes": 2}
    assert call("audit_farrier", "POST", "/api/meds/confirm", json=body).status_code == 403
    assert call("audit_driver", "POST", "/api/meds/confirm", json=body).status_code == 403
    assert call("demo_staff_a", "POST", "/api/meds/confirm", json=body).status_code == 200
    it = next(x for hh in accounts()[0]["treatments"]["horses"] if hh["horse"]["id"] == h["id"] for x in hh["items"])
    assert it["qty"] == 2 and it["amount"] == 36.0


# ---- ownership on the activity date
def test_ownership_allocation_uses_the_activity_date_and_names_gaps():
    import ownership
    assert ownership.allocation([])["status"] == "unresolved"
    assert ownership.allocation([{"share": "0.5", "yardman_ref": "Y1"}, {"share": "0.25", "yardman_ref": "Y2"}])["reason"].startswith("Ownership shares add up to 75")
    assert ownership.allocation([{"share": "0.5", "yardman_ref": "Y1"}, {"share": "0.5", "yardman_ref": None}])["status"] == "complete"  # 2026-12-24: no Yardman mapping required
    assert ownership.allocation([{"share": "0.5", "yardman_ref": "Y1"}, {"share": "0.5", "yardman_ref": "Y2"}])["status"] == "complete"
    h = horse("D", 8)
    DB.accounts.insert_many([{"id": "AUDIT_acc_old", "name": "Old Owner (fictional)", "external_ref": "YM-OLD"}, {"id": "AUDIT_acc_new", "name": "New Owner (fictional)", "external_ref": "YM-NEW"}])
    DB.horse_owners.delete_many({"horse_id": h["id"]})
    DB.horse_owners.insert_many([{"id": "AUDIT_o1", "horse_id": h["id"], "account_id": "AUDIT_acc_old", "share": "1", "from": "2020-01-01", "to": D(-1)},
                                 {"id": "AUDIT_o2", "horse_id": h["id"], "account_id": "AUDIT_acc_new", "share": "1", "from": today(), "to": None}])
    structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": D(-1), "last_date": D(1)}])
    for day in (D(-1), today()):
        row = next(r for s in call("demo_trainer", "GET", f"/api/meds/day?date={day}").json()["sections"] for r in s["rows"] if r["horse"]["id"] == h["id"])
        call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": row["instruction_id"], "date": day, "status": "given", "tubes": 1})
    y = next(x for x in accounts(D(-1))[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"])
    t = next(x for x in accounts()[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"])
    assert [o["name"] for o in y["owners"]] == ["Old Owner (fictional)"] and [o["name"] for o in t["owners"]] == ["New Owner (fictional)"]
    assert t["allocation"]["status"] == "complete"


# ---- the reconciliation engine
def _native(text, channel="Work", user="demo_staff_a"):
    r = call(user, "POST", f"/api/channels/{cid(channel)}/messages", json={"text": text, "client_id": f"AUDIT_{uuid.uuid4()}"})
    assert r.status_code == 200, r.text
    m = r.json()
    return m["id"]


def _counts():
    return {c: DB[c].count_documents({}) for c in ("structured_entries", "administrations", "farrier_jobs", "clipping_jobs", "vet_jobs", "transport_trips",
                                                    "treatment_instructions", "operations", "charge_candidates")}


def test_reconciliation_is_off_by_default_and_only_suggests():
    assert call(ADMIN, "POST", "/api/admin/intelligence/run").json()["status"] == "disabled"
    assert call(ADMIN, "GET", "/api/admin/intelligence").json()["settings"]["enabled"] is False
    assert call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": True, "provider": "none"}).status_code == 422
    clipped, farrier, amb = horse("C", 13), horse("C", 14), horse("C", 15)
    structured("demo_trainer", "clipping", [{"horse_id": clipped["id"], "values": {"status": "Clipped", "clip": "Full", "date": today()}}])
    m1 = _native(f"{clipped['name']} was clipped this morning")
    m2 = _native(f"Farrier put a front shoe back on {farrier['name']}")
    m3 = _native("The grey needs her feet done")
    conf = _native(f"{farrier['name']} slipped near the wash box", channel="Knockeen Accidents", user="demo_trainer")
    smid = DB.structured_entries.find_one({"horse_id": clipped["id"], "type": "clipping"})["message_id"]
    sims = [(m1, [{"category": "clipping", "horse_id": clipped["id"], "horse_mention": clipped["name"], "subject": "full clip", "activity": "Clipped", "status": "completed", "dates": {"actual": today()}}]),
            (m2, [{"category": "farrier", "horse_id": farrier["id"], "horse_mention": farrier["name"], "subject": "front shoe", "activity": "Front shoe replaced", "status": "reported", "dates": {"actual": today()}}]),
            (m3, [{"category": "farrier", "horse_id": None, "horse_mention": "the grey", "subject": "trim", "activity": "Feet need doing", "status": "reported", "dates": {}}]),
            (conf, [{"category": "other", "horse_id": farrier["id"], "horse_mention": farrier["name"], "subject": "slip", "activity": "MUST NEVER APPEAR", "status": "reported", "dates": {}}]),
            (smid, [{"category": "clipping", "horse_id": clipped["id"], "horse_mention": clipped["name"], "subject": "clip", "activity": "structured, must be ignored", "status": "completed", "dates": {}}])]
    for mid, f in sims:
        DB.intelligence_simulated.update_one({"message_id": mid}, {"$set": {"findings": f}}, upsert=True)
    before = _counts()
    assert call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": True, "provider": "simulated", "settle_minutes": 0, "lookback_hours": 2,
                                                                 "daily_cap_usd": 5, "monthly_cap_usd": 20}).status_code == 200
    run = call(ADMIN, "POST", "/api/admin/intelligence/run").json()
    assert run["status"] == "done" and run["already_recorded"] >= 1 and run["kept"] >= 2, run
    sug = call("demo_trainer", "GET", "/api/intelligence/suggestions").json()
    mine = {s["summary"]: s for s in sug if set(s["message_ids"]) & {m1, m2, m3, conf, smid}}
    assert set(mine) == {"Front shoe replaced", "Feet need doing"}  # already recorded, confidential and structured are dropped
    assert mine["Feet need doing"]["horse_status"] == "unresolved" and mine["Front shoe replaced"]["horse_id"] == farrier["id"]
    assert _counts() == before  # no operational or financial record was created
    DB.intelligence_state.delete_one({"_id": "checkpoint"})  # replaying the same window must not duplicate
    again = call(ADMIN, "POST", "/api/admin/intelligence/run").json()
    assert again["kept"] == 0 and again["consolidated"] >= 2, again
    assert call("demo_staff_a", "GET", "/api/intelligence/suggestions").status_code == 403
    fp = mine["Front shoe replaced"]["fp"]
    assert call("demo_trainer", "POST", f"/api/intelligence/suggestions/{fp}/review", json={"action": "not_material"}).status_code == 422  # a reason is required
    assert call("demo_trainer", "POST", f"/api/intelligence/suggestions/{fp}/review", json={"action": "not_material", "note": "AUDIT already known"}).status_code == 200
    call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "none"})


def test_ask_answers_racing_accounts_and_uncaptured_without_ai():
    for q, want in (("Which horses went racing today?", "Listowel"), ("What were the racing weights today?", "Listowel"),
                    ("Is there significant information in today's conversations that has not been captured?", "Reported in conversation")):
        a = call("demo_trainer", "POST", "/api/ask", json={"question": q}).json()
        assert any(want in ln for ln in a["lines"]), (q, a["lines"])
    acc = call("demo_trainer", "POST", "/api/ask", json={"question": "What are today's charges?"}).json()
    assert any("agreed charges" in ln for ln in acc["lines"])
    f = call("audit_farrier", "POST", "/api/ask", json={"question": "What are today's charges?"})
    assert f.status_code == 403 or f.json().get("refused")
