"""T1 adversarial checks for phase 2 (iteration 42): suggestion visibility, intelligence settings, journey moves, tube pricing.
Runs only against the isolated audit server/DB: python -m pytest via audit_env.py test (append this file path)."""
import uuid

import pytest

from test_journeys import DB, D, accounts, call, cid, horse, structured, today

ADMIN = "demo_admin_demo"


def _member_ids(user):
    uid = DB.users.find_one({"id": user}) or DB.users.find_one({"user_id": user}) or {}
    return uid


def _trainer_uid():
    return call("demo_trainer", "GET", "/api/me").json().get("user_id") or call("demo_trainer", "GET", "/api/me").json().get("id")


# ---- intelligence settings / run
def test_put_unknown_provider_refused():
    r = call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": True, "provider": "openai_gpt"})
    assert r.status_code == 422, r.text
    r = call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "openai_gpt"})
    assert r.status_code == 422, r.text
    assert call(ADMIN, "GET", "/api/admin/intelligence").json()["settings"]["provider"] in ("none", "simulated")


def test_settings_out_of_range_and_non_admin_refused():
    for bad in ({"frequency_hours": 0}, {"settle_minutes": -1}, {"max_messages": 0}, {"daily_cap_usd": -1}, {"daily_cap_usd": 5, "monthly_cap_usd": 1}, {"max_output_tokens": 999999}):
        assert call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "none", **bad}).status_code == 422, bad
    assert call("demo_trainer", "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "none"}).status_code == 403
    assert call("demo_trainer", "POST", "/api/admin/intelligence/run").status_code == 403
    assert call("audit_driver", "GET", "/api/intelligence/suggestions").status_code == 403


def test_run_when_disabled_returns_disabled_and_writes_nothing():
    call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "none"})
    before = DB.intelligence_runs.count_documents({})
    assert call(ADMIN, "POST", "/api/admin/intelligence/run").json() == {"status": "disabled"}
    assert DB.intelligence_runs.count_documents({}) == before


# ---- suggestion visibility by chat membership
def test_suggestions_hidden_when_reviewer_not_member_of_source_chat():
    me = call("demo_trainer", "GET", "/api/me").json()
    uid = me.get("user_id") or me.get("id")
    mine = {m["channel_id"] for m in DB.memberships.find({"user_id": uid})}
    assert mine, "trainer has no memberships"
    other = f"AUDIT_chan_{uuid.uuid4().hex[:6]}"  # a chat the trainer is not in
    member_chan = next(iter(mine))
    tag = uuid.uuid4().hex[:8]
    docs = [{"fp": f"AUDIT_vis_{tag}", "category": "other", "summary": f"AUDIT visible {tag}", "channel_ids": [member_chan], "message_ids": ["x"], "status": "open", "created_at": "2026-12-22T00:00:00+00:00", "horse_id": None},
            {"fp": f"AUDIT_hid_{tag}", "category": "other", "summary": f"AUDIT hidden {tag}", "channel_ids": [other], "message_ids": ["y"], "status": "open", "created_at": "2026-12-22T00:00:00+00:00", "horse_id": None},
            {"fp": f"AUDIT_mix_{tag}", "category": "other", "summary": f"AUDIT mixed {tag}", "channel_ids": [member_chan, other], "message_ids": ["z"], "status": "open", "created_at": "2026-12-22T00:00:00+00:00", "horse_id": None}]
    DB.intelligence_suggestions.insert_many(docs)
    try:
        got = {s["summary"] for s in call("demo_trainer", "GET", "/api/intelligence/suggestions").json()}
        assert f"AUDIT visible {tag}" in got
        assert f"AUDIT hidden {tag}" not in got and f"AUDIT mixed {tag}" not in got
        # cannot review a hidden one either
        assert call("demo_trainer", "POST", f"/api/intelligence/suggestions/AUDIT_hid_{tag}/review", json={"action": "dismissed"}).status_code == 404
        assert call("demo_trainer", "POST", f"/api/intelligence/suggestions/AUDIT_vis_{tag}/review", json={"action": "bogus"}).status_code == 422
        assert DB.intelligence_suggestions.find_one({"fp": f"AUDIT_hid_{tag}"})["status"] == "open"
        # Ask 'uncaptured' must not leak the hidden one either
        a = call("demo_trainer", "POST", "/api/ask", json={"question": "Is there significant information in today's conversations that has not been captured?"}).json()
        assert not any(f"hidden {tag}" in ln or f"mixed {tag}" in ln for ln in a["lines"])
    finally:
        DB.intelligence_suggestions.delete_many({"fp": {"$in": [d["fp"] for d in docs]}})


# ---- transport journeys
def _declare_and_plan(course, hs):
    for h in hs:
        DB.hri_declarations.update_one({"key": f"{today()}|{course}|{h['name'].casefold()}"}, {"$set": {"date": today(), "racecourse": course, "race": "1", "off_time": "1:00PM",
                                       "race_name": "Fictional Race", "horse_name": h["name"], "horse_id": h["id"], "active": True, "fixture": "audit"}}, upsert=True)
    r = structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": course} for h in hs], channel="Racing")
    assert r.status_code == 200, r.text


def _trip(course, n=1):
    return next((t for t in call("audit_driver", "GET", f"/api/portal/transport?date={today()}").json()["trips"] if t["racecourse"] == course and t["journey"] == n), None)


def test_journey_move_blocked_when_weight_recorded_and_bad_inputs():
    a, b = horse("B", 11), horse("B", 12)
    course = f"AUDIT_Course_{uuid.uuid4().hex[:5]}"
    _declare_and_plan(course, [a, b])
    t = _trip(course)
    assert t and len(t["horses"]) == 2
    w = call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": course, "trip_id": t["id"], "kind": "horse", "id": b["id"], "weight_kg": 480})
    assert w.status_code == 200, w.text
    mv = call("audit_driver", "POST", "/api/portal/transport/journey", json={"date": today(), "racecourse": course, "horse_id": b["id"], "journey": 2})
    assert mv.status_code == 410, mv.text  # the lorry-number move is retired
    assert call("audit_driver", "POST", "/api/portal/transport/journey", json={"date": today(), "racecourse": course, "horse_id": a["id"], "journey": 4}).status_code == 410
    assert call("audit_driver", "POST", "/api/portal/transport/journey", json={"date": today(), "racecourse": "Nowhere", "horse_id": a["id"], "journey": 2}).status_code == 410
    assert call("audit_farrier", "POST", "/api/portal/transport/journey", json={"date": today(), "racecourse": course, "horse_id": a["id"], "journey": 2}).status_code == 403
    # weight alone: still no Accounts trip
    assert not [x for x in accounts()[0]["racing_transport"]["trips"] if x["racecourse"] == course]


def test_tick_with_trip_id_and_mismatched_racecourse():
    """trip_id identifies the lorry; a racecourse that does not match it should not be written into the trip state."""
    h = horse("B", 13)
    _declare_and_plan("Wexford", [h])
    t = _trip("Wexford")
    r = call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": "Galway", "trip_id": t["id"], "kind": "horse", "id": h["id"], "went": False})
    st = DB.transport_trips.find_one({"id": t["id"]}) or {}
    assert r.status_code in (404, 422) or st.get("racecourse") == "Wexford", (r.status_code, st.get("racecourse"))


# ---- tube pricing
def test_tubes_null_rejected_and_missing_tubes_has_no_amount():
    h = horse("B", 14)
    assert structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": D(-1), "last_date": D(1)}]).status_code == 200
    row = next(r for s in call("demo_trainer", "GET", f"/api/meds/day?date={today()}").json()["sections"] for r in s["rows"] if r["horse"]["id"] == h["id"])
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": row["instruction_id"], "date": today(), "status": "given"}
    assert call("demo_staff_a", "POST", "/api/meds/confirm", json={**body, "tubes": None}).status_code == 422
    assert call("demo_staff_a", "POST", "/api/meds/confirm", json={**body, "tubes": 3}).status_code == 422
    assert call("audit_clipper", "POST", "/api/meds/confirm", json={**body, "tubes": 2}).status_code == 403
    assert call("demo_staff_a", "POST", "/api/meds/confirm", json={**body, "tubes": 2}).status_code == 200
    it = next(x for hh in accounts()[0]["treatments"]["horses"] if hh["horse"]["id"] == h["id"] for x in hh["items"])
    assert it["qty"] == 2 and it["amount"] == 12.5 and it["unit_price"] == 6.25
    # a 'given' Peptizole administration with no tube count (e.g. older data) is listed but never priced
    p = horse("B", 15)
    aid = f"AUDIT_adm_{uuid.uuid4().hex[:6]}"
    DB.administrations.insert_one({"id": aid, "horse_id": p["id"], "medication": "peptizole", "status": "given", "local_date": today(), "administered_at": f"{today()}T08:00:00+00:00"})
    try:
        it = next(x for hh in accounts()[0]["treatments"]["horses"] if hh["horse"]["id"] == p["id"] for x in hh["items"])
        assert it["amount"] is None and it["note"] == "Tubes not recorded"
    finally:
        DB.administrations.delete_one({"id": aid})


def test_ask_refusals_for_portal_and_staff_roles():
    for u in ("audit_driver", "audit_clipper"):
        r = call(u, "POST", "/api/ask", json={"question": "What are today's charges?"})
        if r.status_code == 429:
            pytest.skip("Ask rate limit reached after the full suite")
        assert r.status_code == 403 or r.json().get("refused"), (u, r.text)
    r = call("demo_staff_a", "POST", "/api/ask", json={"question": "Is there significant information in today's conversations that has not been captured?"})
    assert r.status_code == 403 or r.json().get("refused") or not any("Reported in conversation" in ln for ln in r.json()["lines"]), r.text
