"""Reliability monitoring (2026-12-28): restore check stays inside the app's own database, production-only emails naming the
environment, one email per new problem, one daily reminder, one recovery email, related failures not doubled, one sender.
Fictional audit DB only."""
import uuid

import pytest

from test_audit_findings import LOOP
from test_journeys import DB
import core

assert DB.name.endswith("_audit") and core.db.name.endswith("_audit")


@pytest.fixture
def mon(monkeypatch):
    import emailer
    import reliability
    sent = []

    async def fake_send(to, subject, html, idempotency_key=None, **kw):
        sent.append({"to": to, "subject": subject, "html": html})
    monkeypatch.setattr(emailer, "send_email", fake_send)
    monkeypatch.setenv("RELIABILITY_ALERT_EMAIL", "audit-admin@example.com")
    monkeypatch.setattr(reliability, "EMAILS_ON", True)
    monkeypatch.setattr(reliability, "ENV_LABEL", "Production")
    monkeypatch.setattr(reliability, "DIGEST_HOUR", 25)  # no daily reminder unless a test asks for one

    async def no_repair():
        return {}
    monkeypatch.setattr(reliability, "repair", no_repair)
    state = {"backup": (True, "ok")}
    severe = {}

    async def fake_checks():
        reliability.SEVERE.update(severe)
        return dict(state)
    monkeypatch.setattr(reliability, "checks", fake_checks)
    monkeypatch.setattr(reliability, "EMAIL_RULES", {k: (g, 0) for k, (g, _) in reliability.EMAIL_RULES.items()})  # no retry wait unless a test sets one
    DB.reliability_alerts.delete_many({}); DB.monitor_lease.delete_many({})
    reliability._severe_for_test = severe
    yield reliability, state, sent
    DB.reliability_alerts.delete_many({}); DB.monitor_lease.delete_many({})


def run(rel, n=1):
    for _ in range(n):
        LOOP.run_until_complete(rel.tick(force=True))  # the audit server's own monitor may hold the lease; the lease itself is tested below


def test_one_email_for_a_critical_problem_and_no_recovery_email(mon):
    rel, state, sent = mon
    state["backup"] = (False, "AUDIT restore check refused")
    run(rel)
    assert not sent, "a single failed check is not yet a problem (blip)"
    run(rel)
    assert len(sent) == 1 and sent[0]["subject"].startswith("[Production]") and "Critical problem" in sent[0]["subject"] and "backups" in sent[0]["subject"].lower()
    assert "Environment: Production" in sent[0]["html"] and "AUDIT restore check refused" in sent[0]["html"]
    run(rel, 10)
    assert len(sent) == 1, "no repeats while it stays unresolved"
    state["backup"] = (True, "Last good backup now")
    run(rel, 6)
    assert len(sent) == 1 and DB.reliability_alerts.find_one({"key": "backup"})["status"] == "resolved", "fixed: logged in Admin Health, no recovery email"


def test_retries_get_their_time_before_any_email(mon):
    rel, state, sent = mon
    rel.EMAIL_RULES["wheniwork"] = ("When I Work synchronisation", 60)
    state["wheniwork"] = (False, "AUDIT When I Work timed out")
    run(rel, 5)
    assert not sent, "an hour for automatic retries first"
    DB.reliability_alerts.update_one({"key": "wheniwork"}, {"$set": {"failing_since": "2026-01-01T00:00:00+00:00"}})
    run(rel)
    assert len(sent) == 1 and "When I Work" in sent[0]["subject"]


def test_routine_warnings_never_email(mon):
    rel, state, sent = mon
    for k in ("notifications", "yard_clock", "monitor"):
        state[k] = (False, f"AUDIT {k}")
    run(rel, 6)
    assert not sent and DB.reliability_alerts.count_documents({"status": "open"}) == 3, "shown in Admin Health only"


def test_related_failures_share_one_email(mon):
    rel, state, sent = mon
    state["hri_horse_sync"] = (False, "AUDIT HRI login refused")
    run(rel, 2)
    state["hri_results"] = (False, "AUDIT HRI results overdue")
    run(rel, 4)
    assert len(sent) == 1 and "HRI synchronisation" in sent[0]["subject"]


def test_intelligence_emails_only_when_both_daily_reviews_failed(mon):
    rel, state, sent = mon
    state["ai_review"] = (False, "Review not completed for 16:30")
    run(rel, 4)
    assert not sent, "one missed review is retried and shown in Admin Health"
    rel._severe_for_test["ai_review"] = True
    state["ai_review"] = (False, "Review not completed for 16:30, 21:30")
    run(rel)
    assert len(sent) == 1 and "Intelligence" in sent[0]["subject"]


def test_daily_reminder_at_most_once(mon):
    rel, state, sent = mon
    state["backup"] = (False, "AUDIT still failing")
    state["notifications"] = (False, "AUDIT routine")
    run(rel, 2)
    DB.reliability_alerts.update_one({"key": "backup"}, {"$set": {"failing_since": "2026-12-01T00:00:00+00:00", "emailed_at": "2026-12-01T00:00:00+00:00"}})
    rel.DIGEST_HOUR = 0
    run(rel, 5)
    daily = [s for s in sent if "Daily reminder" in s["subject"]]
    assert len(daily) == 1 and "since 2026-12-01" in daily[0]["html"] and "AUDIT routine" not in daily[0]["html"]


def test_normal_day_sends_nothing(mon):
    rel, state, sent = mon
    state.update({k: (True, "ok") for k in rel.LABELS})
    rel.DIGEST_HOUR = 0
    run(rel, 10)
    assert not sent


def test_preview_never_emails(mon):
    rel, state, sent = mon
    rel.EMAILS_ON = False
    state["backup"] = (False, "AUDIT preview failure")
    run(rel, 3)
    assert not sent and DB.reliability_alerts.find_one({"key": "backup"})["status"] == "open", "still shown on the health screen"
    assert DB.system_events.find_one({"type": "alert.email_suppressed"})


def test_only_one_monitor_sends(mon):
    rel, state, sent = mon
    DB.monitor_lease.insert_one({"_id": "reliability", "holder": "other-pod/1", "until": "2999-01-01T00:00:00+00:00"})
    state["backup"] = (False, "AUDIT")
    for _ in range(3):
        LOOP.run_until_complete(rel.tick())
    assert not sent and not DB.reliability_alerts.find_one({"key": "backup"}), "the other process is the monitor"


def test_failed_backup_is_not_also_a_failed_scheduled_job():
    import reliability
    DB.clock_state.update_one({"_id": "tick"}, {"$set": {"at": reliability.now_iso()}}, upsert=True)
    rid = f"clock:backup:aud-{uuid.uuid4()}"
    DB.cron_runs.insert_one({"run_id": rid, "kind": "backup", "at": reliability.now_iso(), "status": "failed", "error": "AUDIT code 13"})
    try:
        out = LOOP.run_until_complete(reliability.scheduled_checks())
        assert out["backup"][0] is False and out["yard_clock"][0] is True
    finally:
        DB.cron_runs.delete_one({"run_id": rid})


def test_restore_check_stays_inside_the_apps_own_database():
    import security
    before = set(security._sync.list_database_names())
    raw, counts = security._dump(DB.name)
    got = security._restore_check(raw, DB.name)
    assert got["horses"] == counts["horses"]
    assert set(security._sync.list_database_names()) - before == set(), "no new database is created"
    assert DB[security.RESTORE_HOLD].count_documents({}) == 0, "holding copy emptied"
    assert security.RESTORE_HOLD not in security._dump(DB.name)[1], "never part of a backup"


def test_queued_readings_already_covered_by_the_review_are_closed(monkeypatch):
    import intelligence
    import reliability

    async def on():
        return {"enabled": True}
    monkeypatch.setattr(intelligence, "settings", on)
    jid, late = f"aud-{uuid.uuid4()}", f"aud-{uuid.uuid4()}"
    DB.intelligence_state.update_one({"_id": "checkpoint"}, {"$set": {"through": "2026-12-27T21:00:00+00:00"}}, upsert=True)
    for i, at in ((jid, "2026-12-23T22:21:40+00:00"), (late, "2999-01-01T00:00:00+00:00")):
        DB.processing_jobs.insert_one({"id": i, "key": i, "message_id": f"m-{i}", "status": "queued", "msg_at": at, "run_at": "2026-12-23T22:21:40+00:00", "attempts": 0})
    try:
        assert LOOP.run_until_complete(reliability._superseded_jobs()) == 1
        assert DB.processing_jobs.find_one({"id": jid})["status"] == "done" and DB.processing_jobs.find_one({"id": late})["status"] == "queued"
        assert LOOP.run_until_complete(reliability.checks())["message_processing"][0], "not a problem while the review is the active reader"
    finally:
        DB.processing_jobs.delete_many({"id": {"$in": [jid, late]}}); DB.intelligence_state.delete_one({"_id": "checkpoint"})
