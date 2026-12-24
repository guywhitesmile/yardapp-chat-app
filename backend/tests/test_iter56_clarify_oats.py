# Iteration 56: Other Medication clarify API (422 unclear / 403 without meds.manage) and oats structured data
# Requires a frequency_unclear instruction id in env CLARIFY_INS_ID (created on TEST_ horses in a TEST_ channel). Serial only (-n 0): switches preview-role.
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
INS = os.environ.get("CLARIFY_INS_ID")


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    x.headers.update({"Content-Type": "application/json"})
    yield x
    x.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})


# meds clarify: unclear frequency is rejected with 422 and leaves the card in place
@pytest.mark.parametrize("freq", ["as needed", "once or twice daily", "every other day", "weekly", ""])
def test_clarify_unclear_422(s, freq):
    if not INS:
        pytest.skip("no CLARIFY_INS_ID")
    r = s.post(f"{BASE_URL}/api/meds/courses/{INS}/clarify", json={"frequency": freq})
    assert r.status_code == 422, r.text


# meds clarify: a role without meds.manage gets 403, and the visiting vet sees the card read-only
@pytest.mark.parametrize("role", ["yard_staff", "visiting_vet"])
def test_clarify_forbidden_403(s, role):
    if not INS:
        pytest.skip("no CLARIFY_INS_ID")
    assert s.post(f"{BASE_URL}/api/preview-role", json={"role": role}).status_code == 200
    try:
        r = s.post(f"{BASE_URL}/api/meds/courses/{INS}/clarify", json={"frequency": "Twice daily"})
        assert r.status_code == 403, r.text
    finally:
        s.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})


def test_card_still_unclear_after_rejections(s):
    if not INS:
        pytest.skip("no CLARIFY_INS_ID")
    d = s.get(f"{BASE_URL}/api/dailies2", params={"date": "2026-12-24"}).json()
    ids = [c["instruction_id"] for c in d["meds"]["clarify"]]
    assert INS in ids
    row = next(c for c in d["meds"]["clarify"] if c["instruction_id"] == INS)
    assert row["can_clarify"] is True and row["frequency"] and row["source"]["message_id"]
