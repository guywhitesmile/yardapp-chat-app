# WhatsApp-style message actions (messages_ext.py + chat.py): delete me/everyone + record withdrawal, edit, star, pin,
# forward, info, search, single reaction, link preview. Runs in the <DB>_autotest copy (conftest X-Yard-Env header).
import time
import uuid
import pytest
from conftest import DB, HID, track

WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
H1, H2 = HID["Helvick Dancer"], HID["Clonea Whisper"]


def cid():
    return "TEST_s" + uuid.uuid4().hex


def _track(mid):
    track("messages", mid)
    track("structured_entries", mid, field="message_id")
    for c in ("measurements", "observations", "treatment_instructions", "charge_candidates", "events", "write_journal"):
        track(c, mid, field="source.message_id")
    track("operations", mid, field="evidence.message_id")
    track("message_identity", mid, field="message_id")
    track("message_deletions", mid, field="message_id")


def send(api, text, key=None, ch=WORK, **kw):
    r = api(key).post(f"/api/channels/{ch}/messages", json={"text": text, "client_id": cid(), "analyse": False, **kw})
    assert r.status_code == 200, r.text
    _track(r.json()["id"])
    return r.json()


def listing(api, key=None, ch=WORK):
    r = api(key).get(f"/api/channels/{ch}/messages?limit=200")
    assert r.status_code == 200, r.text
    return {m["id"]: m for m in r.json()}


def other_channel(api):
    chans = [c for c in api(None).get("/api/channels").json() if c["id"] != WORK and c["type"] == "group"]
    if not chans:
        pytest.skip("no second group channel")
    return chans[0]["id"]


# --- Delete
class TestDelete:
    def test_delete_for_me(self, api):
        m = send(api, "TEST_ hide me")
        r = api(None).post(f"/api/messages/{m['id']}/delete", json={"scope": "me"})
        assert r.status_code == 200 and r.json()["scope"] == "me"
        assert m["id"] not in listing(api)
        assert DB.messages.find_one({"id": m["id"]})["deleted"] is not True if "deleted" in DB.messages.find_one({"id": m["id"]}) else True

    def test_delete_bad_scope(self, api):
        m = send(api, "TEST_ bad scope")
        assert api(None).post(f"/api/messages/{m['id']}/delete", json={"scope": "x"}).status_code == 400

    def test_delete_everyone_text(self, api):
        m = send(api, "TEST_ delete everyone")
        r = api(None).post(f"/api/messages/{m['id']}/delete", json={"scope": "everyone"})
        assert r.status_code == 200, r.text
        assert r.json()["scope"] == "everyone" and isinstance(r.json()["withdrawn"], dict)
        got = listing(api)[m["id"]]
        assert got["deleted"] is True and got["text"] == "" and got["attachments"] == []

    def test_delete_everyone_structured_withdraws(self, api):
        r = api(None).post(f"/api/channels/{WORK}/structured", json={"client_id": cid(), "type": "temperatures",
                                                                      "entries": [{"horse_id": H1, "temperature": 38.4}]})
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        _track(mid)
        assert DB.measurements.count_documents({"source.message_id": mid}) == 1
        h = api(None).get(f"/api/horses/{H1}").json()
        assert any((x.get("source") or {}).get("message_id") == mid for x in h.get("measurements", []) + h.get("timeline", []))
        d = api(None).post(f"/api/messages/{mid}/delete", json={"scope": "everyone"})
        assert d.status_code == 200, d.text
        w = d.json()["withdrawn"]
        print("withdrawn:", w)
        assert w.get("measurements") == 1 and w.get("structured_entries") == 1
        # kept, flagged
        meas = list(DB.measurements.find({"source.message_id": mid}))
        assert len(meas) == 1 and meas[0]["withdrawn"] is True
        se = list(DB.structured_entries.find({"message_id": mid}))
        assert se and all(s["withdrawn"] is True for s in se)
        h = api(None).get(f"/api/horses/{H1}").json()
        assert not any((x.get("source") or {}).get("message_id") == mid for x in h.get("measurements", []) + h.get("timeline", []))
        assert api(None).get(f"/api/messages/{mid}/structured").json() in ([], None) or len(api(None).get(f"/api/messages/{mid}/structured").json()) == 0
        assert DB.message_deletions.find_one({"message_id": mid})["original"]["text"]

    def test_delete_everyone_forbidden_non_author(self, api):
        m = send(api, "TEST_ admin owned")
        r = api("staff_a").post(f"/api/messages/{m['id']}/delete", json={"scope": "everyone"})
        assert r.status_code == 403, r.text
        assert not DB.messages.find_one({"id": m["id"]}).get("deleted")

    def test_deleted_cannot_forward_pin_react(self, api):
        m = send(api, "TEST_ deleted actions")
        api(None).post(f"/api/messages/{m['id']}/delete", json={"scope": "everyone"})
        assert api(None).post(f"/api/messages/{m['id']}/forward", json={"channel_ids": [WORK]}).status_code == 400
        assert api(None).post(f"/api/messages/{m['id']}/pin").status_code == 400
        assert api(None).post(f"/api/messages/{m['id']}/react", json={"emoji": "👍"}).status_code == 400


# --- Edit
class TestEdit:
    def test_edit_own_text(self, api):
        m = send(api, "TEST_ before edit")
        r = api(None).patch(f"/api/messages/{m['id']}", json={"text": "TEST_ after edit"})
        assert r.status_code == 200, r.text
        assert r.json()["edited"] is True
        got = listing(api)[m["id"]]
        assert got["text"] == "TEST_ after edit" and got["edited"] is True and "edit_history" not in got

    def test_edit_empty(self, api):
        m = send(api, "TEST_ edit empty")
        assert api(None).patch(f"/api/messages/{m['id']}", json={"text": "   "}).status_code == 400

    def test_edit_structured_rejected(self, api):
        r = api(None).post(f"/api/channels/{WORK}/structured", json={"client_id": cid(), "type": "temperatures",
                                                                      "entries": [{"horse_id": H2, "temperature": 38.1}]})
        mid = r.json()["id"]
        _track(mid)
        assert api(None).patch(f"/api/messages/{mid}", json={"text": "x"}).status_code == 400

    def test_edit_others_forbidden(self, api):
        m = send(api, "TEST_ not yours")
        assert api("staff_a").patch(f"/api/messages/{m['id']}", json={"text": "hack"}).status_code == 403


# --- Star / pin
class TestStarPin:
    def test_star_toggle(self, api):
        m = send(api, "TEST_ star")
        assert api(None).post(f"/api/messages/{m['id']}/star").json() == {"starred": True}
        assert listing(api)[m["id"]]["starred"] is True
        assert api("staff_a").get(f"/api/channels/{WORK}/messages?limit=200").status_code == 200
        assert {x["id"]: x for x in api("staff_a").get(f"/api/channels/{WORK}/messages?limit=200").json()}[m["id"]]["starred"] is False
        assert api(None).post(f"/api/messages/{m['id']}/star").json() == {"starred": False}
        assert listing(api)[m["id"]]["starred"] is False

    def test_pin_max3_and_deleted_removed(self, api):
        ids = [send(api, f"TEST_ pin {i}")["id"] for i in range(4)]
        for i in ids:
            assert api(None).post(f"/api/messages/{i}/pin").json()["pinned"] is True
        c = api(None).get(f"/api/channels/{WORK}").json()
        pinned = [p["id"] for p in c["pinned"]]
        assert pinned == [ids[3], ids[2], ids[1]], pinned
        api(None).post(f"/api/messages/{ids[2]}/delete", json={"scope": "everyone"})
        pinned = [p["id"] for p in api(None).get(f"/api/channels/{WORK}").json()["pinned"]]
        assert ids[2] not in pinned
        assert api(None).post(f"/api/messages/{ids[3]}/pin").json()["pinned"] is False
        for i in pinned:
            if i != ids[3]:
                api(None).post(f"/api/messages/{i}/pin")
        assert not [p for p in api(None).get(f"/api/channels/{WORK}").json()["pinned"] if p["id"] in ids]


# --- Forward
class TestForward:
    def test_forward_text_and_limits(self, api):
        m = send(api, "TEST_ forward me")
        tgt = other_channel(api)
        r = api(None).post(f"/api/messages/{m['id']}/forward", json={"channel_ids": [tgt]})
        assert r.status_code == 200, r.text
        nid = r.json()["forwarded"][0]["message_id"]
        _track(nid)
        got = listing(api, ch=tgt)[nid]
        assert got["forwarded"] is True and got["text"] == "TEST_ forward me" and got.get("analyse") is False
        assert DB.jobs.count_documents({"$or": [{"message_id": nid}, {"payload.message_id": nid}]}) == 0
        assert api(None).post(f"/api/messages/{m['id']}/forward", json={"channel_ids": []}).status_code == 400
        assert api(None).post(f"/api/messages/{m['id']}/forward", json={"channel_ids": [WORK] * 6}).status_code == 400

    def test_forward_structured_keeps_display_no_records(self, api):
        r = api(None).post(f"/api/channels/{WORK}/structured", json={"client_id": cid(), "type": "temperatures",
                                                                      "entries": [{"horse_id": H2, "temperature": 37.9}]})
        mid = r.json()["id"]
        _track(mid)
        f = api(None).post(f"/api/messages/{mid}/forward", json={"channel_ids": [WORK]})
        assert f.status_code == 200, f.text
        nid = f.json()["forwarded"][0]["message_id"]
        _track(nid)
        got = listing(api)[nid]
        assert got["forwarded"] and got["kind"] == "structured" and got["structured"]["type"] == "temperatures"
        assert DB.measurements.count_documents({"source.message_id": nid}) == 0

    def test_forward_photo_copies_attachment(self, api):
        png = b"\x89PNG\r\n\x1a\n" + uuid.uuid4().bytes * 20
        up = api(None).post("/api/attachments", files={"file": ("TEST_a.png", png, "image/png")}, data={"channel_id": WORK})
        assert up.status_code == 200, up.text
        aid = up.json()["id"]
        track("attachments", aid)
        m = send(api, "TEST_ photo", attachment_ids=[aid], kind="photo")
        f = api(None).post(f"/api/messages/{m['id']}/forward", json={"channel_ids": [WORK]})
        nid = f.json()["forwarded"][0]["message_id"]
        _track(nid)
        got = listing(api)[nid]
        assert len(got["attachments"]) == 1 and got["attachments"][0]["id"] != aid
        track("attachments", got["attachments"][0]["id"])
        # photo message can't be edited
        assert api(None).patch(f"/api/messages/{m['id']}", json={"text": "x"}).status_code == 400


# --- Info / search / react
class TestInfoSearchReact:
    def test_info(self, api):
        m = send(api, "TEST_ info")
        r = api(None).get(f"/api/messages/{m['id']}/info")
        assert r.status_code == 200
        d = r.json()
        assert isinstance(d["read"], list) and isinstance(d["not_read"], list) and d["sent_at"]
        api("staff_a").get(f"/api/channels/{WORK}/messages?limit=5")
        d = api(None).get(f"/api/messages/{m['id']}/info").json()
        assert any("Aoife" in (x["name"] or "") for x in d["read"]), d

    def test_search(self, api):
        tag = uuid.uuid4().hex[:8]
        a = send(api, f"TEST_ Needle{tag} alpha")
        b = send(api, f"TEST_ needle{tag} hidden")
        c = send(api, f"TEST_ NEEDLE{tag} deleted")
        api(None).post(f"/api/messages/{b['id']}/delete", json={"scope": "me"})
        api(None).post(f"/api/messages/{c['id']}/delete", json={"scope": "everyone"})
        r = api(None).get(f"/api/channels/{WORK}/search", params={"q": f"needle{tag}"})
        assert r.status_code == 200
        ids = [x["id"] for x in r.json()]
        assert ids == [a["id"]], ids
        assert r.json()[0]["author_name"]
        assert api(None).get(f"/api/channels/{WORK}/search", params={"q": "a"}).json() == []

    def test_single_reaction(self, api):
        m = send(api, "TEST_ react")
        api(None).post(f"/api/messages/{m['id']}/react", json={"emoji": "👍"})
        api(None).post(f"/api/messages/{m['id']}/react", json={"emoji": "❤️"})
        rx = listing(api)[m["id"]]["reactions"]
        me = DB.messages.find_one({"id": m["id"]})["author_id"]
        assert me in rx.get("❤️", []) and me not in rx.get("👍", []), rx
        api(None).post(f"/api/messages/{m['id']}/react", json={"emoji": "❤️"})
        rx = listing(api)[m["id"]]["reactions"]
        assert me not in rx.get("❤️", [])


# --- Link previews
class TestLinkPreview:
    def test_public_link(self, api):
        m = send(api, "TEST_ see https://www.example.com please")
        lp = None
        for _ in range(15):
            time.sleep(1)
            lp = listing(api)[m["id"]].get("link_preview")
            if lp:
                break
        assert lp and lp["title"] == "Example Domain" and lp["domain"] == "example.com", lp
        assert "image" not in lp

    @pytest.mark.parametrize("url", ["http://127.0.0.1:8001/api/health", "http://localhost:8001/", "http://169.254.169.254/latest/meta-data"])
    def test_private_links_refused(self, api, url):
        m = send(api, f"TEST_ {url}")
        time.sleep(4)
        assert not listing(api)[m["id"]].get("link_preview")
