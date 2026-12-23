"""Phase 6 (2026-12-23) regression tests for the independent audit findings: medication courses on hidden/merged horses,
stopped and withdrawn instructions, secondary roles in role protection, and intelligence cursors (same timestamps, edits).
Fictional audit DB only."""
import uuid

from test_audit_findings import LOOP
from test_journeys import DB, call, horse, structured, today, meds_rows
from test_phase3 import ADMIN
from test_phase4 import VET
from test_phase5 import _course


def _confirm(ins, user="demo_trainer", day=None):
    return call(user, "POST", "/api/meds/confirm", json={"client_id": f"aud-{uuid.uuid4()}", "instruction_id": ins["id"], "date": day or today()})


def test_stopped_instruction_is_not_due_and_cannot_be_confirmed_but_history_stays():
    h = horse("D", 41)
    ins = _course(h, "antepsin")
    assert _confirm(ins).status_code == 200
    DB.treatment_instructions.update_one({"id": ins["id"]}, {"$set": {"status": "stopped", "stopped_at": f"{today()}T08:00:00+00:00"}})
    rows = [r for r in meds_rows(today()) if r["instruction_id"] == ins["id"]]
    assert rows and all(r["outside_schedule"] and not r["can_confirm"] for r in rows)  # shown only as the dose already given
    assert rows[0]["state"] == "given"
    assert _confirm(ins).status_code == 409
    det = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
    t = next(x for x in det["treatments"] if x["id"] == ins["id"])
    assert t["course_log"]["given"] == 1


def test_withdrawn_course_is_never_due_but_given_doses_stay_on_the_horse_record():
    h = horse("D", 42)
    ins = _course(h, "antepsin")
    assert _confirm(ins).status_code == 200
    mid = ins["source"]["message_id"]
    assert call(ADMIN, "POST", f"/api/messages/{mid}/delete", json={"scope": "everyone"}).status_code == 200
    assert not [r for r in meds_rows(today()) if r["instruction_id"] == ins["id"] and r["state"] != "given"]
    assert _confirm(ins).status_code == 409
    det = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
    t = next(x for x in det["treatments"] if x["id"] == ins["id"])
    assert t["status"] == "withdrawn" and t["course_log"]["given"] == 1


def test_course_on_a_hidden_test_horse_is_not_shown_in_dailies():
    h = horse("D", 43)
    ins = _course(h, "antepsin")
    assert [r for r in meds_rows(today()) if r["instruction_id"] == ins["id"]]
    DB.horses.update_one({"id": h["id"]}, {"$set": {"status": "archived"}})
    try:
        assert not [r for r in meds_rows(today()) if r["instruction_id"] == ins["id"]]
        assert not [r for r in call(VET, "GET", f"/api/portal/vet/treatments?date={today()}").json().get("rows", []) if r.get("instruction_id") == ins["id"]] \
            if call(VET, "GET", f"/api/portal/vet/treatments?date={today()}").status_code == 200 else True
        assert _confirm(ins).status_code == 409
    finally:
        DB.horses.update_one({"id": h["id"]}, {"$set": {"status": "active"}})


def test_secondary_admin_role_is_protected_and_counted():
    u = f"audit_sec_{uuid.uuid4().hex[:6]}"
    DB.users.insert_one({"user_id": u, "id": u, "name": "AUDIT Secondary Admin", "role": "yard_staff", "extra_roles": ["admin"], "active": True, "env": None})
    try:
        # the trainer outranks yard staff, but not this person's secondary admin role
        assert call("demo_trainer", "PATCH", f"/api/users/{u}/role", json={"role": "pending"}).status_code == 403
        assert call("demo_trainer", "PATCH", f"/api/users/{u}", json={"active": False}).status_code == 403
        assert call("demo_trainer", "POST", "/api/users/bulk", json={"user_ids": [u], "role": "yard_staff", "extra_roles": []}).json()["refused"]
        assert DB.users.find_one({"user_id": u})["extra_roles"] == ["admin"]
    finally:
        DB.users.delete_one({"user_id": u})


def test_intelligence_reads_every_message_sharing_one_timestamp():
    import intelligence_context as ic
    ch = DB.channels.find_one({"name": "Work"})["id"]
    at = "2026-11-03T10:00:00.000000+00:00"
    DB.messages.insert_many([{"id": f"aud-ts-{i:03d}", "channel_id": ch, "text": f"AUDIT same time {i}", "created_at": at, "author_id": "demo_trainer",
                              "client_id": f"aud-ts-{i:03d}", "kind": "text"} for i in range(7)])
    try:
        scope = LOOP.run_until_complete(ic.restricted_scope())
        seen, cur = [], "2026-11-03T00:00:00+00:00"
        for _ in range(5):
            msgs, cut = LOOP.run_until_complete(ic.eligible_messages(cur, "2026-11-04T00:00:00+00:00", 3, scope))
            seen += [m["id"] for m in msgs if m["id"].startswith("aud-ts-")]
            if not cut:
                break
            cur = cut
        assert sorted(seen) == [f"aud-ts-{i:03d}" for i in range(7)] and len(seen) == 7  # every one read once, none skipped
    finally:
        DB.messages.delete_many({"id": {"$regex": "^aud-ts-"}})


def test_intelligence_rereads_an_older_message_edited_after_the_checkpoint():
    import intelligence_context as ic
    ch = DB.channels.find_one({"name": "Work"})["id"]
    DB.messages.insert_one({"id": "aud-ed-1", "channel_id": ch, "text": "AUDIT original", "created_at": "2026-11-05T09:00:00.000000+00:00",
                            "author_id": "demo_trainer", "client_id": "aud-ed-1", "kind": "text"})
    try:
        scope = LOOP.run_until_complete(ic.restricted_scope())
        first, cut = LOOP.run_until_complete(ic.eligible_messages("2026-11-05T00:00:00+00:00", "2026-11-05T12:00:00+00:00", 50, scope))
        assert "aud-ed-1" in [m["id"] for m in first] and cut is None
        DB.messages.update_one({"id": "aud-ed-1"}, {"$set": {"text": "AUDIT edited", "edited_at": "2026-11-05T15:00:00.000000+00:00"}})
        again, _ = LOOP.run_until_complete(ic.eligible_messages("2026-11-05T12:00:00+00:00", "2026-11-05T18:00:00+00:00", 50, scope))
        assert [m["text"] for m in again if m["id"] == "aud-ed-1"] == ["AUDIT edited"]
        later, _ = LOOP.run_until_complete(ic.eligible_messages("2026-11-05T18:00:00+00:00", "2026-11-06T00:00:00+00:00", 50, scope))
        assert "aud-ed-1" not in [m["id"] for m in later]  # read once per change, never again
    finally:
        DB.messages.delete_many({"id": "aud-ed-1"})


def test_instruction_status_defaults_to_requested_and_reaches_the_portals():
    from test_phase4 import CHIRO, PHYSIO, _row
    cases = [("vet_board", VET, "vet", {"procedure": "Bloods", "date": today()}, "Bloods"),
             ("chiropractor", CHIRO, "chiropractor", {"date": today()}, None),
             ("physio", PHYSIO, "physio", {"date": today()}, None)]
    for i, (kind, user, portal, vals, title) in enumerate(cases):
        h = horse("D", 44 + i)
        r = structured("demo_trainer", kind, [{"horse_id": h["id"], "values": vals}])  # no status chosen: posting is the request
        assert r.status_code == 200, r.text
        assert _vals(r)["status"] == "Requested"
        assert _row(portal, user, h, title)
    h = horse("D", 47)
    r = structured("demo_trainer", "clipping", [{"horse_id": h["id"], "values": {"clip": "Full", "date": today()}}])
    assert r.status_code == 200 and _vals(r)["status"] == "Needs clipping"
    # recording work already done is still possible when chosen explicitly
    h = horse("D", 48)
    r = structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Trim", "status": "Completed", "date": today()}}])
    assert r.status_code == 200 and _vals(r)["status"] == "Completed"


def _vals(r):
    m = r.json()
    return (m.get("entries") or (m.get("structured") or {}).get("entries"))[0]["values"]
