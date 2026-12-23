"""Phase 9 (2026-12-23): Dailies lifecycle (reschedule / cancel / not done / correct, per horse), stomach-scope pending in the Vet portal,
supplier notifications, reminders, Henry's summary, the date-specific Requires Attention dropdown and the AI 'Recorded with the form' check.
Fictional audit DB only; notifications go to fictional inboxes (no device subscriptions exist)."""
from datetime import date, timedelta

import pytest

from test_audit_findings import LOOP
from test_journeys import DB, call, structured, today, accounts
from test_independent_portal_matrix import new_horse, post, rows, tick, json_ok, charged, TRAINER, STAFF

VET, FARRIER, CLIPPER = "audit_visiting_vet", "audit_farrier", "audit_clipper"


def D(n):
    return (date.fromisoformat(today()) + timedelta(days=n)).isoformat()


def dailies(day, user=TRAINER):
    return json_ok(call(user, "GET", f"/api/dailies2?date={day}"))


def drow(day, hid, user=TRAINER):
    return [r for g in dailies(day, user)["groups"].values() for r in g if hid in r["horse_ids"]]


def outcome(op_id, user=TRAINER, **kw):
    return call(user, "POST", f"/api/portal/outcome/{op_id}", json=kw)


def test_reschedule_keeps_the_original_day_and_moves_the_same_activity_twice():
    h = new_horse()
    post("farrier", h, {"activity": "Full set"})
    r, = rows("farrier", FARRIER, h["id"])
    json_ok(outcome(r["op_id"], action="reschedule", new_date=D(2), reason="AUDIT farrier away"))
    old, = drow(today(), h["id"])
    assert old["moved_to"]["to_date"] == D(2) and old["moved_to"]["reason"] == "AUDIT farrier away" and old["moved_to"]["by_name"]
    assert "reschedule" not in old["options"]
    new, = drow(D(2), h["id"])
    assert new["op_id"] == r["op_id"] and new["moved_from"]["from_date"] == today()
    assert tick("farrier", FARRIER, r).status_code == 409  # the old day's row can't be ticked any more
    json_ok(outcome(r["op_id"], action="reschedule", new_date=D(3), reason="AUDIT again"))
    assert drow(D(3), h["id"])[0]["op_id"] == r["op_id"]
    assert drow(D(2), h["id"])[0]["moved_to"]["to_date"] == D(3)
    assert DB.plans.count_documents({"horse_ids": h["id"], "withdrawn": {"$ne": True}}) == 1  # never a duplicate activity


def test_cancel_and_not_done_need_a_reason_keep_history_and_charge_nothing():
    h = new_horse()
    post("clipping", h, {"clip": "Full"})
    r, = rows("clipping", CLIPPER, h["id"])
    assert outcome(r["op_id"], action="cancel", reason="").status_code == 422
    json_ok(outcome(r["op_id"], action="cancel", reason="AUDIT horse sold"))
    row, = drow(today(), h["id"])
    assert row["state"] == "cancelled" and row["last_outcome"]["reason"] == "AUDIT horse sold"
    assert not charged("clipping", r)
    h2 = new_horse()
    post("clipping", h2, {"clip": "Trace"})
    r2, = rows("clipping", CLIPPER, h2["id"])
    json_ok(outcome(r2["op_id"], user=CLIPPER, action="not_done", reason="AUDIT too wet"))
    assert drow(today(), h2["id"])[0]["state"] == "confirmed_not_done"
    assert not charged("clipping", r2)


def test_one_horse_of_several_is_managed_on_its_own():
    a, b = new_horse(), new_horse()
    json_ok(structured(TRAINER, "farrier", [{"horse_id": a["id"], "values": {"date": today(), "activity": "Full set"}}]))
    p = DB.plans.find_one({"horse_ids": a["id"]})
    DB.plans.update_one({"id": p["id"]}, {"$set": {"horse_ids": [a["id"], b["id"]]}})
    DB.operations.update_one({"links.id": p["id"]}, {"$addToSet": {"horse_ids": b["id"]}})
    op = DB.operations.find_one({"links.id": p["id"]})
    json_ok(outcome(op["id"], action="reschedule", new_date=D(1), reason="AUDIT one horse lame", horse_ids=[a["id"]]))
    assert DB.plans.find_one({"id": p["id"]})["horse_ids"] == [b["id"]]
    assert DB.plans.find_one({"split_from": p["id"]})["planned_date"] == D(1)
    assert any(r["horse_ids"] == [a["id"]] for r in drow(D(1), a["id"]))


def test_conflicting_changes_never_overwrite_a_completion():
    h = new_horse()
    post("farrier", h, {"activity": "Full set"})
    r, = rows("farrier", FARRIER, h["id"])
    json_ok(tick("farrier", FARRIER, r))
    res = outcome(r["op_id"], action="cancel", reason="AUDIT too late", expected_version=None)
    assert res.status_code == 409 and "Already" in res.json()["detail"]
    stale = outcome(r["op_id"], action="reopen", reason="AUDIT wrong horse", expected_version=0)
    assert stale.status_code == 409
    json_ok(outcome(r["op_id"], action="reopen", reason="AUDIT ticked by mistake"))
    r2, = rows("farrier", FARRIER, h["id"])
    assert not r2["done"]


def test_staff_without_rights_cannot_change_work():
    h = new_horse()
    post("farrier", h, {"activity": "Full set"})
    r, = rows("farrier", FARRIER, h["id"])
    assert outcome(r["op_id"], user=STAFF, action="cancel", reason="AUDIT no").status_code in (403, 404)
    assert outcome(r["op_id"], user=CLIPPER, action="cancel", reason="AUDIT no").status_code in (403, 404)


def test_scope_result_pending_from_chats_shows_in_the_vet_portal_dailies_and_horse():
    h = new_horse()
    post("stomach_scope", h, {"mode": "Request scope"})
    post("stomach_scope", h, {"mode": "Record result", "result": "Result pending"})
    r, = rows("vet", VET, h["id"])
    assert not r["done"] and r["pending"]
    d, = drow(today(), h["id"])
    assert d.get("portal_pending") and d["state"] != "reported_completed"
    assert not charged("veterinary", r)
    post("stomach_scope", h, {"mode": "Record result", "result": "Clear"})
    r, = rows("vet", VET, h["id"])
    assert r["done"] and not r["pending"]
    assert DB.plans.count_documents({"horse_ids": h["id"], "form": "stomach_scope"}) == 1


@pytest.fixture
def notifying(monkeypatch):
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    yield


def test_one_combined_supplier_notification_for_a_multi_horse_request(notifying):
    import notify_ops
    hs = [new_horse() for _ in range(3)]
    msg = json_ok(structured(TRAINER, "clipping", [{"horse_id": h["id"], "values": {"date": today(), "clip": "Full"}} for h in hs]))
    DB.notifications.delete_many({"dedupe_key": {"$regex": f"^req:{msg['id']}"}})
    LOOP.run_until_complete(notify_ops.work_requested(msg["id"], {"user_id": "demo_trainer"}))
    got = list(DB.notifications.find({"dedupe_key": {"$regex": f"^req:{msg['id']}"}}))
    clippers = {u["user_id"] for u in DB.users.find({"$or": [{"role": "clipper"}, {"extra_roles": "clipper"}]})}
    assert got and {n["user_id"] for n in got} == clippers and len(got) == len(clippers)
    assert all(all(h["name"] in n["body"] for h in hs) for n in got)
    assert all(n["link"].startswith("/portal/clipping?date=") for n in got)
    LOOP.run_until_complete(notify_ops.work_requested(msg["id"], {"user_id": "demo_trainer"}))
    assert DB.notifications.count_documents({"dedupe_key": {"$regex": f"^req:{msg['id']}"}}) == len(got)  # never twice


def test_reminders_go_only_to_the_responsible_team_once_and_summary_only_when_needed(notifying):
    import notify_ops
    day = D(-3)  # a quiet fictional day of its own
    DB.notifications.delete_many({"dedupe_key": {"$regex": f"^(remind|summary):{day}"}})
    s = LOOP.run_until_complete(notify_ops.send_summary(day))
    base = LOOP.run_until_complete(notify_ops.outstanding(day))
    if not (base["work"] or base["meds"] or base["transport"] or base["pending"]):
        assert s["sent"] == 0
    h = new_horse()
    json_ok(structured(TRAINER, "farrier", [{"horse_id": h["id"], "values": {"date": day, "activity": "Full set"}}]))
    r1 = LOOP.run_until_complete(notify_ops.send_reminders(day))
    r2 = LOOP.run_until_complete(notify_ops.send_reminders(day))
    farriers = {u["user_id"] for u in DB.users.find({"$or": [{"role": "farrier"}, {"extra_roles": "farrier"}]})}
    got = {n["user_id"] for n in DB.notifications.find({"dedupe_key": {"$regex": f"^remind:{day}"}, "body": {"$regex": "farrier"}})}
    assert farriers <= got and r2["recipients"] == 0 and r1["recipients"] >= len(farriers)
    assert not {u["user_id"] for u in DB.users.find({"role": "clipper"})} & got - farriers
    DB.notifications.delete_many({"dedupe_key": {"$regex": f"^summary:{day}"}})  # the first call may already have sent today's single summary
    s = LOOP.run_until_complete(notify_ops.send_summary(day))
    assert s["sent"] >= 1 and any("farrier" in p for p in s["parts"])
    assert LOOP.run_until_complete(notify_ops.send_summary(day))["sent"] == 0  # one summary per day, never repeated


def test_requires_attention_is_for_the_selected_day_only():
    h = new_horse()
    day = D(-2)
    json_ok(structured(TRAINER, "farrier", [{"horse_id": h["id"], "values": {"date": day, "activity": "Full set"}}]))
    a = json_ok(call(TRAINER, "GET", f"/api/dailies/attention?date={day}"))
    items = [i for c in a["categories"] for i in c["items"] if h["name"] in i["title"]]
    assert items and a["count"] >= 1
    nxt = json_ok(call(TRAINER, "GET", f"/api/dailies/attention?date={D(-1)}"))
    assert not [i for c in nxt["categories"] for i in c["items"] if h["name"] in i["title"]]
    op = items[0]["op_id"]
    json_ok(outcome(op, action="not_done", reason="AUDIT horse away"))
    a2 = json_ok(call(TRAINER, "GET", f"/api/dailies/attention?date={day}"))
    assert not [i for c in a2["categories"] for i in c["items"] if h["name"] in i["title"]]


def test_unconfirmed_medication_is_not_carried_forward_and_not_given_needs_a_reason():
    h = new_horse()
    json_ok(structured(TRAINER, "peptizole", [{"horse_id": h["id"], "start_date": D(-1), "last_date": D(-1)}]))
    from test_journeys import meds_rows
    assert not [r for r in meds_rows(today()) if r["horse"]["id"] == h["id"]]
    y = [r for r in meds_rows(D(-1)) if r["horse"]["id"] == h["id"]]
    assert y and y[0]["state"] == "not_confirmed"
    bad = call(STAFF, "POST", "/api/meds/confirm", json={"client_id": "AUDIT_ng_" + h["id"], "instruction_id": y[0]["instruction_id"], "date": D(-1), "status": "not_given"})
    assert bad.status_code == 422
    json_ok(call(STAFF, "POST", "/api/meds/confirm", json={"client_id": "AUDIT_ng2_" + h["id"], "instruction_id": y[0]["instruction_id"], "date": D(-1), "status": "not_given", "reason": "AUDIT refused"}))
    assert not any(j["horse"]["id"] == h["id"] for j in (accounts()[0].get("treatments") or {}).get("horses", []) if isinstance(j, dict) and j.get("horse"))
