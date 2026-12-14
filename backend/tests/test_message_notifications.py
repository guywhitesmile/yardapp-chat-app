# WhatsApp-style message notifications: notify.message_push, presence, mute flags, inbox exclusion, push payload, send path.
# Runs in the isolated <DB_NAME>_autotest database (conftest switches DB_NAME + X-Yard-Env header).
import asyncio
import json
import time
import uuid
import sys
from datetime import datetime, timezone

import pytest

from conftest import DB, track  # noqa: F401  (conftest sets DB_NAME to the autotest db before core is imported)

sys.path.insert(0, "/app/backend")
import notify  # noqa: E402
from core import CURRENT_ENV  # noqa: E402

RACING = "ede41fc5-f183-4ff4-a1f9-50992852b57b"
ADMIN = "user_3MyKYJDyAhsk6vjVrGNSF3bRjgu"
SENDER = {"user_id": "TEST_sender_1", "name": "TEST Sender", "role": "staff"}
LOOP = asyncio.new_event_loop()
import os  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
LIVE_OFF = (dotenv_values("/app/backend/.env").get("NOTIFICATIONS_OFF") or "").lower() in ("1", "on", "true")
os.environ.pop("NOTIFICATIONS_OFF", None)  # in-process unit tests exercise message_push with notifications enabled


def run(coro):
    return LOOP.run_until_complete(coro)


def now():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture(scope="module", autouse=True)
def sender_setup():
    assert CURRENT_ENV.get() == "main" and notify.db.raw.name.endswith("_autotest")
    ch = DB.channels.find_one({"id": RACING})
    if not ch:
        pytest.skip("Racing channel not present in autotest db")
    assert DB.memberships.find_one({"channel_id": RACING, "user_id": ADMIN}), "admin not a Racing member"
    admin_m = DB.memberships.find_one({"channel_id": RACING, "user_id": ADMIN})
    admin_p = DB.presence.find_one({"user_id": ADMIN})
    DB.users.insert_one({**SENDER, "id": SENDER["user_id"], "status": "active", "active": True})
    DB.memberships.insert_one({"id": "TEST_mem_sender_1", "channel_id": RACING, "user_id": SENDER["user_id"], "pinned": False,
                               "archived": False, "favorite": False, "last_read_at": None})
    yield ch
    DB.users.delete_one({"user_id": SENDER["user_id"]})
    DB.memberships.delete_one({"id": "TEST_mem_sender_1"})
    DB.presence.delete_many({"user_id": SENDER["user_id"]})
    DB.notifications.delete_many({"dedupe_key": {"$regex": "^msg:TEST_"}})
    DB.memberships.update_one({"channel_id": RACING, "user_id": ADMIN}, {"$set": {"muted": admin_m.get("muted", False)}})
    if admin_p:
        DB.presence.update_one({"user_id": ADMIN}, {"$set": {"at": admin_p.get("at", "")}})


def stale():
    DB.presence.update_one({"user_id": ADMIN}, {"$set": {"user_id": ADMIN, "at": ""}}, upsert=True)


def msg(mid, text="TEST hello", kind="text", mentions=None):
    return {"id": mid, "text": text, "kind": kind, "mentions": mentions or []}


def notes(mid):
    return list(DB.notifications.find({"dedupe_key": {"$regex": f"^msg:{mid}:"}}, {"_id": 0}))


class TestMessagePush:
    def test_stale_presence_creates_message_notification(self):
        stale()
        DB.memberships.update_one({"channel_id": RACING, "user_id": ADMIN}, {"$set": {"muted": False}})
        run(notify.message_push(msg("TEST_msg_1"), SENDER, RACING))
        ns = notes("TEST_msg_1")
        admin = [n for n in ns if n["user_id"] == ADMIN]
        assert len(admin) == 1
        assert admin[0]["kind"] == "message" and admin[0]["title"] == "Racing" and admin[0]["body"] == "TEST Sender: TEST hello"
        assert admin[0]["link"] == f"/chat/{RACING}" and admin[0]["urgent"] is True
        assert not any(n["user_id"] == SENDER["user_id"] for n in ns), "author must not be notified"

    def test_dedupe_no_duplicate(self):
        stale()
        run(notify.message_push(msg("TEST_msg_1"), SENDER, RACING))
        assert len([n for n in notes("TEST_msg_1") if n["user_id"] == ADMIN]) == 1

    def test_fresh_presence_skips(self):
        DB.presence.update_one({"user_id": ADMIN}, {"$set": {"at": now()}}, upsert=True)
        run(notify.message_push(msg("TEST_msg_fresh"), SENDER, RACING))
        assert not [n for n in notes("TEST_msg_fresh") if n["user_id"] == ADMIN]

    def test_muted_skips(self):
        stale()
        DB.memberships.update_one({"channel_id": RACING, "user_id": ADMIN}, {"$set": {"muted": True}})
        try:
            run(notify.message_push(msg("TEST_msg_muted"), SENDER, RACING))
            assert not [n for n in notes("TEST_msg_muted") if n["user_id"] == ADMIN]
        finally:
            DB.memberships.update_one({"channel_id": RACING, "user_id": ADMIN}, {"$set": {"muted": False}})

    @pytest.mark.parametrize("kind,text,expect", [
        ("photo", "", "TEST Sender: 📷 Photo"),
        ("photo", "look", "TEST Sender: 📷 Photo: look"),
        ("voice", "", "TEST Sender: 🎤 Voice message"),
        ("document", "", "TEST Sender: 📄 Document"),
        ("structured", "Line one\nLine two\nLine three", "TEST Sender: Line one — Line two"),
    ])
    def test_kind_previews(self, kind, text, expect):
        stale()
        mid = f"TEST_msg_{kind}_{uuid.uuid4().hex[:6]}"
        run(notify.message_push(msg(mid, text=text, kind=kind), SENDER, RACING))
        admin = [n for n in notes(mid) if n["user_id"] == ADMIN]
        assert len(admin) == 1 and admin[0]["body"] == expect

    def test_mention_kind(self):
        stale()
        run(notify.message_push(msg("TEST_msg_mention", text="@guy hi", mentions=[ADMIN]), SENDER, RACING))
        admin = [n for n in notes("TEST_msg_mention") if n["user_id"] == ADMIN]
        assert len(admin) == 1 and admin[0]["kind"] == "mention"


class TestPushPayload:
    def test_push_send_uses_title_body_and_badge(self, monkeypatch):
        import pywebpush
        sent = {}

        def fake(subscription_info, data, **kw):
            sent["data"] = json.loads(data)
        monkeypatch.setattr(pywebpush, "webpush", fake)
        n = DB.notifications.find_one({"dedupe_key": f"msg:TEST_msg_1:{ADMIN}"})
        assert n
        DB.push_subscriptions.insert_one({"id": "TEST_sub_1", "user_id": "TEST_nobody", "status": "active", "subscription": {"endpoint": "https://x"}})
        DB.notification_attempts.insert_one({"id": "TEST_att_1", "notification_id": n["id"], "subscription_id": "TEST_sub_1", "user_id": ADMIN, "status": "queued"})
        try:
            run(notify._push_send({"attempt_id": "TEST_att_1"}))
            d = sent["data"]
            assert d["title"] == "Racing" and d["body"] == "TEST Sender: TEST hello"
            assert isinstance(d["badge"], int) and d["kind"] == "message" and d["url"] == f"/chat/{RACING}"
        finally:
            DB.push_subscriptions.delete_one({"id": "TEST_sub_1"})
            DB.notification_attempts.delete_one({"id": "TEST_att_1"})


class TestApi:
    def test_inbox_excludes_message(self, api):
        stale()
        run(notify.message_push(msg("TEST_msg_inbox"), SENDER, RACING))
        assert notes("TEST_msg_inbox")
        r = api(None).get("/api/notifications")
        assert r.status_code == 200
        items = r.json()["items"]
        assert not any(i.get("kind") == "message" for i in items)

    def test_presence_inactive_and_channels_refresh(self, api):
        a = api(None)
        r = a.post("/api/presence", json={"active": False})
        assert r.status_code == 200 and r.json()["ok"]
        assert DB.presence.find_one({"user_id": ADMIN})["at"] == ""
        r = a.get("/api/channels")
        assert r.status_code == 200
        at = DB.presence.find_one({"user_id": ADMIN})["at"]
        assert at and at > (datetime.now(timezone.utc).replace(microsecond=0).isoformat()[:15])
        chans = r.json()
        rc = next(c for c in chans if c["id"] == RACING)
        assert "muted" in rc
        lm = next(c["last_message"] for c in chans if c["last_message"])
        assert lm.get("id") and lm.get("author_id")

    def test_flags_muted_roundtrip(self, api):
        a = api(None)
        r = a.post(f"/api/channels/{RACING}/flags", json={"muted": True})
        assert r.status_code == 200 and r.json() == {"muted": True}
        assert next(c for c in a.get("/api/channels").json() if c["id"] == RACING)["muted"] is True
        r = a.post(f"/api/channels/{RACING}/flags", json={"muted": False})
        assert r.json() == {"muted": False}
        assert next(c for c in a.get("/api/channels").json() if c["id"] == RACING)["muted"] is False

    def test_send_is_fast_and_message_push_runs(self, api):
        a = api(None)
        t0 = time.time()
        r = a.post(f"/api/channels/{RACING}/messages", json={"text": "TEST_ notif send", "client_id": "TEST_" + uuid.uuid4().hex, "analyse": False})
        dt = time.time() - t0
        assert r.status_code == 200, r.text
        m = r.json()
        track("messages", m["id"])
        assert dt < 5, f"send took {dt:.1f}s"
        # admin is the author: no notification for self; the TEST sender is a member with no presence -> gets one
        time.sleep(2)
        ns = list(DB.notifications.find({"dedupe_key": {"$regex": f"^msg:{m['id']}:"}}, {"_id": 0}))
        track("notifications", *[n["id"] for n in ns])
        if LIVE_OFF:
            assert ns == [], "live backend has NOTIFICATIONS_OFF=on: no notifications expected"
            pytest.xfail("NOTIFICATIONS_OFF=on in backend/.env: live message pushes are disabled")
        assert not any(n["user_id"] == ADMIN for n in ns)
        tn = [n for n in ns if n["user_id"] == SENDER["user_id"]]
        assert len(tn) == 1 and tn[0]["title"] == "Racing" and tn[0]["body"].endswith(": TEST_ notif send")

    def test_structured_send(self, api):
        a = api(None)
        r = a.post(f"/api/channels/{RACING}/messages", json={"text": "TEST_ struct\nline2\nline3", "kind": "structured",
                                                              "client_id": "TEST_" + uuid.uuid4().hex, "analyse": False})
        assert r.status_code == 200, r.text
        track("messages", r.json()["id"])
        assert r.json()["kind"] == "structured"
        time.sleep(2)
        n = DB.notifications.find_one({"dedupe_key": f"msg:{r.json()['id']}:{SENDER['user_id']}"})
        if LIVE_OFF:
            assert n is None
            pytest.xfail("NOTIFICATIONS_OFF=on in backend/.env: live message pushes are disabled")
        assert n
        track("notifications", n["id"])
        assert n["body"].endswith(": TEST_ struct — line2")
