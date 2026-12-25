"""Regression tests for the independent audit (2026-12-21, YardApp-independent-audit-2026-12-21.md), against the real backend
(audit server, fictional `_audit` database, no AI). One test per audit finding that was resolved; the expected behaviour is the
audit's expectation or the business rule confirmed by the user on 2026-12-21. Run: python audit/audit_env.py test"""
import asyncio
import os
import sys
import threading
import uuid
from datetime import date, timedelta

from test_journeys import BASE, DB, D, H, accounts, call, cid, horse, meds_rows, structured, today

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
LOOP = asyncio.new_event_loop()  # one loop for the in-process checks (the database client stays bound to it)


def portal(user, kind):
    return call(user, "GET", f"/api/portal/{kind}?date={today()}").json()["rows"]


def rows_for(user, kind, h):
    return [r for r in portal(user, kind) if h["name"] in r["horses"]]


def delete(user, mid):
    return call(user, "POST", f"/api/messages/{mid}/delete", json={"scope": "everyone"})


# ---- P0 / P1 lifecycle
def test_cancelled_farrier_request_closes_the_original():
    h = horse("D", 10)
    structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Trim", "status": "Requested", "date": today()}}])
    assert len(rows_for("audit_farrier", "farrier", h)) == 1
    structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Trim", "status": "Cancelled", "date": today()}}])
    assert rows_for("audit_farrier", "farrier", h) == []
    plan = DB.plans.find_one({"horse_id": h["id"], "category": "farriery"})
    assert plan["status"] == "cancelled" and plan["history"][-1]["status_text"] == "Cancelled" and DB.plans.count_documents({"horse_id": h["id"], "category": "farriery"}) == 1


def test_vet_completion_links_to_the_request():
    h = horse("D", 11)
    structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "Bloods", "status": "Requested", "date": today()}}])
    structured("demo_vet", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "Bloods", "status": "Completed", "details": "AUDIT bloods normal", "date": today()}}])  # Bloods needs findings
    assert DB.plans.count_documents({"horse_id": h["id"], "category": "vet"}) == 1
    assert DB.plans.find_one({"horse_id": h["id"], "category": "vet"})["status"] == "reported_completed"
    assert len(rows_for("audit_visiting_vet", "vet", h)) == 1


def test_scope_request_and_result_are_one_activity():
    h = horse("D", 12)
    structured("demo_trainer", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Request scope", "date": today()}}])
    r = structured("demo_vet", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Record result", "result": "Ulcers reported", "date": today()}}])
    assert r.status_code == 200, r.text
    plans = list(DB.plans.find({"horse_id": h["id"], "category": "vet"}))
    assert len(plans) == 1 and plans[0]["status"] == "reported_completed" and plans[0].get("result")


def test_portal_tick_updates_activity_and_untick_is_in_history():
    h = horse("D", 13)
    structured("demo_trainer", "clipping", [{"horse_id": h["id"], "values": {"status": "Needs clipping", "clip": "Full", "date": today()}}])
    row = rows_for("audit_clipper", "clipping", h)[0]
    call("audit_clipper", "POST", "/api/portal/clipping/done", json={"date": today(), "row_id": row["row_id"]})
    assert DB.plans.find_one({"horse_id": h["id"], "category": "clipping"})["status"] == "reported_completed"
    call("audit_clipper", "POST", "/api/portal/clipping/done", json={"date": today(), "row_id": row["row_id"], "done": False})
    assert DB.plans.find_one({"horse_id": h["id"], "category": "clipping"})["status"] == "planned"
    assert DB.events.find_one({"type": "clipping.undone", "horse_ids": h["id"]})


def test_deleted_message_keeps_the_confirmed_service_for_review():
    h = horse("D", 14)
    r = structured("demo_trainer", "clipping", [{"horse_id": h["id"], "values": {"status": "Needs clipping", "clip": "Trace", "date": today()}}])
    row = rows_for("audit_clipper", "clipping", h)[0]
    call("audit_clipper", "POST", "/api/portal/clipping/done", json={"date": today(), "row_id": row["row_id"]})
    assert delete("demo_trainer", r.json()["id"]).status_code == 200
    j = [x for x in accounts()[0]["clipping"]["jobs"] if h["name"] in x["horses"]]
    assert j and j[0]["review"]  # the work was done: kept, marked for review, never silently charged or erased


def test_withdrawn_course_rejects_a_stale_tick():
    h = horse("A", 6)
    r = structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": D(0), "last_date": D(2)}])
    ins = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]][0]["instruction_id"]
    delete("demo_trainer", r.json()["id"])
    t = call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "status": "given"})
    assert t.status_code == 409 and not DB.administrations.find_one({"instruction_id": ins})


def test_unclear_frequency_is_not_scheduled():
    h = horse("A", 7)
    structured("demo_trainer", "other_medication", [{"horse_id": h["id"], "values": {"product": "AUDIT_Alt", "start": today(), "last": D(4), "frequency": "every other day", "status": "Instructed"}}])
    assert not [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]]
    assert DB.treatment_instructions.find_one({"product": "AUDIT_Alt"})["course"]["status"] == "frequency_unclear"


def test_stopped_other_medication_stops_future_days():
    h = horse("A", 8)
    structured("demo_trainer", "other_medication", [{"horse_id": h["id"], "values": {"product": "AUDIT_Stop", "start": D(-1), "last": D(3), "frequency": "once daily", "status": "Instructed"}}])
    assert [x for x in meds_rows(D(1)) if x["horse"]["id"] == h["id"]]
    structured("demo_trainer", "other_medication", [{"horse_id": h["id"], "values": {"product": "AUDIT_Stop", "start": today(), "status": "Stopped"}}])
    assert not [x for x in meds_rows(D(1)) if x["horse"]["id"] == h["id"]]


def test_single_day_course_shows_it_finishes():
    h = horse("A", 9)
    structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": today(), "last_date": today()}])
    r = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]][0]
    assert r["single_day"] is True


def test_stopped_poultice_not_shown_next_day():
    h = horse("B", 7)
    structured("demo_trainer", "bandages", [{"horse_id": h["id"], "values": {"type": "Poultice", "location": "N/F", "start": D(-1), "last": D(3), "status": "Instruction"}}])
    structured("demo_trainer", "bandages", [{"horse_id": h["id"], "values": {"type": "Poultice", "location": "N/F", "start": today(), "status": "Removed"}}])
    nxt = call("demo_trainer", "GET", f"/api/dailies2?date={D(1)}").json()["cards"]["bandages"]
    assert not [x for x in nxt if x["horse"]["id"] == h["id"]]


def test_deleted_pending_message_is_not_recreated():
    h = horse("D", 15)
    mid = f"AUDIT_{uuid.uuid4()}"
    old = "2026-01-01T09:00:00+00:00"
    DB.messages.insert_one({"id": mid, "client_id": mid, "channel_id": cid(), "author_id": "demo_trainer", "author_name": "Henry", "text": "Vet Board", "kind": "structured", "analyse": False,
                            "created_at": old, "deleted": True, "structured_pending": {"type": "vet_board", "entries": [{"horse_id": h["id"], "horse_name": h["name"],
                            "values": {"procedure": "X-ray", "status": "Requested", "date": today(), "kind": "instruction"}}]}})
    call("demo_admin_demo", "POST", "/api/admin/reliability/check")
    assert not DB.plans.find_one({"source.message_id": mid}) and not DB.structured_entries.find_one({"message_id": mid})


def test_interrupted_structured_write_finishes_the_missing_plan():
    h = horse("D", 16)
    mid = f"AUDIT_{uuid.uuid4()}"
    old = "2026-01-01T09:00:00+00:00"
    src = {"message_id": mid, "channel_id": cid(), "item_idx": 0}
    DB.messages.insert_one({"id": mid, "client_id": mid, "channel_id": cid(), "author_id": "demo_trainer", "author_name": "Henry", "text": "Farrier", "kind": "structured", "analyse": False,
                            "created_at": old, "structured_pending": {"type": "farrier", "entries": [{"horse_id": h["id"], "horse_name": h["name"],
                            "values": {"activity": "Front shoes", "status": "Requested", "date": today(), "kind": "instruction"}}]}})
    DB.events.insert_one({"id": f"AUDIT_{uuid.uuid4()}", "type": "structured.farrier", "horse_ids": [h["id"]], "source": src, "occurred_at": old})  # crash after the event
    call("demo_admin_demo", "POST", "/api/admin/reliability/check")
    assert DB.plans.find_one({"source.message_id": mid}), "the plan (and so the portal job) must still be written"


# ---- Transport
def _trip_setup(i):
    decl = list(DB.hri_declarations.find({"date": today(), "racecourse": "Navan", "fixture": "audit"}, {"_id": 0}))[0]
    return decl


def test_weight_alone_is_not_departure_and_staff_only_is_not_chargeable():
    decl = _trip_setup(0)
    staff = call("demo_trainer", "GET", "/api/portal/staff").json()[:1]
    structured("demo_racing", "going_racing", [{"horse_id": decl["horse_id"], "race_date": today(), "racecourse": "Navan", "staff_ids": [s["user_id"] for s in staff]}], channel="Racing")
    call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Navan", "kind": "horse", "id": decl["horse_id"], "weight_kg": 500})
    t = [x for x in call("audit_driver", "GET", f"/api/portal/transport?date={today()}").json()["trips"] if x["racecourse"] == "Navan"][0]
    assert t["horses"][0].get("went") is None
    if staff:
        call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Navan", "kind": "staff", "id": staff[0]["user_id"], "went": True})
        sec = accounts()[0]["racing_transport"]
        # rule confirmed 2026-12-21: a trip needs a horse; staff ticks stay in the Transport portal but are never an Accounts item
        assert not [x for x in sec["trips"] if x["racecourse"] == "Navan"] and "staff_only" not in sec
        t2 = [x for x in call("audit_driver", "GET", f"/api/portal/transport?date={today()}").json()["trips"] if x["racecourse"] == "Navan"][0]
        assert any(s.get("went") for s in t2["staff"])


def test_confirmed_journey_survives_withdrawn_message_and_mileage_is_kept():
    h = horse("C", 9)  # its own fictional declaration at a course no other test uses
    DB.hri_declarations.insert_one({"key": f"{today()}|Fairyhouse|{h['name'].casefold()}", "date": today(), "racecourse": "Fairyhouse", "race": "1", "off_time": "1:00PM",
                                    "horse_name": h["name"], "horse_id": h["id"], "active": True, "fixture": "audit"})
    call("demo_trainer", "POST", "/api/accounts/racecourses", json={"name": "Fairyhouse", "km": 100})
    decl = {"horse_id": h["id"], "horse_name": h["name"]}
    r = structured("demo_racing", "going_racing", [{"horse_id": decl["horse_id"], "race_date": today(), "racecourse": "Fairyhouse"}], channel="Racing")
    call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Fairyhouse", "kind": "horse", "id": decl["horse_id"], "went": True})
    assert call("audit_driver", "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": f"{today()}|Fairyhouse", "action": "complete"}).status_code == 200  # racing journeys count once confirmed
    call("demo_trainer", "POST", "/api/accounts/racecourses", json={"name": "Fairyhouse", "km": 999})
    delete("demo_racing", r.json()["id"])
    trips = [x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == "Fairyhouse"]
    assert trips and decl["horse_name"] in [x["name"] for x in trips[0]["horses"]] and trips[0]["review"]
    assert trips[0]["km_return"] == 200  # the distance at the time of travel, not today's setting


# ---- Accounts rules
def test_farrier_visible_everywhere_but_zero_owner_charges():
    h = horse("D", 17)
    r = structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Full set", "status": "Requested", "date": today()}}])
    row = rows_for("audit_farrier", "farrier", h)[0]
    call("audit_farrier", "POST", "/api/portal/farrier/done", json={"date": today(), "row_id": row["row_id"]})
    d = call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()
    assert [x for x in d["groups"]["services"] if x["row_id"] == row["row_id"] and x.get("portal_done")]
    assert DB.events.find_one({"type": "farrier.done", "horse_ids": h["id"]})
    secs, _ = accounts()
    assert "farrier" not in secs
    assert DB.charge_candidates.count_documents({"source.message_id": r.json()["id"]}) == 0


def test_no_new_legacy_candidates_and_only_agreed_prices():
    h = horse("A", 10)
    r = structured("demo_trainer", "antibiotics", [{"horse_id": h["id"], "product": "Doxivet", "start_date": today(), "last_date": D(1)}])
    assert DB.charge_candidates.count_documents({"source.message_id": r.json()["id"]}) == 0
    ins = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]][0]["instruction_id"]
    call("demo_staff_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "status": "given"})
    item = [i for x in accounts()[0]["treatments"]["horses"] if x["horse"]["id"] == h["id"] for i in x["items"]][0]
    assert item["chargeability"] == "rule_to_agree" and item["amount"] is None and item["source"]["collection"] == "administrations" and item["id"].startswith("adm:")


# ---- Concurrency (real MongoDB, unique indexes built before the first request)
def _race(fn, n=6):
    out = []
    ts = [threading.Thread(target=lambda: out.append(fn())) for _ in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def test_simultaneous_medication_ticks_make_one_administration():
    h = horse("A", 11)
    structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": today(), "last_date": D(1)}])
    ins = [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"]][0]["instruction_id"]
    users = ["demo_staff_a", "demo_barn_a", "demo_trainer"]
    _race(lambda: call(users[threading.get_ident() % 3], "POST", "/api/meds/confirm",
                       json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "status": "given"}).status_code)
    assert DB.administrations.count_documents({"instruction_id": ins, "status": "given"}) == 1


def test_simultaneous_portal_ticks_make_one_job():
    h = horse("D", 18)
    structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "X-ray", "status": "Requested", "date": today()}}])
    row = rows_for("audit_visiting_vet", "vet", h)[0]
    _race(lambda: call("audit_visiting_vet", "POST", "/api/portal/vet/done", json={"date": today(), "row_id": row["row_id"], "result": "AUDIT result"}).status_code)
    assert DB.vet_jobs.count_documents({"row_id": row["row_id"]}) == 1
    assert DB.events.count_documents({"type": "vet.done", "ref.id": row["row_id"]}) == 1


# ---- HRI identity (exact publication function, in-process against the audit database)
def test_two_hri_ids_with_one_name_never_overwrite_one_register_horse():
    import hri_routes
    from hri_matching import norm, ACTIVE
    name = f"AUDIT Same Name {uuid.uuid4().hex[:6]}"
    DB.horses.insert_one({"id": f"AUDIT_{uuid.uuid4()}", "name": name, "status": "active", "barn_id": "D"})
    DB.hri_settings.delete_one({"_id": "app"})  # isolated audit database only: first publication

    def hh(i):
        return {"hri_id": f"AUDIT-HRI-{i}-{name}", "name": name, "key": norm(name), "status": "In training", "racing_status": ACTIVE, "owner": "Fictional Owner",
                "verified": True, "description": "", "image_hash": None}
    res = LOOP.run_until_complete(hri_routes.publish_to_yardapp([hh(1), hh(2)], {}, "AUDIT-RUN"))
    assert res["identity_reviews"] == 2
    assert DB.horses.count_documents({"name": name, "hri_id": {"$exists": True}}) == 0


# ---- Privacy
def test_reply_preview_only_from_the_same_chat():
    other = DB.channels.find_one({"name": "Racing"})["id"]
    m = call("demo_trainer", "POST", f"/api/channels/{other}/messages", json={"text": "AUDIT other chat", "client_id": f"AUDIT_{uuid.uuid4()}", "analyse": False}).json()
    r = call("demo_trainer", "POST", f"/api/channels/{cid()}/messages", json={"text": "AUDIT reply", "client_id": f"AUDIT_{uuid.uuid4()}", "reply_to": m["id"], "analyse": False}).json()
    msgs = call("demo_trainer", "GET", f"/api/channels/{cid()}/messages").json()
    mine = [x for x in (msgs.get("messages") if isinstance(msgs, dict) else msgs) if x["id"] == r["id"]][0]
    assert not mine.get("reply_preview")


def test_restricted_chat_never_reaches_ai():
    import ai
    from core import db
    ch = DB.channels.find_one({"restricted": True})
    assert ch and not ch.get("confidential")
    mid = f"AUDIT_{uuid.uuid4()}"
    DB.messages.insert_one({"id": mid, "channel_id": ch["id"], "author_id": "demo_hs", "text": "AUDIT incident text", "created_at": "2026-01-01T09:00:00+00:00"})

    async def run():
        await ai.process_message({"user_id": "demo_hs", "role": "hs_manager"}, await db.messages.find_one({"id": mid}, {"_id": 0}))
    LOOP.run_until_complete(run())  # returns before any provider call (no AI key in this environment: a call would raise)
    assert not DB.proposals.find_one({"message_id": mid})
