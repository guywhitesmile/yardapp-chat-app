"""Phase 7 (2026-12-23): regression tests for the independent audit's release-blocking findings. Fictional audit DB only."""
import pytest

from test_journeys import DB, call, horse, structured, today
from test_phase4 import VET
from test_phase6 import _vals

RESULT_REQUIRED = ["Stomach scope", "Bloods", "X-ray", "Tracheal wash", "Xray back", "Xray + treat back", "Scope"]


_OLD = {}


def _fresh(h):
    """Fixture horses are shared with earlier tests: only plans made from here on are looked at."""
    _OLD[h["id"]] = {p["id"] for p in DB.plans.find({"horse_id": h["id"]}, {"id": 1})}
    DB.plans.update_many({"horse_id": h["id"], "status": "planned"}, {"$set": {"status": "cancelled", "_audit_closed": True}})
    return h


def _plans(h):
    return {p["text"].split(" · ")[0]: p["status"] for p in DB.plans.find({"horse_id": h["id"], "withdrawn": {"$ne": True}}) if p["id"] not in _OLD.get(h["id"], set())}


def _vet(h, proc, status="Requested", **extra):
    return structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "values": {"procedure": proc, "status": status, "date": today(), **extra}}])


def test_completing_bloods_never_closes_the_xray_request():
    h = _fresh(horse("D", 30))
    assert _vet(h, "Bloods").status_code == 200 and _vet(h, "X-ray").status_code == 200
    assert _vet(h, "Bloods", "Completed", details="AUDIT bloods normal").status_code == 200
    p = _plans(h)
    assert p["Bloods"] == "reported_completed" and p["X-ray"] == "planned"


def test_farrier_and_clipping_close_only_the_same_service():
    h = _fresh(horse("D", 31))
    for act in ("Front shoes", "Replace shoe"):
        assert structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": act, "date": today()}}]).status_code == 200
    assert structured("demo_trainer", "farrier", [{"horse_id": h["id"], "values": {"activity": "Replace shoe", "status": "Completed", "date": today()}}]).status_code == 200
    p = _plans(h)
    assert p["Replace shoe"] == "reported_completed" and p["Front shoes"] == "planned"
    c = _fresh(horse("D", 32))
    for clip in ("Full", "Trace"):
        assert structured("demo_trainer", "clipping", [{"horse_id": c["id"], "values": {"clip": clip, "date": today()}}]).status_code == 200
    assert structured("demo_trainer", "clipping", [{"horse_id": c["id"], "values": {"clip": "Trace", "status": "Cancelled", "date": today()}}]).status_code == 200
    p = _plans(c)
    assert p["Trace clip"] == "cancelled" and p["Full clip"] == "planned"


def test_two_identical_open_requests_are_never_guessed():
    h = _fresh(horse("D", 33))
    assert _vet(h, "Bloods").status_code == 200
    DB.plans.insert_one({**{k: v for k, v in DB.plans.find_one({"horse_id": h["id"], "status": "planned"}, {"_id": 0}).items()}, "id": "audit-dup-bloods", "source": {"message_id": "audit-x", "item_idx": 0}})
    r = _vet(h, "Bloods", "Completed", details="AUDIT result")
    assert r.status_code == 409 and "2 open Bloods" in r.text
    assert set(_plans(h).values()) == {"planned"}


@pytest.mark.parametrize("proc", RESULT_REQUIRED[1:])
def test_result_required_procedure_cannot_be_completed_from_chat_without_findings(proc):
    h = _fresh(horse("D", 34))
    r = _vet(h, proc, "Completed")
    assert r.status_code == 422 and "needs its findings" in r.text
    ok = _vet(h, proc, "Completed", details="AUDIT findings recorded")
    assert ok.status_code == 200 and _vals(ok)["status"] == "Completed"


def test_stomach_scope_result_pending_keeps_the_request_open():
    h = _fresh(horse("D", 35))
    assert structured("demo_trainer", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Request scope", "date": today()}}]).status_code == 200
    assert structured("demo_trainer", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Record result", "result": "Result pending", "date": today()}}]).status_code == 200
    assert list(_plans(h).values()) == ["planned"]
    from test_phase4 import _row
    assert not _row("vet", VET, h).get("done")  # still waiting in the vet portal
    assert structured("demo_trainer", "stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Record result", "result": "No ulcers", "date": today()}}]).status_code == 200
    assert list(_plans(h).values()) == ["reported_completed"]


@pytest.mark.parametrize("status", ["departed", "archived"])
def test_inactive_horses_get_no_new_work_but_keep_history(status):
    h = _fresh(horse("D", 36))
    assert _vet(h, "Bloods").status_code == 200
    DB.horses.update_one({"id": h["id"]}, {"$set": {"status": status}})
    try:
        r = _vet(h, "X-ray")
        assert r.status_code == 422 and "no longer in the yard" in r.text
        assert call("demo_trainer", "POST", "/api/measurements", json={"horse_id": h["id"], "type": "temperature", "value": "38.0", "unit": "C"}).status_code == 422
        assert call("demo_trainer", "GET", f"/api/horses/{h['id']}").status_code == 200  # history still readable
    finally:
        DB.horses.update_one({"id": h["id"]}, {"$set": {"status": "active"}})


def test_shared_wifi_59_people_are_not_rate_limited():
    import concurrent.futures as cf
    import uuid
    from test_journeys import HTTP, BASE, cid
    users = [u["user_id"] for u in DB.users.find({"user_id": {"$regex": "^(demo_|audit_)"}, "role": {"$ne": "pending"}}, {"user_id": 1}).limit(59)]
    ip = {"X-Forwarded-For": "10.99.0.1"}  # one yard Wi-Fi address for everyone
    get = lambda u: HTTP.get(BASE + "/api/channels", headers={"X-Audit-User": u, **ip}, timeout=60).status_code  # noqa: E731
    calls = [u for u in users for _ in range(15)]  # 885 refreshes, as in the independent test
    with cf.ThreadPoolExecutor(32) as ex:
        codes = list(ex.map(get, calls))
    sent = HTTP.post(BASE + f"/api/channels/{cid()}/messages", headers={"X-Audit-User": "demo_trainer", **ip},
                     json={"text": "AUDIT under load", "client_id": f"aud-load-{uuid.uuid4()}"}, timeout=60).status_code
    assert codes.count(429) == 0, f"{codes.count(429)} of {len(codes)} refused"
    assert sent == 200


def test_work_reported_done_in_chats_reaches_accounts_once():
    from test_journeys import accounts
    h = _fresh(horse("D", 37))
    assert _vet(h, "Bloods").status_code == 200
    assert _vet(h, "Bloods", "Completed", details="AUDIT acct bloods").status_code == 200
    sec, _ = accounts()
    rows = [r for r in sec["veterinary"]["jobs"] if h["id"] in r["horse_ids"]]
    assert len(rows) == 1 and rows[0]["amount"] is None and rows[0]["chargeability"] == "rule_to_agree"  # no invented price
    assert rows[0]["result"] == "AUDIT acct bloods" and rows[0]["source"]["via"] == "chats"
    c = _fresh(horse("D", 38))
    assert structured("demo_trainer", "farrier", [{"horse_id": c["id"], "values": {"activity": "Trim", "status": "Completed", "date": today()}}]).status_code == 200
    sec, _ = accounts()
    assert not any(c["id"] in (r.get("horse_ids") or []) for s in sec.values() for r in (s.get("jobs") or []))  # farrier is never charged
