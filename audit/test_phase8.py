"""Phase 8 (2026-12-23): supervised AI review activation. Fictional audit DB, simulated provider only (nothing is sent anywhere)."""
from test_audit_findings import LOOP
from test_journeys import BASE, DB, HTTP, call, horse, today

ADMIN = "demo_admin_demo"


def _set(**kw):
    s = call(ADMIN, "GET", "/api/admin/intelligence").json()["settings"]
    return call(ADMIN, "PUT", "/api/admin/intelligence", json={**{k: s[k] for k in ("enabled", "provider", "frequency_hours", "settle_minutes", "lookback_hours", "max_messages",
                                                                                   "model", "max_output_tokens", "price_in_per_mtok", "price_out_per_mtok", "daily_cap_usd",
                                                                                   "monthly_cap_usd", "review_times")}, **kw})


def test_defaults_follow_the_owner_approval_only_when_the_flag_and_key_exist(monkeypatch):
    import intelligence
    DB.config.delete_many({"key": "intelligence"})
    monkeypatch.delenv("INTELLIGENCE_PAID_AI_APPROVED", raising=False)
    assert LOOP.run_until_complete(intelligence.settings())["enabled"] is False
    monkeypatch.setenv("INTELLIGENCE_PAID_AI_APPROVED", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "audit-placeholder")
    s = LOOP.run_until_complete(intelligence.settings())
    assert (s["enabled"], s["provider"], s["model"], s["daily_cap_usd"], s["monthly_cap_usd"], s["review_times"]) == (True, "anthropic", "claude-sonnet-5-6", 5.0, 50.0, ["16:30", "21:30"])


def test_paid_review_cannot_be_switched_on_without_both_spending_limits():
    r = _set(enabled=True, provider="anthropic", daily_cap_usd=0, monthly_cap_usd=50)
    assert r.status_code == 422
    assert _set(enabled=True, provider="anthropic", daily_cap_usd=6, monthly_cap_usd=5).status_code == 422
    assert _set(review_times=["25:00"]).status_code == 422


def test_scheduled_review_endpoint_refuses_without_the_secret():
    for h in ({}, {"Authorization": "Bearer "}, {"Authorization": "Bearer wrong"}):
        assert HTTP.post(BASE + "/api/cron/intelligence-review", headers=h, timeout=30).status_code == 401


def test_review_is_due_once_after_each_dublin_time():
    import intelligence
    from core import TZ, now_dt
    loc = now_dt().astimezone(TZ)
    past = (loc.replace(second=0, microsecond=0) - __import__("datetime").timedelta(minutes=5)).strftime("%H:%M")
    s = {"review_times": [past]}
    if loc.strftime("%H:%M") < "00:06":
        return  # just after midnight the slot is still yesterday's
    assert intelligence._review_due(s, None)
    assert not intelligence._review_due(s, now_dt().isoformat())


def test_medication_records_without_a_scheduled_date_do_not_break_the_review():
    import intelligence
    h = horse("D", 33)
    DB.administrations.insert_one({"id": "aud-adm-nodate", "horse_id": h["id"], "status": "given", "product": "Peptizole", "local_date": today(),
                                   "due_at": f"{today()}T08:00:00+00:00", "created_at": f"{today()}T08:00:00+00:00"})
    try:
        scope = LOOP.run_until_complete(__import__("intelligence_context").restricted_scope())
        recs = LOOP.run_until_complete(intelligence.records_for([h["id"]], scope))
        assert any(r["ref"] == ("administrations", "aud-adm-nodate") and r["from"] == today() for r in recs)
    finally:
        DB.administrations.delete_one({"id": "aud-adm-nodate"})


def test_finding_card_carries_the_words_it_rests_on():
    ch = DB.channels.find_one({"name": "Work"})["id"]
    DB.messages.insert_one({"id": "aud-ev-1", "channel_id": ch, "text": "AUDIT vet scoped her, report to follow", "author_id": "demo_trainer", "author_name": "Henry",
                            "created_at": f"{today()}T09:00:00+00:00", "client_id": "aud-ev-1", "kind": "text"})
    DB.intelligence_suggestions.insert_one({"fp": "aud-fp-ev", "status": "open", "day": today(), "message_ids": ["aud-ev-1"], "channel_ids": [ch], "summary": "AUDIT",
                                            "category": "veterinary", "concern": "missing_result", "created_at": f"{today()}T09:30:00+00:00"})
    try:
        rows = call("demo_trainer", "GET", f"/api/intelligence/suggestions?date={today()}").json()
        ev = next(r for r in rows if r["fp"] == "aud-fp-ev")["evidence"]
        assert ev == [{"text": "AUDIT vet scoped her, report to follow", "by": "Henry", "at": f"{today()}T09:00:00+00:00"}]
        assert call("demo_staff_a", "GET", f"/api/intelligence/suggestions?date={today()}").status_code == 403  # yard staff never see findings
    finally:
        DB.messages.delete_one({"id": "aud-ev-1"})
        DB.intelligence_suggestions.delete_one({"fp": "aud-fp-ev"})


def test_a_failed_review_raises_the_health_alert_and_recovers():
    import reliability
    assert _set(enabled=True, provider="simulated", daily_cap_usd=5, monthly_cap_usd=50).status_code == 200
    DB.intelligence_runs.insert_one({"id": "aud-run-ok", "at": "2026-12-23T16:30:00+00:00", "status": "done"})
    DB.intelligence_runs.insert_one({"id": "aud-run-bad", "at": "2099-01-01T00:00:00+00:00", "status": "provider_failed", "detail": "AUDIT"})
    try:
        ok, detail = LOOP.run_until_complete(reliability.scheduled_checks())["ai_review"]
        assert not ok and "provider_failed" in detail
        DB.intelligence_runs.delete_one({"id": "aud-run-bad"})
        DB.intelligence_runs.insert_one({"id": "aud-run-new", "at": "2099-01-01T00:00:00+00:00", "status": "done"})
        assert LOOP.run_until_complete(reliability.scheduled_checks())["ai_review"][0]
    finally:
        DB.intelligence_runs.delete_many({"id": {"$regex": "^aud-run-"}})
        _set(enabled=False, provider="none", daily_cap_usd=0, monthly_cap_usd=0)
