"""Phase 10 (2026-12-23): post-audit corrections. Transport and amendment notifications, held reminders re-checked per recipient,
roster-aware medication reminders, stable history cursor. Fictional audit DB only."""
import copy
import uuid

import pytest

from test_audit_findings import LOOP
from test_journeys import BASE, DB, HTTP, call, today
from test_independent_portal_matrix import new_horse, post, rows, tick, json_ok, TRAINER


@pytest.fixture
def notifying(monkeypatch):
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    yield


def test_new_custom_trip_tells_the_other_drivers_once(notifying):
    import portals  # run in-process: the audit server keeps notifications off, the `notifying` fixture turns them on here
    from test_t60_two_drivers import second_driver
    second_driver()  # at least two drivers, so "the other drivers" is never an empty set
    h = new_horse()
    drivers = [u["user_id"] for u in DB.users.find({"$or": [{"role": "driver"}, {"extra_roles": "driver"}], "active": {"$ne": False}}).sort("user_id", 1)]
    assert drivers
    cid = "AUDIT_trip_" + uuid.uuid4().hex[:8]
    body = portals.CustomTripIn(date=today(), destination="AUDIT Fethard clinic", horse_ids=[h["id"]], staff_ids=[], client_id=cid)
    me = DB.users.find_one({"user_id": drivers[0]}, {"_id": 0})
    LOOP.run_until_complete(portals.custom_trip(body, me))
    LOOP.run_until_complete(portals.custom_trip(body, me))  # a resend is the same trip
    got = list(DB.notifications.find({"dedupe_key": {"$regex": f"^trip:custom\\|{cid}"}}))
    assert {n["user_id"] for n in got} == set(drivers) - {drivers[0]}
    assert all(h["name"] in n["body"] and n["link"].startswith("/portal/transport?date=") for n in got)


def test_a_held_reminder_is_not_sent_to_a_removed_person():
    import notify_ops
    uid = "AUDIT_gone_" + uuid.uuid4().hex[:6]
    DB.users.insert_one({"user_id": uid, "name": "AUDIT Gone", "role": "farrier", "active": False})
    try:
        n = {"kind": "work", "user_id": uid, "dedupe_key": f"req:x:farriery:requested:{today()}:{uid}"}
        assert not LOOP.run_until_complete(notify_ops.still_relevant(n))
    finally:
        DB.users.delete_one({"user_id": uid})


def test_roster_only_skips_linked_people_who_are_not_on_shift(monkeypatch):
    import notify_ops
    day = "2099-01-05"
    on, off, unlinked = "AUDIT_on", "AUDIT_off", "AUDIT_unlinked"
    DB.users.insert_many([{"user_id": u, "name": u, "role": "yard_staff"} for u in (on, off, unlinked)])
    DB.staff_directory.insert_many([{"id": f"wiw:{u}", "source": "wheniwork", "user_id": u, "active": True} for u in (on, off)])
    DB.wiw_shifts.insert_one({"date": day, "user_id": on, "synced_at": "2099-01-05T05:30:00+00:00"})
    try:
        o = {"work": {}, "pending": {}, "transport": [], "meds": [{"horse": {"name": "AUDIT horse"}}]}
        lines = LOOP.run_until_complete(notify_ops.reminder_lines(day, o))
        assert on in lines and unlinked in lines and off not in lines
        DB.wiw_shifts.delete_many({"date": day})
        assert off in LOOP.run_until_complete(notify_ops.reminder_lines(day, o))  # no roster read: nobody assumed absent
    finally:
        DB.users.delete_many({"user_id": {"$in": [on, off, unlinked]}})
        DB.staff_directory.delete_many({"id": {"$in": [f"wiw:{on}", f"wiw:{off}"]}})
        DB.wiw_shifts.delete_many({"date": day})


def test_history_cursor_reaches_every_record_exactly_once():
    h = new_horse()
    post("farrier", h, {"activity": "Full set"})
    r, = rows("farrier", "audit_farrier", h["id"])
    json_ok(tick("farrier", "audit_farrier", r, notes="AUDIT source"))
    t = DB.operations.find_one({"id": r["op_id"]})
    docs = []
    for i in range(450):
        x = copy.deepcopy(t)
        x.pop("_id", None)
        d = "2025-03-01" if i < 300 else f"2024-0{1 + i % 9}-1{i % 9}"
        x.update(id=f"history_{i:04d}_{uuid.uuid4().hex[:6]}", occurred_date=d, day_keys=[d], title=f"AUDIT h {i}")
        docs.append(x)
    DB.operations.insert_many(docs)
    seen, cur = [], None
    for _ in range(10):
        page = json_ok(call(TRAINER, "GET", f"/api/operations?horse_id={h['id']}" + (f"&cursor={cur}" if cur else "")))
        seen += [x["id"] for x in page]
        if len(page) < 200:
            break
        cur = f"{page[-1]['occurred_date']}|{page[-1]['id']}"
    assert len(seen) == len(set(seen)) and {d["id"] for d in docs} <= set(seen)


def test_summary_lists_results_awaited_separately(monkeypatch):
    import notify_ops
    parts = notify_ops.summary_parts({"work": {"farriery": [{}]}, "pending": {"vet": [{}, {}]}, "meds": [], "transport": []}, 0)
    assert "1 farrier open" in parts and any("2 vet results awaited (work done)" == p for p in parts)


def test_yard_clock_runs_each_dublin_job_once_in_its_window():
    import notify_ops
    from datetime import datetime
    from core import TZ
    at = lambda hm: datetime.fromisoformat(f"2099-06-01T{hm}:00").replace(tzinfo=TZ)
    assert [k for k, _ in notify_ops.due_jobs(at("03:15"))] == ["backup"]
    assert [k for k, _ in notify_ops.due_jobs(at("16:44"))] == ["reminders", "hri_decs_16", "ai_review"]
    assert [k for k, _ in notify_ops.due_jobs(at("17:31"))] == ["reminders", "hri_decs_16", "ai_review", "henry_summary"]
    assert [k for k, _ in notify_ops.due_jobs(at("21:45"))] == ["ai_review_final"]
    assert [k for k, _ in notify_ops.due_jobs(at("10:15"))] == ["hri_decs_10"]  # HRI declarations, published 10:00 two days before racing
    assert [k for k, _ in notify_ops.due_jobs(at("13:00"))] == ["hri_decs_13"]
    assert notify_ops.due_jobs(at("09:30")) == [] and notify_ops.due_jobs(at("15:30")) == []  # never hours late
    assert HTTP.post(BASE + "/api/cron/yard-clock", headers={"Authorization": "Bearer wrong"}, timeout=30).status_code == 401

