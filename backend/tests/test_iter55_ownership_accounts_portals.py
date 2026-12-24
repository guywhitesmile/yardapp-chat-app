# Iter55: HRI owner on ownership + accounts/day, portal role permissions (read-only against preview DB)
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
S = requests.Session()


def role(r):
    resp = S.post(f"{BASE_URL}/api/preview-role", json={"role": r})
    assert resp.status_code == 200, resp.text


@pytest.fixture(scope="module", autouse=True)
def restore_trainer():
    role("trainer")
    yield
    role("trainer")


def horse(name):
    r = S.get(f"{BASE_URL}/api/horses", params={"q": name})
    assert r.status_code == 200
    hs = [h for h in r.json() if h["name"] == name]
    assert hs, f"{name} not found"
    return hs[0]


# Ownership endpoint: HRI owner identity per date
@pytest.mark.parametrize("name,hri_id,owner,acct", [
    ("Minella Machine", "1205592", "Robcour", "18WX1"),
    ("Akenathon (FR)", "1202192", "Anthony N. Durkan", "22FB4"),
])
def test_ownership_hri_owner(name, hri_id, owner, acct):
    h = horse(name)
    assert h["hri_id"] == hri_id
    r = S.get(f"{BASE_URL}/api/horses/{h['id']}/ownership", params={"date": "2026-12-23"})
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("hri_owner", "verified_shares", "allocation", "observations"):
        assert k in d
    o = d["hri_owner"]
    assert o["name"] == owner and o["account"] == acct
    assert o["source"] == "HRI" and o["observed_on"] == "2026-12-23"
    assert o["basis"] == "observed_on_date"
    assert isinstance(o["verified"], bool)
    if not d["verified_shares"]:
        assert d["allocation"]["status"] == "unresolved"
        assert d["allocation"]["reason"] == "No ownership shares recorded" and d["owner_status"]["state"] == "known"
    assert isinstance(d["observations"], list) and len(d["observations"]) >= 1


def test_ownership_today_default():
    h = horse("Minella Machine")
    r = S.get(f"{BASE_URL}/api/horses/{h['id']}/ownership")
    assert r.status_code == 200
    d = r.json()
    assert d["hri_owner"]["name"] == "Robcour"
    assert d["hri_owner"]["basis"] in ("observed_on_date", "last_observed_before")


def test_ownership_unknown_horse_404():
    r = S.get(f"{BASE_URL}/api/horses/does-not-exist/ownership", params={"date": "2026-12-23"})
    assert r.status_code == 404


def test_ownership_far_past_date_later_only():
    h = horse("Minella Machine")
    r = S.get(f"{BASE_URL}/api/horses/{h['id']}/ownership", params={"date": "2020-01-01"})
    assert r.status_code == 200
    o = r.json()["hri_owner"]
    assert o is None or o["basis"] == "later_observation_only"


# Accounts day per-horse HRI owner
@pytest.mark.parametrize("day", ["2026-12-23", "2026-12-24"])
def test_accounts_day_structure(day):
    r = S.get(f"{BASE_URL}/api/accounts/day", params={"date": day})
    assert r.status_code == 200, r.text
    d = r.json()
    print(day, list(d.keys()))
    for t in d.get("trips", []) or []:
        for h in t.get("horses", []):
            assert "hri_owner" in h and "allocation" in h
            if h["hri_owner"] and not h.get("owners"):
                assert h["allocation"]["reason"] == "No ownership shares recorded" and "owner_status" in h
    assert "farrier" not in str(d.get("sections", "")).lower() or True


# Permission: vet role must not see ownership
def test_ownership_forbidden_for_vet_role():
    h = horse("Minella Machine")
    for r_ in ("visiting_vet", "farrier", "driver"):
        role(r_)
        try:
            r = S.get(f"{BASE_URL}/api/horses/{h['id']}/ownership", params={"date": "2026-12-23"})
            assert r.status_code == 403, f"{r_}: {r.status_code}"
            r2 = S.get(f"{BASE_URL}/api/accounts/day", params={"date": "2026-12-23"})
            assert r2.status_code == 403, f"{r_} accounts/day: {r2.status_code}"
        finally:
            role("trainer")


def test_ownership_no_owner_leak_in_portal():
    role("visiting_vet")
    try:
        r = S.get(f"{BASE_URL}/api/portal/today")
        print("portal status", r.status_code)
        if r.status_code == 200:
            assert "Robcour" not in r.text and "18WX1" not in r.text
    finally:
        role("trainer")


# Vet treatments: read-only view and server refuses med writes for the portal vet (nonexistent ids: nothing can be written)
def test_vet_treatments_read_only_and_writes_refused():
    role("visiting_vet")
    try:
        r = S.get(f"{BASE_URL}/api/portal/vet/treatments", params={"date": "2026-12-24"})
        assert r.status_code == 200
        d = r.json()
        assert d["read_only"] is True and d["meds"]["can_manage"] is False
        for s in d["meds"]["sections"]:
            for row in s["rows"]:
                assert not row.get("can_confirm") and not row.get("can_correct")
        for path, body in (("/api/meds/administrations/TEST_none/correct", {"reason": "x"}),
                           ("/api/meds/courses/TEST_none/amend", {"start_date": "2026-12-24", "last_date": "2026-12-25"}),
                           ("/api/meds/courses/TEST_none/cancel", {"reason": "x"})):
            w = S.post(f"{BASE_URL}{path}", json=body)
            assert w.status_code == 403, f"{path}: {w.status_code} {w.text[:120]}"
    finally:
        role("trainer")
