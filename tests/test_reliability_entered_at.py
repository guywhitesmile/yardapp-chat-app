# Iteration 26: entered_at (client time kept for offline items) on the ISOLATED reliability backend (:8002, test_database_reliability).
# Run: pytest /app/tests/test_reliability_entered_at.py --noconftest -p no:cacheprovider
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

ISO = "http://localhost:8002"
CID = "35038024-22bc-4a3d-9a3f-eb86d135f66e"  # 'Work' group in the test DB
load_dotenv("/app/backend/.env")
db = MongoClient(os.environ["MONGO_URL"])["test_database_reliability"]
assert db.name.endswith("_reliability")


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def now():
    return datetime.now(timezone.utc)


@pytest.fixture(scope="module")
def s():
    if requests.get(f"{ISO}/api/health", timeout=5).status_code != 200:
        pytest.skip("isolated backend not running")
    return requests.Session()


@pytest.fixture(scope="module")
def horse():
    return db.horses.find_one({}, {"_id": 0, "id": 1})


def post_text(s, client_at):
    body = {"text": "TEST_entered", "client_id": f"TEST_{uuid.uuid4()}"}
    if client_at is not None:
        body["client_created_at"] = client_at
    r = s.post(f"{ISO}/api/channels/{CID}/messages", json=body)
    assert r.status_code == 200, r.text
    return db.messages.find_one({"id": r.json()["id"]}, {"_id": 0})


# entered_at rules: trusted only if in the past 30 days (or <=2 min ahead, clamped to server time)
class TestEnteredAt:
    def test_recent_client_time_kept(self, s):
        t = now() - timedelta(minutes=10)
        m = post_text(s, iso(t))
        assert abs(datetime.fromisoformat(m["entered_at"]) - t) < timedelta(seconds=1)
        assert m["created_at"] > m["entered_at"]

    def test_future_time_uses_server(self, s):
        m = post_text(s, iso(now() + timedelta(hours=2)))
        assert m["entered_at"] == m["created_at"]

    def test_small_clock_skew_clamped(self, s):
        m = post_text(s, iso(now() + timedelta(seconds=60)))
        assert m["entered_at"] <= m["created_at"]

    def test_older_than_30_days_uses_server(self, s):
        m = post_text(s, iso(now() - timedelta(days=31)))
        assert m["entered_at"] == m["created_at"]

    def test_garbage_and_missing(self, s):
        assert (m := post_text(s, "not-a-date"))["entered_at"] == m["created_at"]
        assert (m := post_text(s, None))["entered_at"] == m["created_at"]
        assert (m := post_text(s, "2026-12-01T10:00:00"))["entered_at"] == m["created_at"]  # no timezone: not trusted

    def test_structured_occurred_at_uses_entered(self, s, horse):
        t = now() - timedelta(minutes=5)
        r = s.post(f"{ISO}/api/channels/{CID}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "temperatures",
                                                                   "entries": [{"horse_id": horse["id"], "temperature": 38.3}], "client_created_at": iso(t)})
        assert r.status_code == 200, r.text
        meas = db.measurements.find_one({"source.message_id": r.json()["id"]}, {"_id": 0})
        assert abs(datetime.fromisoformat(meas["occurred_at"]) - t) < timedelta(seconds=1)

    def test_voice_entered_at(self, s):
        t = now() - timedelta(minutes=3)
        files = {"file": ("v.webm", b"\x1aE\xdf\xa3" + b"0" * 2000, "audio/webm")}
        r = s.post(f"{ISO}/api/channels/{CID}/voice", files=files, data={"client_id": f"TEST_{uuid.uuid4()}", "client_created_at": iso(t)})
        assert r.status_code == 200, r.text
        m = db.messages.find_one({"id": r.json()["id"]}, {"_id": 0})
        assert abs(datetime.fromisoformat(m["entered_at"]) - t) < timedelta(seconds=1)
