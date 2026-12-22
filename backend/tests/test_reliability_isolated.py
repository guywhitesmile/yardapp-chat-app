# Reliability upgrade regression tests - run ONLY against the isolated backend (:8002, db test_database_reliability).
# Covers: idempotent text/structured/voice sends, structured crash repair, push repair, phones alert + email, admin reliability API.
import concurrent.futures as cf
import io
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

ISO = "http://localhost:8002"  # isolated reliability backend (scripts/reliability_env.py)
TEST_DB = "test_database_reliability"
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
db = MongoClient(os.environ["MONGO_URL"])[TEST_DB]
assert db.name.endswith("_reliability")
CID = db.channels.find_one({"name": "Work"})["id"]  # 'Work' group in the test DB (ids change on every setup; was hard-coded)


def ago(s):
    return (datetime.now(timezone.utc) - timedelta(seconds=s)).isoformat()


def wait(pred, timeout=20, step=1):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return pred()


@pytest.fixture(scope="module")
def s():
    r = requests.get(f"{ISO}/api/health", timeout=5)
    if r.status_code != 200:
        pytest.skip("isolated backend not running")
    return requests.Session()


@pytest.fixture(scope="module")
def horse():
    return db.horses.find_one({}, {"_id": 0, "id": 1, "name": 1})


# ---- text messages: duplicate prevention ----
class TestTextIdempotent:
    def test_same_client_id_twice(self, s):
        cid = f"TEST_{uuid.uuid4()}"
        a = s.post(f"{ISO}/api/channels/{CID}/messages", json={"text": "TEST_dup", "client_id": cid}).json()
        b = s.post(f"{ISO}/api/channels/{CID}/messages", json={"text": "TEST_dup", "client_id": cid}).json()
        assert a["id"] == b["id"] and b.get("duplicate") is True
        assert db.messages.count_documents({"client_id": cid}) == 1

    def test_parallel_same_client_id(self, s):
        cid = f"TEST_{uuid.uuid4()}"
        with cf.ThreadPoolExecutor(6) as ex:
            rs = list(ex.map(lambda _: requests.post(f"{ISO}/api/channels/{CID}/messages", json={"text": "TEST_race", "client_id": cid}), range(6)))
        assert all(r.status_code == 200 for r in rs), [r.status_code for r in rs]
        assert len({r.json()["id"] for r in rs}) == 1
        assert db.messages.count_documents({"client_id": cid}) == 1


# ---- structured horse data ----
class TestStructured:
    def test_temperature_once_and_duplicate(self, s, horse):
        cid = f"TEST_{uuid.uuid4()}"
        body = {"client_id": cid, "type": "temperatures", "entries": [{"horse_id": horse["id"], "temperature": 38.2}]}
        r = s.post(f"{ISO}/api/channels/{CID}/structured", json=body)
        assert r.status_code == 200, r.text
        m = r.json()
        assert m["structured"]["entries"][0]["status"] == "saved"
        mid = m["id"]
        assert db.measurements.count_documents({"source.message_id": mid}) == 1
        assert db.structured_entries.count_documents({"id": f"{mid}:0"}) == 1
        r2 = s.post(f"{ISO}/api/channels/{CID}/structured", json=body).json()
        assert r2.get("duplicate") is True and r2["id"] == mid
        assert db.messages.count_documents({"client_id": cid}) == 1
        assert db.measurements.count_documents({"source.message_id": mid}) == 1
        assert db.structured_entries.count_documents({"message_id": mid}) == 1

    def test_invalid_horse_refused(self, s):
        r = s.post(f"{ISO}/api/channels/{CID}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "temperatures", "entries": [{"horse_id": "nope", "temperature": 38}]})
        assert 400 <= r.status_code < 500

    def test_crash_before_records_repaired_once(self, s, horse):
        cid = f"TEST_{uuid.uuid4()}"
        m = s.post(f"{ISO}/api/channels/{CID}/structured", json={"client_id": cid, "type": "temperatures", "entries": [{"horse_id": horse["id"], "temperature": 38.4}]}).json()
        mid = m["id"]
        full = db.messages.find_one({"id": mid})
        entries = [{**e, "temperature": 38.4} for e in full["structured"]["entries"]]
        # crash simulation: records never written, message still carries its pending entries
        db.measurements.delete_many({"source.message_id": mid})
        db.structured_entries.delete_many({"message_id": mid})
        pend = {"type": "temperatures", "entries": [{"horse_id": horse["id"], "horse_name": horse["name"], "temperature": 38.4, "values": entries[0]["values"]}]}
        db.messages.update_one({"id": mid}, {"$set": {"structured_pending": pend, "created_at": ago(45)}, "$unset": {"structured": ""}})
        ok = wait(lambda: db.messages.find_one({"id": mid, "structured": {"$exists": True}, "structured_pending": {"$exists": False}}), 25)
        assert ok, "monitor did not repair the structured message"
        assert db.measurements.count_documents({"source.message_id": mid}) == 1
        assert db.structured_entries.count_documents({"message_id": mid}) == 1
        assert db.system_events.count_documents({"type": "repair.structured", "message_id": mid}) == 1

    def test_crash_after_records_no_duplicates(self, s, horse):
        # records written, but the message was not marked finished -> repair must not write them again
        cid = f"TEST_{uuid.uuid4()}"
        m = s.post(f"{ISO}/api/channels/{CID}/structured", json={"client_id": cid, "type": "temperatures", "entries": [{"horse_id": horse["id"], "temperature": 38.6}]}).json()
        mid = m["id"]
        full = db.messages.find_one({"id": mid})
        e = full["structured"]["entries"][0]
        db.messages.update_one({"id": mid}, {"$set": {"structured_pending": {"type": "temperatures", "entries": [{"horse_id": e["horse_id"], "horse_name": e["horse_name"], "temperature": 38.6, "values": e["values"]}]},
                                                     "created_at": ago(45)}, "$unset": {"structured": ""}})
        assert wait(lambda: db.messages.find_one({"id": mid, "structured_pending": {"$exists": False}}), 25)
        assert db.measurements.count_documents({"source.message_id": mid}) == 1
        assert db.structured_entries.count_documents({"message_id": mid}) == 1


# ---- voice notes ----
class TestVoice:
    def test_voice_duplicate(self, s):
        cid = f"TEST_{uuid.uuid4()}"
        def post():
            return s.post(f"{ISO}/api/channels/{CID}/voice", files={"file": ("voice.webm", io.BytesIO(b"\x1aE\xdf\xa3" + b"0" * 2000), "audio/webm")}, data={"client_id": cid})
        a, b = post(), post()
        assert a.status_code == 200, a.text
        assert b.status_code == 200 and b.json().get("duplicate") is True and b.json()["id"] == a.json()["id"]
        assert db.messages.count_documents({"client_id": cid}) == 1


# ---- notifications repair ----
class TestPushRepair:
    def test_push_pending_repaired(self, s):
        cid = f"TEST_{uuid.uuid4()}"
        m = s.post(f"{ISO}/api/channels/{CID}/messages", json={"text": "TEST_push", "client_id": cid}).json()
        time.sleep(2)
        n_before = db.notifications.count_documents({"message_id": m["id"]}) + db.notifications.count_documents({"ref.id": m["id"]})
        db.messages.update_one({"id": m["id"]}, {"$set": {"push_pending": True, "created_at": ago(180)}})
        assert wait(lambda: db.messages.find_one({"id": m["id"], "push_pending": False}), 25), "push_pending not cleared"
        assert db.system_events.count_documents({"type": "repair.push", "message_id": m["id"]}) == 1
        n_after = db.notifications.count_documents({"message_id": m["id"]}) + db.notifications.count_documents({"ref.id": m["id"]})
        assert n_after == n_before, f"notifications duplicated {n_before} -> {n_after}"
        keys = [d.get("dedupe_key") for d in db.notifications.find({}, {"dedupe_key": 1})]
        assert len(keys) == len(set(keys))


# ---- monitoring, phones alert, email ----
class TestMonitor:
    def test_boot_event(self):
        assert db.system_events.count_documents({"type": "boot"}) >= 1

    def test_admin_status_and_check(self, s):
        r = s.get(f"{ISO}/api/admin/reliability")
        assert r.status_code == 200
        d = r.json()
        keys = {c["key"] for c in d["checks"]}
        assert {"database", "restarts", "structured_records", "notifications", "phones"} <= keys
        assert d["alert_email_set"] is True and d["interval_s"] == 5
        c = s.post(f"{ISO}/api/admin/reliability/check")
        assert c.status_code == 200 and "checks" in c.json() and "fixed" in c.json()

    def test_report_endpoint(self, s):
        r = s.post(f"{ISO}/api/reliability/report", json={"device_id": "TEST_dev_api", "unsent": 0, "failed": 0, "oldest_unsent_at": None})
        assert r.status_code == 200
        assert db.client_reports.find_one({"device_id": "TEST_dev_api"})["unsent"] == 0

    def test_report_requires_body(self, s):
        assert s.post(f"{ISO}/api/reliability/report", json={}).status_code == 422

    def test_phones_alert_open_email_resolve(self):
        t0 = datetime.now(timezone.utc).isoformat()
        db.client_reports.update_one({"device_id": "TEST_dev"}, {"$set": {"device_id": "TEST_dev", "user_name": "TEST", "unsent": 2, "failed": 0,
                                     "oldest_unsent_at": ago(600), "reported_at": datetime.now(timezone.utc).isoformat()}}, upsert=True)
        assert wait(lambda: db.reliability_alerts.find_one({"key": "phones", "status": "open"}), 25), "phones alert not opened"
        assert wait(lambda: db.system_events.find_one({"type": "alert.opened", "key": "phones", "at": {"$gt": t0}}), 10)
        em = wait(lambda: db.system_events.find_one({"type": {"$in": ["alert.emailed", "alert.email_failed"]}, "at": {"$gt": t0}}), 15)
        assert em, "no email outcome event"
        print("EMAIL OUTCOME:", em["type"], em.get("detail"))
        assert em["type"] == "alert.emailed", em.get("detail")
        db.client_reports.update_one({"device_id": "TEST_dev"}, {"$set": {"unsent": 0, "oldest_unsent_at": None, "reported_at": datetime.now(timezone.utc).isoformat()}})
        assert wait(lambda: db.reliability_alerts.find_one({"key": "phones", "status": "resolved"}), 25)
        assert db.system_events.find_one({"type": "alert.resolved", "key": "phones", "at": {"$gt": t0}})
        db.client_reports.delete_one({"device_id": "TEST_dev"})
