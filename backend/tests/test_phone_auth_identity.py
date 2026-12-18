# Phone (SMS-code) staff accounts: pending approval, profile names, admin approval/groups/revoke, historical identity on messages/attachments/structured.
# Runs against the PUBLIC preview URL (main DB). Creates one fictional Clerk phone user (+1 555-01xx) and deletes it, its user doc and its records by id.
# Run: pytest /app/backend/tests/test_phone_auth_identity.py --noconftest -v
import os, json, uuid, io, urllib.request
import pytest, requests
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/backend/.env")
load_dotenv("/app/frontend/.env")
BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
SK = os.environ["CLERK_SECRET_KEY"]  # never printed
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
PHONE = "+12015550188"
S = {}
CREATED = {"messages": [], "attachments": []}


def capi(method, path, body=None):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


def user_h():
    return {"Authorization": "Bearer " + S["token"]}


def fresh_token():
    S["token"] = capi("POST", f"/sessions/{S['sid']}/tokens", {"expires_in_seconds": 600})["jwt"]


@pytest.fixture(scope="module", autouse=True)
def phone_user():
    # leftovers from an aborted run with the same fictional number
    for u in capi("GET", "/users?phone_number=" + urllib.parse.quote(PHONE)):
        capi("DELETE", f"/users/{u['id']}")
        DB.users.delete_one({"user_id": u["id"]})
    u = capi("POST", "/users", {"phone_number": [PHONE], "unsafe_metadata": {"first_name": "TEST_Ciara", "last_name": "TEST_Walsh"}})
    S["uid"] = u["id"]
    S["sid"] = capi("POST", "/sessions", {"user_id": u["id"]})["id"]
    fresh_token()
    yield
    uid_ = S["uid"]
    for mid in CREATED["messages"]:
        DB.messages.delete_one({"id": mid})
        DB.structured_entries.delete_many({"message_id": mid})
        for c in ("measurements", "observations", "events", "write_journal", "charge_candidates", "treatment_instructions"):
            DB[c].delete_many({"source.message_id": mid})
        DB.message_identity.delete_many({"message_id": mid})
        DB.processing_jobs.delete_many({"message_id": mid})
    for aid in CREATED["attachments"]:
        DB.attachments.delete_one({"id": aid})
    DB.memberships.delete_many({"user_id": uid_})
    DB.users.delete_one({"user_id": uid_})
    try:
        capi("DELETE", f"/users/{uid_}")
    except Exception as e:
        print("clerk delete failed", e)


def post_msg(text):
    r = requests.post(f"{BASE}/api/channels/{WORK}/messages", headers=user_h(), json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex, "analyse": False})
    assert r.status_code == 200, r.text
    CREATED["messages"].append(r.json()["id"])
    return r.json()


class TestPhoneUser:
    def test_01_no_token_is_preview_admin_bad_token_401(self):
        assert requests.get(f"{BASE}/api/users").status_code == 200  # preview auto-login admin
        assert requests.get(f"{BASE}/api/me", headers={"Authorization": "Bearer garbage"}).status_code == 401

    def test_02_me_pending_with_names_phone(self):
        r = requests.get(f"{BASE}/api/me", headers=user_h())
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["user_id"] == S["uid"] and d["role"] == "pending"
        assert d["name"] == "TEST_Ciara TEST_Walsh" and d["first_name"] == "TEST_Ciara" and d["last_name"] == "TEST_Walsh"
        assert d["phone"] == PHONE and d["email"] == "" and d["auth_method"] == "phone" and d["perms"] == []

    @pytest.mark.parametrize("path", ["/api/channels", "/api/horses", f"/api/channels/{WORK}/messages", "/api/structured/types"])
    def test_03_pending_blocked(self, path):
        r = requests.get(f"{BASE}{path}", headers=user_h())
        assert r.status_code == 403, (path, r.status_code, r.text)

    def test_04_profile_while_pending(self):
        r = requests.post(f"{BASE}/api/me/profile", headers=user_h(), json={"first_name": "  ", "last_name": "TEST_Walsh"})
        assert r.status_code == 422
        r = requests.post(f"{BASE}/api/me/profile", headers=user_h(), json={"first_name": "TEST_Ciara", "last_name": ""})
        assert r.status_code == 422
        r = requests.post(f"{BASE}/api/me/profile", headers=user_h(), json={"first_name": "TEST_Ciara", "last_name": "TEST_Walsh"})
        assert r.status_code == 200 and r.json()["name"] == "TEST_Ciara TEST_Walsh"

    def test_05_listed_for_admin_with_phone(self):
        users = requests.get(f"{BASE}/api/users").json()["users"]
        me = [u for u in users if u["user_id"] == S["uid"]]
        assert me and me[0]["phone"] == PHONE and me[0]["role"] == "pending"

    def test_06_approve_then_access(self):
        r = requests.patch(f"{BASE}/api/users/{S['uid']}/role", json={"role": "yard_staff"})
        assert r.status_code == 200, r.text
        r = requests.get(f"{BASE}/api/channels", headers=user_h())
        assert r.status_code == 200, r.text
        assert WORK not in [c["id"] for c in r.json()]

    def test_07_profile_after_approval_409(self):
        r = requests.post(f"{BASE}/api/me/profile", headers=user_h(), json={"first_name": "TEST_X", "last_name": "TEST_Y"})
        assert r.status_code == 409

    def test_08_group_membership_add(self):
        r = requests.post(f"{BASE}/api/channels/{WORK}/members", json={"add": [S["uid"]]})
        assert r.status_code == 200
        chans = requests.get(f"{BASE}/api/admin/channels").json()
        assert S["uid"] in next(c for c in chans if c["id"] == WORK)["member_ids"]
        assert WORK in [c["id"] for c in requests.get(f"{BASE}/api/channels", headers=user_h()).json()]

    def test_09_message_identity_and_rename(self):
        old = post_msg("TEST_phone hello before rename")
        assert old["author_id"] == S["uid"] and old["author_name"] == "TEST_Ciara TEST_Walsh" and old["created_at"]
        db_m = DB.messages.find_one({"id": old["id"]})
        assert db_m["author_name"] == "TEST_Ciara TEST_Walsh"
        r = requests.patch(f"{BASE}/api/users/{S['uid']}", json={"name": "TEST_Ciara TEST_Renamed"})
        assert r.status_code == 200
        new = post_msg("TEST_phone hello after rename")
        assert new["author_name"] == "TEST_Ciara TEST_Renamed"
        rows = requests.get(f"{BASE}/api/channels/{WORK}/messages", headers=user_h()).json()
        rows = rows.get("messages", rows) if isinstance(rows, dict) else rows
        by = {m["id"]: m for m in rows}
        assert by[old["id"]]["author_name"] == "TEST_Ciara TEST_Walsh"
        assert by[new["id"]]["author_name"] == "TEST_Ciara TEST_Renamed"
        S["new_mid"] = new["id"]

    def test_10_chats_list_last_message_author(self):
        c = next(c for c in requests.get(f"{BASE}/api/channels", headers=user_h()).json() if c["id"] == WORK)
        lm = c["last_message"]
        if lm["id"] == S.get("new_mid"):
            assert lm["author"] == "TEST_Ciara TEST_Renamed"
        # the older message's stored name must win over the current name in the list too
        DB.users.update_one({"user_id": S["uid"]}, {"$set": {"name": "TEST_Ciara TEST_Third"}})
        c = next(c for c in requests.get(f"{BASE}/api/channels", headers=user_h()).json() if c["id"] == WORK)
        if c["last_message"]["id"] == S.get("new_mid"):
            assert c["last_message"]["author"] == "TEST_Ciara TEST_Renamed"
        DB.users.update_one({"user_id": S["uid"]}, {"$set": {"name": "TEST_Ciara TEST_Renamed"}})

    def test_11_attachment_uploader(self):
        png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
        png += uuid.uuid4().bytes  # unique hash (dedupe)
        r = requests.post(f"{BASE}/api/attachments", headers=user_h(), files={"file": ("TEST_p.png", io.BytesIO(png), "image/png")}, data={"channel_id": WORK})
        assert r.status_code == 200, r.text
        a = r.json()
        CREATED["attachments"].append(a["id"])
        assert a["uploader_id"] == S["uid"] and a["uploader_name"] == "TEST_Ciara TEST_Renamed"
        m = requests.post(f"{BASE}/api/channels/{WORK}/messages", headers=user_h(),
                          json={"text": "TEST_photo", "client_id": "TEST_" + uuid.uuid4().hex, "attachment_ids": [a["id"]], "analyse": False, "kind": "image"})
        assert m.status_code == 200, m.text
        CREATED["messages"].append(m.json()["id"])
        assert m.json()["author_name"] == "TEST_Ciara TEST_Renamed"

    def test_12_structured_identity(self):
        # preview horses have no barn_id, so yard_staff sees none: use a role that reads all horses for this check
        h = DB.horses.find_one({"status": "active"}, {"_id": 0, "id": 1})
        assert requests.patch(f"{BASE}/api/users/{S['uid']}/role", json={"role": "trainer"}).status_code == 200
        r = requests.post(f"{BASE}/api/channels/{WORK}/structured", headers=user_h(),
                          json={"client_id": "TEST_s" + uuid.uuid4().hex, "type": "temperatures", "entries": [{"horse_id": h["id"], "temperature": 37.9}]})
        assert r.status_code == 200, r.text
        m = r.json()
        CREATED["messages"].append(m["id"])
        assert m["author_name"] == "TEST_Ciara TEST_Renamed"
        se = DB.structured_entries.find_one({"message_id": m["id"]})
        assert se["sender_id"] == S["uid"] and se["sender_name"] == "TEST_Ciara TEST_Renamed" and se["reported_at"] and se["submitted_at"]
        rec = DB.measurements.find_one({"source.message_id": m["id"]})
        assert rec, "no measurement record"
        assert rec["source"]["author_id"] == S["uid"] and rec["source"]["author_name"] == "TEST_Ciara TEST_Renamed" and rec["source"]["submitted_at"]

    def test_13_revoke_restore(self):
        assert requests.patch(f"{BASE}/api/users/{S['uid']}", json={"active": False}).status_code == 200
        r = requests.get(f"{BASE}/api/channels", headers=user_h())
        assert r.status_code == 403 and "revoked" in r.text.lower()
        r = requests.get(f"{BASE}/api/me", headers=user_h())
        assert r.status_code == 403
        assert requests.patch(f"{BASE}/api/users/{S['uid']}", json={"active": True}).status_code == 200
        assert requests.get(f"{BASE}/api/channels", headers=user_h()).status_code == 200

    def test_14_history_kept_after_revoke(self):
        rows = requests.get(f"{BASE}/api/channels/{WORK}/messages").json()
        rows = rows.get("messages", rows) if isinstance(rows, dict) else rows
        mine = [m for m in rows if m.get("author_id") == S["uid"]]
        assert any(m["author_name"] == "TEST_Ciara TEST_Walsh" for m in mine)

    def test_15_group_membership_remove(self):
        assert requests.post(f"{BASE}/api/channels/{WORK}/members", json={"remove": [S["uid"]]}).status_code == 200
        assert WORK not in [c["id"] for c in requests.get(f"{BASE}/api/channels", headers=user_h()).json()]
        assert requests.get(f"{BASE}/api/channels/{WORK}/messages", headers=user_h()).status_code == 404
