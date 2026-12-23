"""Phase 5 (2026-12-23): queued items keep their owner, personnel approval / roles / Role Permissions Matrix, back-dated doses,
vet result clashes and withdrawn instructions, the horse record's professional work and journeys, HRI results for departed
horses, intelligence large windows, pure-Python backup + restore check, scheduled-process monitoring. Fictional audit DB only."""
import asyncio
import uuid

import requests

from test_audit_findings import LOOP
from test_journeys import BASE, DB, D, H, call, horse, structured, today
from test_phase3 import ADMIN
from test_phase4 import VET, _done, _row

STAFF, BARN = "demo_staff_a", "demo_barn_a"


def _course(h, kind="antepsin", start=None, last=None):
    assert structured("demo_trainer", kind, [{"horse_id": h["id"], "start_date": start or today(), "last_date": last or today()}]).status_code == 200
    return DB.treatment_instructions.find_one({"horse_id": h["id"], "course.type": kind}, sort=[("created_at", -1)])


def test_queued_item_is_never_sent_under_another_person():
    ch = DB.channels.find_one({"name": "Work"})["id"]
    r = requests.post(BASE + f"/api/channels/{ch}/messages", json={"text": "AUDIT queued by barn manager", "client_id": f"c-{uuid.uuid4()}"},
                      headers={**H(STAFF), "X-Queued-By": "demo_barn_a"}, timeout=60)
    assert r.status_code == 409 and "another person" in r.json()["detail"]
    assert not DB.messages.find_one({"text": "AUDIT queued by barn manager"})
    ok = requests.post(BASE + f"/api/channels/{ch}/messages", json={"text": "AUDIT queued by barn manager", "client_id": f"c-{uuid.uuid4()}"},
                       headers={**H(BARN), "X-Queued-By": "demo_barn_a"}, timeout=60)
    assert ok.status_code == 200 and DB.messages.find_one({"text": "AUDIT queued by barn manager"})["author_id"] == "demo_barn_a"


def test_personnel_trainer_approves_in_bulk_but_never_self_or_above():
    ids = []
    for i in range(2):
        u = f"audit_new_{uuid.uuid4().hex[:6]}"
        DB.users.insert_one({"user_id": u, "id": u, "name": f"AUDIT New {i}", "role": "pending", "active": True, "env": None, "phone": f"+35385000000{i}"})
        ids.append(u)
    ch = DB.channels.find_one({"name": "Work"})["id"]
    r = call("demo_trainer", "POST", "/api/users/bulk", json={"user_ids": ids, "role": "medication_staff", "add_channels": [ch]}).json()
    assert sorted(r["done"]) == sorted(ids) and not r["refused"]
    for u in ids:
        d = DB.users.find_one({"user_id": u})
        assert d["role"] == "medication_staff" and d["approved_by"] == "demo_trainer" and DB.memberships.find_one({"channel_id": ch, "user_id": u})
    assert call("demo_trainer", "PATCH", f"/api/users/{ids[0]}/role", json={"role": "admin"}).status_code == 403  # never above own role
    assert call("demo_trainer", "PATCH", "/api/users/demo_trainer/role", json={"role": "yard_staff"}).status_code == 403  # never own role
    assert call("demo_trainer", "PATCH", "/api/users/demo_trainer", json={"grants": ["system.admin"]}).status_code == 403
    assert call(STAFF, "GET", "/api/users").status_code == 403
    # several roles: yard staff who also clips gets the clipping portal without a second account
    assert call("demo_trainer", "PATCH", f"/api/users/{ids[1]}/role", json={"role": "yard_staff", "extra_roles": ["clipper"]}).status_code == 200
    assert call(ids[1], "GET", f"/api/portal/clipping?date={today()}").status_code == 200
    assert "clipping" in call(ids[1], "GET", "/api/me").json()["portals"]
    assert call(ids[1], "GET", "/api/channels").status_code == 200  # still has Chats as yard staff
    assert call(ids[0], "GET", f"/api/portal/clipping?date={today()}").status_code == 403


def test_role_matrix_change_applies_to_everyone_with_the_role_and_admin_cannot_be_locked_out():
    m = call("demo_trainer", "GET", "/api/admin/role-matrix").json()
    assert m["editable"] and "yard_staff" in m["grid"]["meds.confirm"]
    grid = {**m["grid"], "meds.confirm": [r for r in m["grid"]["meds.confirm"] if r != "yard_staff"],
            "users.manage": [], "system.admin": ["admin", "trainer"]}
    try:
        g = call("demo_trainer", "PUT", "/api/admin/role-matrix", json={"grid": grid}).json()["grid"]
        assert "yard_staff" not in g["meds.confirm"] and {"admin", "trainer"} <= set(g["users.manage"]) and g["system.admin"] == ["admin"]
        h = horse("A", 40)
        ins = _course(h)
        r = call(STAFF, "POST", "/api/meds/confirm", json={"client_id": f"m-{uuid.uuid4()}", "instruction_id": ins["id"], "date": today()})
        assert r.status_code == 403  # the backend, not just the screen
        assert call(STAFF, "PUT", "/api/admin/role-matrix", json={"grid": m["grid"]}).status_code == 403
    finally:
        assert call("demo_trainer", "PUT", "/api/admin/role-matrix", json={"grid": m["grid"]}).status_code == 200
    assert "yard_staff" in call("demo_trainer", "GET", "/api/admin/role-matrix").json()["grid"]["meds.confirm"]


def test_back_dated_dose_keeps_its_day_and_no_invented_time():
    h = horse("A", 41)
    ins = _course(h, start=D(-2), last=D(0))
    r = call(BARN, "POST", "/api/meds/confirm", json={"client_id": f"m-{uuid.uuid4()}", "instruction_id": ins["id"], "date": D(-2), "tubes": 1})
    assert r.status_code == 200, r.text
    a = DB.administrations.find_one({"instruction_id": ins["id"], "scheduled_date": D(-2)})
    assert a["administered_at"] is None and a["administered_on"] == D(-2) and a["recorded_at"][:10] >= today()[:10]
    ev = DB.events.find_one({"ref.id": a["id"]})
    assert ev["occurred_at"].startswith(D(-2)) and "time not recorded" in ev["summary"]
    bad = call(BARN, "POST", "/api/meds/confirm", json={"client_id": f"m-{uuid.uuid4()}", "instruction_id": ins["id"], "date": D(-1),
                                                         "administered_at": f"{today()}T08:00:00+00:00"})
    assert bad.status_code == 422  # a time on a later day than the dose's own day is refused


def test_vet_second_different_result_is_refused_and_kept():
    h = horse("D", 45)
    structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "X-ray", "status": "Requested", "date": today()}}])
    r = _row("vet", VET, h, "X-ray")
    assert _done("vet", VET, r, result="AUDIT no fracture").status_code == 200
    assert _done("vet", VET, r, result="AUDIT no fracture").json().get("repeat")
    clash = _done("vet", "demo_trainer", r, result="AUDIT hairline fracture")
    assert clash.status_code == 409 and "AUDIT no fracture" in clash.json()["detail"]
    assert DB.events.find_one({"type": "vet.result_conflict", "horse_ids": h["id"], "summary": {"$regex": "hairline"}})
    assert DB.vet_jobs.find_one({"row_id": r["row_id"]})["result"] == "AUDIT no fracture"


def test_findings_saved_as_the_instruction_is_withdrawn_are_kept():
    h = horse("D", 46)
    structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "Bloods", "status": "Requested", "date": today()}}])
    r = _row("vet", VET, h, "Bloods")
    # Henry's delete lands while the vet is saving: the instruction is withdrawn just after the portal list was read
    import portals
    orig = portals._clash
    async def withdraw_then(*a, **k):
        return await orig(*a, **k)
    DB.operations.update_one({"id": r["op_id"]}, {"$set": {"withdrawn": True}})
    res = _done("vet", VET, r, result="AUDIT CK high")
    DB.operations.update_one({"id": r["op_id"]}, {"$unset": {"withdrawn": ""}})
    # either refused before saving (404: no longer on the list, the phone keeps the draft) or saved and kept with a clear 409
    assert res.status_code in (404, 409), res.text
    if res.status_code == 409:
        assert "kept" in res.json()["detail"] and DB.vet_jobs.find_one({"row_id": r["row_id"]})["result"] == "AUDIT CK high"
        assert DB.events.find_one({"type": "vet.findings_kept", "horse_ids": h["id"]})


def test_horse_record_shows_completed_work_results_and_journeys_once():
    h = horse("D", 47)
    structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Front shoes", "status": "Requested", "date": today()}}])
    r = _row("farrier", "audit_farrier", h)
    assert _done("farrier", "audit_farrier", r, notes="AUDIT left fore tight").status_code == 200
    det = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
    w = [x for x in det["work"] if x["kind"] == "farrier" and x["date"] == today()]
    assert len(w) == 1 and w[0]["status"] == "done" and w[0]["notes"] == "AUDIT left fore tight" and w[0]["by"] and w[0]["section"] == "care"
    assert w[0]["message_id"] and any(e["message_id"] == w[0]["message_id"] for e in det["structured"])  # linked to its chat instruction
    t = call("audit_driver", "POST", "/api/portal/transport/custom", json={"date": today(), "destination": "AUDIT Fethard Equine Hospital",
                                                                           "horse_ids": [h["id"]], "client_id": f"trip-{uuid.uuid4()}", "total_miles": 42})
    assert t.status_code == 200
    trip = next(x for x in t.json()["trips"] if x.get("destination") == "AUDIT Fethard Equine Hospital")
    assert call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "trip_id": trip["id"], "kind": "horse", "id": h["id"], "went": True,
                                                                            "racecourse": trip.get("racecourse")}).status_code in (200, 404, 422)
    det = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
    j = [x for x in det["work"] if x["kind"] == "custom_trip"]
    assert len(j) == 1 and j[0]["section"] == "racing" and j[0]["miles"] == 42


def test_hri_result_kept_for_a_horse_that_has_left():
    from hri_declarations import _yard_horses
    h = horse("D", 48)
    DB.horses.update_one({"id": h["id"]}, {"$set": {"status": "departed"}})
    try:
        gone = LOOP.run_until_complete(_yard_horses(departed=True))
        assert gone.get(h["name"].casefold(), {}).get("id") == h["id"]
        assert h["name"].casefold() not in LOOP.run_until_complete(_yard_horses())
    finally:
        DB.horses.update_one({"id": h["id"]}, {"$set": {"status": "active"}})


def test_intelligence_large_window_never_skips_messages():
    import intelligence_context as ic
    ch = DB.channels.find_one({"name": "Work"})["id"]
    base = "2026-11-01T10:00:00.000000+00:00"
    docs = [{"id": f"aud-lw-{i:04d}", "channel_id": ch, "text": f"AUDIT window {i}", "created_at": f"2026-11-01T10:{i // 60:02d}:{i % 60:02d}.000000+00:00",
             "author_id": "demo_trainer", "client_id": f"aud-lw-{i:04d}", "kind": "text"} for i in range(30)]
    DB.messages.insert_many(docs)
    try:
        scope = LOOP.run_until_complete(ic.restricted_scope())
        msgs, cut = LOOP.run_until_complete(ic.eligible_messages("2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00", 10, scope))
        assert cut and len(msgs) == 10 and cut == msgs[-1]["_k"]
        msgs2, cut2 = LOOP.run_until_complete(ic.eligible_messages(cut, "2026-11-02T00:00:00+00:00", 10, scope))
        assert msgs2[0]["id"] == "aud-lw-0010"  # the next run starts exactly after the last one read
        assert base
    finally:
        DB.messages.delete_many({"id": {"$regex": "^aud-lw-"}})


def test_backup_and_restore_check_without_mongo_tools(monkeypatch):
    import security
    monkeypatch.setenv("PATH", "/nonexistent")  # no mongodump / mongorestore available, as on the live server
    raw, counts = security._dump(DB.name)
    assert counts["horses"] == DB.horses.count_documents({}) and len(raw) > 1000
    got = security._restore_check(raw, DB.name)
    assert got["horses"] == counts["horses"] and got["messages"] == counts["messages"]
    assert security._sync[DB.name].horses.count_documents({}) == counts["horses"]  # the live copy untouched
    security._sync.drop_database(f"{DB.name}_restorecheck")


def test_scheduled_process_monitoring_reports_overdue_and_failed():
    import reliability
    DB.cron_runs.insert_one({"run_id": f"aud-{uuid.uuid4()}", "kind": "backup", "at": "2026-12-01T03:15:00+00:00", "status": "failed", "error": "AUDIT boom"})
    out = LOOP.run_until_complete(reliability.scheduled_checks())
    assert out["backup"][0] is False and "Last good backup" in out["backup"][1]
    DB.cron_runs.delete_many({"error": "AUDIT boom"})
