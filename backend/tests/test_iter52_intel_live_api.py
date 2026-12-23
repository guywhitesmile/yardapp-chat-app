# iter52: live-preview checks of the supervised AI review API (no real AI run is ever triggered; findings are seeded by iter52_intel_seed.py)
import os, subprocess, requests, pytest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
SEED = os.path.join(os.path.dirname(__file__), "iter52_intel_seed.py")
TODAY = datetime.now(ZoneInfo("Europe/Dublin")).date()


@pytest.fixture(scope="module", autouse=True)
def seeded():
    subprocess.run(["python", SEED, "clean"], check=True)
    subprocess.run(["python", SEED, "seed"], check=True)
    yield
    subprocess.run(["python", SEED, "clean"], check=True)


# suggestions are date-scoped and carry quoted evidence
def test_suggestions_today_has_evidence():
    r = requests.get(f"{BASE_URL}/api/intelligence/suggestions", params={"date": TODAY.isoformat()})
    assert r.status_code == 200
    fps = {s["fp"]: s for s in r.json()}
    assert "TEST_fp_1" in fps and "TEST_fp_old" not in fps
    ev = fps["TEST_fp_1"]["evidence"]
    assert ev and ev[0]["text"] == "TEST vet scoped her, report to follow" and ev[0]["by"] == "Henry"


def test_suggestions_yesterday_only_old():
    r = requests.get(f"{BASE_URL}/api/intelligence/suggestions", params={"date": (TODAY - timedelta(days=1)).isoformat()})
    assert [s["fp"] for s in r.json() if s["fp"].startswith("TEST_")] == ["TEST_fp_old"]


# review actions
def test_review_unknown_action_422():
    r = requests.post(f"{BASE_URL}/api/intelligence/suggestions/TEST_fp_1/review", json={"action": "hack"})
    assert r.status_code == 422


def test_review_not_needed_closes():
    r = requests.post(f"{BASE_URL}/api/intelligence/suggestions/TEST_fp_1/review", json={"action": "not_material"})
    assert r.status_code == 200 and r.json()["ok"] is True
    r2 = requests.get(f"{BASE_URL}/api/intelligence/suggestions", params={"date": TODAY.isoformat()})
    assert "TEST_fp_1" not in {s["fp"] for s in r2.json()}
    assert requests.post(f"{BASE_URL}/api/intelligence/suggestions/TEST_fp_1/review", json={"action": "not_material"}).status_code == 404


# cron endpoint requires the bearer secret
@pytest.mark.parametrize("hdr", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}])
def test_cron_requires_secret(hdr):
    assert requests.post(f"{BASE_URL}/api/cron/intelligence-review", headers=hdr).status_code == 401
