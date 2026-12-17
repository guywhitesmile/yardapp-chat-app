# Instant media sending (iteration 23): attachments upload + message, voice endpoint returns fast with background transcription.
# Runs in the <DB>_autotest copy (conftest X-Yard-Env header); created rows are tracked and removed at session end.
import time
import uuid
from conftest import DB, track

WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
VOICE = "/tmp/tf/TEST_voice.webm"
PDF = "/tmp/tf/TEST_doc.pdf"
JPG = "/tmp/tf/TEST_photo3.jpg"


def cid():
    return "TEST_m" + uuid.uuid4().hex


def _track(mid, att_ids=()):
    track("messages", mid)
    track("attachments", *att_ids)
    track("message_identity", mid, field="message_id")


def _upload(api, path, mime, name):
    with open(path, "rb") as f:
        r = api(None).post("/api/attachments", files={"file": (name, f, mime)}, data={"channel_id": WORK})
    assert r.status_code == 200, r.text
    a = r.json()
    track("attachments", a["id"])
    return a


class TestVoice:
    def test_voice_returns_fast_pending_then_resolves(self, api):
        with open(VOICE, "rb") as f:
            raw = f.read()
        assert raw[:4] == b"\x1a\x45\xdf\xa3"  # EBML header
        t0 = time.time()
        r = api(None).post(f"/api/channels/{WORK}/voice", files={"file": ("TEST_voice.webm", raw, "audio/webm")}, data={"client_id": cid()})
        dt = time.time() - t0
        assert r.status_code == 200, r.text
        m = r.json()
        _track(m["id"], m.get("attachment_ids") or [])
        assert dt < 2.5, f"voice endpoint took {dt:.2f}s"
        assert m["transcription_status"] == "pending"
        assert m["kind"] == "voice" and len(m["attachment_ids"]) == 1
        # background transcription settles to done/failed
        st = None
        for _ in range(30):
            st = DB.messages.find_one({"id": m["id"]}, {"transcription_status": 1, "transcript": 1})
            if st and st.get("transcription_status") in ("done", "failed"):
                break
            time.sleep(1)
        print(f"voice POST {dt:.2f}s; final status {st}")
        assert st["transcription_status"] in ("done", "failed"), st
        lst = api(None).get(f"/api/channels/{WORK}/messages?limit=50").json()
        got = next(x for x in lst if x["id"] == m["id"])
        assert got["attachments"][0]["mime"].startswith("audio/")

    def test_voice_idempotent_client_id(self, api):
        c = cid()
        with open(VOICE, "rb") as f:
            raw = f.read()
        r1 = api(None).post(f"/api/channels/{WORK}/voice", files={"file": ("v.webm", raw, "audio/webm")}, data={"client_id": c})
        r2 = api(None).post(f"/api/channels/{WORK}/voice", files={"file": ("v.webm", raw, "audio/webm")}, data={"client_id": c})
        assert r1.status_code == 200 and r2.status_code == 200
        _track(r1.json()["id"], r1.json().get("attachment_ids") or [])
        _track(r2.json()["id"], r2.json().get("attachment_ids") or [])
        assert r1.json()["id"] == r2.json()["id"]

    def test_voice_requires_client_id(self, api):
        with open(VOICE, "rb") as f:
            r = api(None).post(f"/api/channels/{WORK}/voice", files={"file": ("v.webm", f, "audio/webm")})
        assert r.status_code == 422


class TestAttachments:
    def test_pdf_upload_and_message(self, api):
        a = _upload(api, PDF, "application/pdf", "TEST_doc.pdf")
        assert a["mime"] == "application/pdf" and a["filename"] == "TEST_doc.pdf" and a["size"] > 0
        r = api(None).post(f"/api/channels/{WORK}/messages", json={"text": "", "client_id": cid(), "attachment_ids": [a["id"]], "kind": "document", "analyse": False})
        assert r.status_code == 200, r.text
        _track(r.json()["id"])
        lst = api(None).get(f"/api/channels/{WORK}/messages?limit=50").json()
        got = next(x for x in lst if x["id"] == r.json()["id"])
        assert got["attachments"][0]["filename"] == "TEST_doc.pdf" and got["attachments"][0]["mime"] == "application/pdf"

    def test_photo_upload_and_fetch(self, api):
        a = _upload(api, JPG, "image/jpeg", "TEST_photo.jpg")
        assert a["mime"] == "image/jpeg"
        r = api(None).post(f"/api/channels/{WORK}/messages", json={"text": "TEST_ photo", "client_id": cid(), "attachment_ids": [a["id"]], "kind": "photo", "analyse": False})
        assert r.status_code == 200, r.text
        _track(r.json()["id"])

    def test_upload_wrong_channel_forbidden(self, api):
        with open(PDF, "rb") as f:
            r = api(None).post("/api/attachments", files={"file": ("x.pdf", f, "application/pdf")}, data={"channel_id": "nope-" + uuid.uuid4().hex})
        assert r.status_code in (403, 404)
