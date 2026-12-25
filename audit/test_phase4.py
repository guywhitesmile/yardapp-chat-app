"""Phase 4 (2026-12-22): vet results and results pending, the visiting vet's read-only treatments, farrier / clipping notes,
Chiropractor and Physio portals with last-seen dates, historical visit import, driver custom trips and driver mileage, intelligence
for the new activity types and edited older messages. Isolated fictional audit database only (python audit/audit_env.py test)."""
import threading
import uuid

from test_journeys import DB, D, call, cid, horse, meds_rows, structured, today
from test_phase3 import ADMIN, OLD, _events, _native, _on, _sim, _sugs
from test_t60_two_drivers import settle

VET, CHIRO, PHYSIO, DRIVER = "audit_visiting_vet", "audit_chiropractor", "audit_physio", "audit_driver"


def _row(kind, user, h, title=None):
    rows = [r for r in call(user, "GET", f"/api/portal/{kind}?date={today()}").json()["rows"] if h["name"] in r["horses"] and (not title or title in r["title"])]
    assert rows, f"{h['name']} not in the {kind} portal"
    return rows[-1]


def _done(kind, user, r, **kw):
    return call(user, "POST", f"/api/portal/{kind}/done", json={"date": today(), "row_id": r["row_id"], **kw})


def _daily(r):
    d = call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()
    return next(x for g in d["groups"].values() for x in g if x["row_id"] == r["row_id"])


def _acct(key):
    return next(s for s in call("demo_trainer", "GET", f"/api/accounts/day?date={today()}").json()["sections"] if s["key"] == key)


def test_vet_result_required_pending_then_result_flows_everywhere_once():
    h = horse("D", 30 + 1)
    assert structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "note": "AUDIT fasted from 6am", "values": {"procedure": "Bloods", "status": "Requested", "date": today()}}]).status_code == 200
    r = _row("vet", VET, h, "Bloods")
    assert r["result_required"] and r["instructions"] == "AUDIT fasted from 6am" and r["requested_date"] == today() and r["procedure"] == "Bloods"
    assert _done("vet", VET, r).status_code == 422  # the backend refuses completion without a result
    assert _done("vet", VET, r, result="Result pending").status_code == 422  # "pending" is not a result
    assert _done("vet", VET, r, stage="pending", notes="sample taken").status_code == 200
    assert _daily(r)["portal_pending"]["notes"] == "sample taken" and not _daily(r).get("portal_done")
    assert _events(r["row_id"], "vet.results_pending") == 1
    assert _done("vet", VET, r, result="AUDIT CK normal, WBC normal").status_code == 200
    again = _done("vet", VET, r, result="AUDIT CK normal, WBC normal")
    assert again.json().get("repeat")
    dl = _daily(r)
    assert dl["portal_done"]["result"] == "AUDIT CK normal, WBC normal" and dl["portal_done"]["notes"] == "sample taken"
    assert _events(r["row_id"], "vet.done") == 1
    ev = DB.events.find_one({"ref.id": r["row_id"], "type": "vet.done"})
    assert "AUDIT CK normal" in ev["summary"] and h["id"] in ev["horse_ids"]
    plan = DB.plans.find_one({"horse_id": h["id"], "category": "vet", "form": "vet_board"})
    assert plan["status"] == "reported_completed" and plan["result"] == "AUDIT CK normal, WBC normal"
    rows = [j for j in _acct("veterinary")["jobs"] if j["source"]["row_id"] == r["row_id"]]
    assert len(rows) == 1 and rows[0]["result"] == "AUDIT CK normal, WBC normal" and rows[0]["amount"] is None
    assert DB.plans.count_documents({"horse_id": h["id"], "category": "vet"}) == 1  # one activity, never a copy


def test_vet_tick_only_procedure_keeps_the_simple_tick_and_notes():
    h = horse("D", 30 + 2)
    structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "Vaccination", "status": "Requested", "date": today()}}])
    r = _row("vet", VET, h, "Vaccination")
    assert not r["result_required"]
    assert _done("vet", VET, r, notes="AUDIT left neck").status_code == 200
    assert _daily(r)["portal_done"]["notes"] == "AUDIT left neck"


def test_stomach_scope_result_in_chats_and_portal_never_duplicate():
    h = horse("D", 30 + 3)
    structured("demo_trainer", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Request scope", "date": today()}}])
    r = _row("vet", VET, h)
    assert r["result_required"]
    assert _done("vet", VET, r, stage="pending").status_code == 200
    s = structured("demo_trainer", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Record result", "result": "Clear", "date": today()}}])
    assert s.status_code == 200, s.text
    r2 = _row("vet", VET, h)
    assert r2["done"] and r2["done"]["via"] == "chats"
    assert _done("vet", VET, r2, result="Clear").status_code == 409  # already completed through the other legitimate route
    assert DB.plans.count_documents({"horse_id": h["id"], "form": "stomach_scope"}) == 1


def test_visiting_vet_sees_treatments_read_only():
    h = horse("D", 30 + 4)
    assert structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": today(), "last_date": D(2)}]).status_code == 200
    n_courses = DB.treatment_instructions.count_documents({"horse_id": h["id"]})
    t = call(VET, "GET", f"/api/portal/vet/treatments?date={today()}")
    assert t.status_code == 200 and t.json()["read_only"]
    rows = [x for s in t.json()["meds"]["sections"] for x in s["rows"] if x["horse"]["id"] == h["id"]]
    assert rows and rows[0]["phase"] == "starters" and not any(x["can_confirm"] or x["can_correct"] for x in rows)
    ins = rows[0]["instruction_id"]
    assert call(VET, "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "status": "given"}).status_code == 403
    assert call(VET, "POST", f"/api/meds/courses/{ins}/cancel", json={"reason": "x"}).status_code == 403
    assert call(VET, "GET", f"/api/meds/day?date={today()}").status_code == 403  # only through its own portal, never the yard API
    assert DB.treatment_instructions.count_documents({"horse_id": h["id"]}) == n_courses  # no separate vet copy


def test_farrier_and_clipping_notes_and_instructions():
    h, k = horse("D", 30 + 5), horse("D", 30 + 6)
    structured("demo_barn_c", "farrier", [{"horse_id": h["id"], "note": "AUDIT bring pads", "values": {"activity": "Front shoes", "status": "Requested", "date": today()}}])
    structured("demo_barn_c", "clipping", [{"horse_id": k["id"], "note": "AUDIT leave legs", "values": {"status": "Needs clipping", "clip": "Hunter", "date": today()}}])
    f, c = _row("farrier", "audit_farrier", h), _row("clipping", "audit_clipper", k)
    assert f["instructions"] == "AUDIT bring pads" and c["instructions"] == "AUDIT leave legs" and not f["result_required"]
    assert _done("farrier", "audit_farrier", f).status_code == 200  # a plain tick still works
    assert _done("clipping", "audit_clipper", c, notes="AUDIT quiet").status_code == 200
    assert _daily(c)["portal_done"]["notes"] == "AUDIT quiet" and "Hunter" in c["title"]
    assert not [s for s in call("demo_trainer", "GET", f"/api/accounts/day?date={today()}").json()["sections"] if s["key"] in ("farrier", "farriery")]
    assert [j for j in _acct("clipping")["jobs"] if j["source"]["row_id"] == c["row_id"]]


def test_chiropractor_journey_last_seen_and_access():
    h, k = horse("D", 30 + 7), horse("D", 30 + 8)
    seen0 = call("demo_trainer", "GET", "/api/visits/last-seen?profession=chiropractor").json()
    assert h["id"] not in seen0
    r = structured("demo_trainer", "chiropractor", [{"horse_id": x["id"], "note": "AUDIT check back", "values": {"status": "Requested", "date": today()}} for x in (h, k)])
    assert r.status_code == 200, r.text
    assert h["id"] not in call("demo_trainer", "GET", "/api/visits/last-seen?profession=chiropractor").json()  # a booking is not a visit
    rh = _row("chiropractor", CHIRO, h)
    assert rh["last_seen"][h["id"]] is None and rh["instructions"] == "AUDIT check back" and not rh["result_required"]
    assert _done("chiropractor", CHIRO, rh, result="AUDIT pelvis adjusted").status_code == 200
    assert _done("chiropractor", CHIRO, rh, result="AUDIT pelvis adjusted").json().get("repeat")
    assert call("demo_trainer", "GET", "/api/visits/last-seen?profession=chiropractor").json()[h["id"]]["date"] == today()
    assert k["id"] not in call("demo_trainer", "GET", "/api/visits/last-seen?profession=chiropractor").json()  # each horse completed on its own
    assert h["id"] not in call("demo_trainer", "GET", "/api/visits/last-seen?profession=physio").json()  # histories stay distinct
    dl = _daily(rh)
    assert dl["portal_done"]["result"] == "AUDIT pelvis adjusted" and dl["category"] == "chiropractor"
    assert _events(rh["row_id"], "chiropractor.done") == 1
    assert [j for j in _acct("chiropractor")["jobs"] if j["source"]["row_id"] == rh["row_id"]][0]["chargeability"] == "rule_to_agree"
    for path in ("/api/channels", f"/api/accounts/day?date={today()}", f"/api/portal/physio?date={today()}", f"/api/portal/vet?date={today()}", f"/api/dailies2?date={today()}"):
        assert call(CHIRO, "GET", path).status_code == 403, path


def test_physio_configurable_results_requirement():
    h = horse("D", 30 + 9)
    structured("demo_trainer", "physio", [{"horse_id": h["id"], "values": {"status": "Requested", "date": today()}}])
    try:
        assert call(ADMIN, "PUT", "/api/admin/portal-results", json={"physio": True}).status_code == 200
        r = _row("physio", PHYSIO, h)
        assert r["result_required"] and _done("physio", PHYSIO, r).status_code == 422
        assert _done("physio", PHYSIO, r, result="AUDIT laser to hamstring").status_code == 200
    finally:
        call(ADMIN, "PUT", "/api/admin/portal-results", json={"physio": False})
    assert call(PHYSIO, "GET", f"/api/portal/chiropractor?date={today()}").status_code == 403


def test_historical_visit_import_is_idempotent_and_creates_no_activity():
    h, amb = horse("D", 30 + 10), horse("D", 30 + 11)
    twin = {"id": f"AUDIT_twin_{uuid.uuid4().hex[:6]}", "name": amb["name"], "status": "departed", "created_at": OLD}
    DB.horses.insert_one(twin)
    csv = f"Horse,Visit date,Findings,Physio\n{h['name']},03/11/2026,AUDIT stiff left,Jane\n{amb['name']},2026-10-01,AUDIT ok,Jane\nNo Such Horse,2026-10-02,x,Jane\n{h['name']},bad-date,x,Jane\n"
    p = call(ADMIN, "POST", "/api/imports/visits/preview", files={"file": ("history.csv", csv.encode(), "text/csv")})
    assert p.status_code == 200, p.text
    bid = p.json()["id"]
    body = {"mapping": {"horse": "Horse", "date": "Visit date", "findings": "Findings", "professional": "Physio"}, "profession": "physio"}
    m = call(ADMIN, "POST", f"/api/imports/visits/{bid}/match", json=body).json()
    st = {r["row"]: r["status"] for r in m["rows"]}
    assert st == {2: "ok", 3: "ambiguous", 4: "unmatched", 5: "invalid_date"}
    before = {c: DB[c].count_documents({}) for c in ("plans", "physio_jobs", "operations")}
    c1 = call(ADMIN, "POST", f"/api/imports/visits/{bid}/commit", json={**body, "confirmations": {"3": amb["id"]}}).json()
    assert c1["created"] == 2 and len(c1["skipped"]) == 2
    c2 = call(ADMIN, "POST", f"/api/imports/visits/{bid}/commit", json={**body, "confirmations": {"3": amb["id"]}}).json()
    assert c2["created"] == 0 and c2["duplicates"] == 2  # repeated import changes nothing
    v = DB.professional_history.find_one({"horse_id": h["id"], "profession": "physio"})
    assert v["date"] == "2026-11-03" and v["provenance"]["file"] == "history.csv" and v["provenance"]["row"] == 2
    assert call("demo_trainer", "GET", "/api/visits/last-seen?profession=physio").json()[h["id"]] == {"date": "2026-11-03", "source": "imported"}
    assert h["id"] not in call("demo_trainer", "GET", "/api/visits/last-seen?profession=chiropractor").json()
    assert DB.events.count_documents({"type": "physio.historical", "horse_ids": h["id"]}) == 1
    assert {c: DB[c].count_documents({}) for c in before} == before  # no appointment, portal row or activity
    assert call("demo_staff_a", "POST", "/api/imports/visits/preview", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")}).status_code == 403
    DB.horses.delete_one({"id": twin["id"]})


def _trips():
    return call(DRIVER, "GET", f"/api/portal/transport?date={today()}").json()["trips"]


def test_driver_custom_trip_journey():
    h, k = horse("D", 30 + 12), horse("D", 30 + 13)
    staff = call(DRIVER, "GET", "/api/portal/staff").json()
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": today(), "destination": "Fethard Veterinary Hospital", "horse_ids": [h["id"], k["id"]],
            "staff_ids": [staff[0]["user_id"]], "notes": "AUDIT for scan", "total_km": 64}
    assert call(DRIVER, "POST", "/api/portal/transport/custom", json=body).status_code == 200
    assert call(DRIVER, "POST", "/api/portal/transport/custom", json=body).status_code == 200  # resent: the same trip
    mine = [t for t in _trips() if t.get("kind") == "custom" and t.get("destination") == "Fethard Veterinary Hospital" and {x["id"] for x in t["horses"]} == {h["id"], k["id"]}]
    assert len(mine) == 1 and mine[0]["driver_km"]["value"] == 64
    t = mine[0]
    tick = lambda kind, i, **kw: call(DRIVER, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": t["racecourse"], "trip_id": t["id"], "kind": kind, "id": i, **kw})
    assert tick("staff", staff[0]["user_id"], went=True).status_code == 200 and tick("horse", k["id"], weight_kg=480).status_code == 200
    act = lambda a: call(DRIVER, "POST", "/api/portal/transport/custom/action", json={"date": today(), "trip_id": t["id"], "action": a})
    assert act("complete").status_code == 409  # staff and a weight are not horse travel
    assert not [x for x in _acct("racing_transport")["trips"] if x["id"] == f"trip:{t['id']}"]
    assert tick("horse", h["id"], went=True).status_code == 200
    assert not [x for x in _acct("racing_transport")["trips"] if x["id"] == f"trip:{t['id']}"]  # not until the trip is completed
    settle(DRIVER, t["id"])  # anyone not ticked is marked as not travelled before completing
    assert act("complete").status_code == 200 and act("complete").status_code == 200
    a = [x for x in _acct("racing_transport")["trips"] if x["id"] == f"trip:{t['id']}"]
    assert len(a) == 1 and a[0]["kind"] == "custom" and [x["name"] for x in a[0]["horses"]] == [h["name"]] and a[0]["amount"] is None and a[0]["driver_km"]["value"] == 64
    assert DB.events.count_documents({"type": "transport.travelled", "horse_ids": h["id"], "ref.id": t["id"]}) == 1
    assert DB.events.count_documents({"type": "transport.trip_completed", "ref.id": t["id"]}) == 1
    assert not DB.events.find_one({"type": "transport.travelled", "horse_ids": k["id"], "ref.id": t["id"]})
    d = call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()
    assert [x for x in d["trips"] if x["id"] == t["id"] and x["kind"] == "custom" and x["completed"]]
    assert act("cancel").status_code == 409  # a completed trip with travel keeps its evidence
    assert DB.transport_trips.count_documents({"id": t["id"]}) == 1


def test_interrupted_custom_trip_tick_is_recovered():
    h = horse("D", 30 + 14)
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": today(), "destination": "AUDIT Coolmore", "horse_ids": [h["id"]]}
    t = [x for x in call(DRIVER, "POST", "/api/portal/transport/custom", json=body).json()["trips"] if x.get("destination") == "AUDIT Coolmore"][0]
    DB.transport_trips.update_one({"id": t["id"]}, {"$set": {f"horses.{h['id']}.went": True}, "$push": {"pending": {"token": f"AUDIT_{uuid.uuid4()}", "at": OLD, "horse_id": h["id"], "went": True,
                                   "weight_kg": None, "by": DRIVER, "by_name": "Driver", "date": today(), "racecourse": t["racecourse"]}}})
    assert call(ADMIN, "POST", "/api/admin/recover").status_code == 200
    assert DB.events.count_documents({"type": "transport.travelled", "horse_ids": h["id"], "ref.id": t["id"]}) == 1


def test_driver_mileage_kept_beside_standard_distance():
    from test_phase2 import declare, trip
    h = horse("D", 30 + 15)
    declare(h, "Thurles")
    structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": "Thurles"}], channel="Racing")
    t = trip("Thurles")
    assert call(DRIVER, "POST", "/api/portal/transport/miles", json={"date": today(), "trip_id": t["id"], "km": 151}).status_code == 200
    t2 = next(x for x in _trips() if x["id"] == t["id"])
    assert t2["driver_km"]["value"] == 151 and t2["km_one_way"] == t["km_one_way"]  # never replaces the standard distance


def test_interrupted_vet_result_is_repaired_once():
    h = horse("D", 30 + 16)
    structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "X-ray", "status": "Requested", "date": today()}}])
    r = _row("vet", VET, h, "X-ray")
    DB.vet_jobs.update_one({"date": today(), "row_id": r["row_id"]}, {"$set": {"date": today(), "row_id": r["row_id"], "op_id": r["op_id"], "title": r["title"], "horses": r["horses"],
                            "horse_ids": r["horse_ids"], "done": True, "result": "AUDIT no fracture", "done_by": VET, "done_by_name": "Vet", "done_at": "2026-01-01T10:00:00+00:00",
                            "effects": f"AUDIT_{uuid.uuid4()}", "effects_at": OLD, "effects_by": VET}}, upsert=True)
    call(ADMIN, "POST", "/api/admin/recover")
    plan = DB.plans.find_one({"horse_id": h["id"], "category": "vet", "text": {"$regex": "^X-ray"}})
    assert plan["status"] == "reported_completed" and plan["result"] == "AUDIT no fracture" and _events(r["row_id"], "vet.done") == 1


def test_concurrent_amendment_and_administration():
    for n in range(3):
        h = horse("B", 40 + n)
        structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": today(), "last_date": D(3)}])
        ins = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"] and x.get("instruction_id")][0]["instruction_id"]
        res, gate = {}, threading.Barrier(2)

        def go(k, fn):
            gate.wait()
            res[k] = fn()
        a = threading.Thread(target=go, args=("amend", lambda: call("demo_trainer", "POST", f"/api/meds/courses/{ins}/amend", json={"start_date": D(1), "last_date": D(3), "reason": "AUDIT"})))
        c = threading.Thread(target=go, args=("confirm", lambda: call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "status": "given"})))
        a.start(); c.start(); a.join(); c.join()
        adm = DB.administrations.find_one({"instruction_id": ins, "status": "given"})
        course = DB.treatment_instructions.find_one({"id": ins})
        assert res["confirm"].status_code in (200, 409) and res["amend"].status_code in (200, 409)
        if adm:  # claimed while today was still in the course: genuine history, kept
            assert (course["course"].get("claims") or {}).get(adm["med_key"], {}).get("c") == adm["client_id"] and _events(adm["id"]) == 1
        else:
            assert res["confirm"].status_code == 409


def test_intelligence_new_categories_and_edited_older_messages():
    DB.intelligence_budget.delete_many({})
    _on()
    try:
        h = horse("D", 30 + 17)
        structured("demo_trainer", "chiropractor", [{"horse_id": h["id"], "values": {"status": "Requested", "date": today()}}])
        r = _row("chiropractor", CHIRO, h)
        _done("chiropractor", CHIRO, r)
        m1 = _native(f"Chiro did {h['name']} this morning")
        _sim(m1, [{"horse_id": h["id"], "horse_mention": h["name"], "category": "chiropractor", "subject": "chiropractor visit", "activity": "Chiro visit", "status": "completed", "dates": {"actual": today()}}])
        DB.intelligence_state.delete_one({"_id": "checkpoint"})
        run = call(ADMIN, "POST", "/api/admin/intelligence/run").json()
        assert run["status"] == "done" and not _sugs([m1])  # covered by the portal completion
        k = horse("D", 30 + 18)
        old = _native(f"{k['name']} physio booked")
        DB.messages.update_one({"id": old}, {"$set": {"created_at": "2020-01-01T00:00:00+00:00"}})  # an old message, before the checkpoint
        DB.intelligence_state.update_one({"_id": "checkpoint"}, {"$set": {"through": call(ADMIN, "GET", "/api/admin/intelligence").json()["checkpoint"]["through"]}})
        DB.messages.update_one({"id": old}, {"$set": {"edited_at": "2099-01-01T00:00:00+00:00"}})
        _sim(old, [{"horse_id": k["id"], "horse_mention": k["name"], "category": "physio", "subject": "physio", "activity": "Physio planned", "status": "planned", "dates": {"planned": today()}}])
        DB.messages.update_one({"id": old}, {"$set": {"edited_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}})
        import time
        time.sleep(1)
        run2 = call(ADMIN, "POST", "/api/admin/intelligence/run").json()
        assert run2["status"] == "done" and [s for s in _sugs([old]) if s["category"] == "physio"], run2  # the later edit is read, not skipped
    finally:
        call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "none"})
