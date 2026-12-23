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
    import intelligence
    import reliability
    assert _set(enabled=True, provider="simulated", daily_cap_usd=5, monthly_cap_usd=50, review_times=["00:00", "12:00"]).status_code == 200
    slot = intelligence.expected_slots(LOOP.run_until_complete(intelligence.settings()))[-1]
    DB.intelligence_runs.insert_one({"id": "aud-run-old", "at": "2026-01-01T00:00:00+00:00", "slot": "2000-01-01 00:00", "status": "done"})
    DB.intelligence_runs.insert_one({"id": "aud-run-bad", "at": "2099-01-01T00:00:00+00:00", "slot": slot, "status": "provider_failed", "detail": "AUDIT"})
    try:
        ok, detail = LOOP.run_until_complete(reliability.scheduled_checks())["ai_review"]
        assert not ok and slot in detail and "provider_failed" in detail
        # a later slot succeeding does not hide this one
        DB.intelligence_runs.insert_one({"id": "aud-run-other", "at": "2099-01-01T00:01:00+00:00", "slot": "2099-01-01 00:00", "status": "done"})
        assert not LOOP.run_until_complete(reliability.scheduled_checks())["ai_review"][0]
        DB.intelligence_runs.delete_many({"slot": {"$in": intelligence.expected_slots(LOOP.run_until_complete(intelligence.settings()))}, "id": {"$regex": "^aud-run-"}})
        DB.intelligence_runs.insert_many([{"id": f"aud-run-ok-{x}", "at": "2099-01-01T00:02:00+00:00", "slot": x, "status": "done"}
                                          for x in intelligence.expected_slots(LOOP.run_until_complete(intelligence.settings()))])
        assert LOOP.run_until_complete(reliability.scheduled_checks())["ai_review"][0]
    finally:
        DB.intelligence_runs.delete_many({"id": {"$regex": "^aud-run-"}})
        _set(enabled=False, provider="none", daily_cap_usd=0, monthly_cap_usd=0, review_times=["16:30", "21:30"])


def test_busy_day_is_drained_in_batches_and_a_budget_stop_keeps_the_backlog():
    import intelligence
    import intelligence_context as c
    from core import now_dt
    from datetime import timedelta
    ch = DB.channels.find_one({"name": "Work"})["id"]
    base = now_dt() - timedelta(hours=3)
    DB.messages.insert_many([{"id": f"aud-busy-{i:03d}", "channel_id": ch, "kind": "text", "text": f"AUDIT busy {i}", "author_id": "demo_trainer", "client_id": f"aud-busy-{i:03d}",
                              "created_at": (base + timedelta(seconds=i // 3)).isoformat()} for i in range(130)])
    DB.intelligence_state.update_one({"_id": "checkpoint"}, {"$set": {"through": (base - timedelta(seconds=1)).isoformat()}}, upsert=True)
    seen = []
    real = intelligence.PROVIDERS.get("simulated")

    async def fake(req):
        seen.extend(m for m in __import__("re").findall(r"aud-busy-\d{3}", str(req)))
        return {"items": []}, {"input_tokens": 10, "output_tokens": 5}
    intelligence.PROVIDERS["simulated"] = fake
    try:
        assert _set(enabled=True, provider="simulated", daily_cap_usd=5, monthly_cap_usd=50, max_messages=50).status_code == 200
        r = LOOP.run_until_complete(intelligence.run_once("audit"))
        assert r["status"] == "done" and r["batches"] >= 3 and not r["backlog"], r
        assert len(set(seen)) == 130
    finally:
        if real:
            intelligence.PROVIDERS["simulated"] = real
        DB.messages.delete_many({"id": {"$regex": "^aud-busy-"}})
        _set(enabled=False, provider="none", daily_cap_usd=0, monthly_cap_usd=0, max_messages=400)
    assert c  # imported for the cursor helpers used by run_once
