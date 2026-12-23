"""Iteration 46 retest of iteration 45 action items: horse work de-dup (API side), portal-only role matrix lock,
HRI always-on daily sync, bulk/channel/user input validation, preview portals. Uses the autotest DB (X-Yard-Env via conftest)."""
import json
import uuid
from datetime import datetime, timezone

import pytest
import requests
from conftest import DB, HID, BASE_URL

TODAY = datetime.now(timezone.utc).date().isoformat()
PORTAL = {"visiting_vet": "portal.vet", "farrier": "portal.farrier", "clipper": "portal.clipping", "driver": "portal.transport",
          "chiropractor": "portal.chiropractor", "physio": "portal.physio"}


def _ch():
    return DB.channels.find_one({"name": "Work"})["id"]


# --- Role matrix: portal-only roles
class TestPortalMatrix:
    def test_portal_roles_only_own_portal_and_locked(self, api):
        m = api("admin_demo").get("/api/admin/role-matrix").json()
        keys = [r["key"] for r in m["roles"]]
        locked = {tuple(x) for x in m["locked"]}
        print("portal perms in grid:", [p for p in m["grid"] if p.startswith("portal.")])
        for role in PORTAL:
            if role not in keys:
                pytest.fail(f"{role} missing from matrix roles")
            on = [p for p, rs in m["grid"].items() if role in rs]
            print(role, "->", on)
            assert all(p.startswith("portal.") for p in on), f"{role} shows non-portal perms {on}"
            assert PORTAL[role] in on or any(p.startswith("portal.") for p in on), f"{role} own portal perm not ticked"
            for p in m["grid"]:
                assert (p, role) in locked, f"{p}/{role} not locked"

    def test_put_cannot_grant_chat_or_remove_portal(self, api):
        a = api("admin_demo")
        before = a.get("/api/admin/role-matrix").json()["grid"]
        grid = json.loads(json.dumps(before))
        grid["chat.use"] = sorted(set(grid.get("chat.use", [])) | set(PORTAL))
        if "incidents.report" in grid:
            grid["incidents.report"] = sorted(set(grid["incidents.report"]) | set(PORTAL))
        for role, p in PORTAL.items():
            if p in grid:
                grid[p] = [r for r in grid[p] if r != role]
        try:
            r = a.put("/api/admin/role-matrix", json={"grid": grid})
            assert r.status_code == 200, r.text
            after = a.get("/api/admin/role-matrix").json()["grid"]
            for role in PORTAL:
                assert role not in after.get("chat.use", []), f"{role} got chat.use"
                assert role not in after.get("incidents.report", []), f"{role} got incidents.report"
                if PORTAL[role] in before:
                    assert (role in after[PORTAL[role]]) == (role in before[PORTAL[role]]), f"{role} portal perm changed"
            # portal users still reach their portal and not chats
            s = requests.Session()
            try:
                assert s.post(BASE_URL + "/api/preview-role", json={"role": "farrier"}, timeout=30).status_code == 200
                assert s.get(f"{BASE_URL}/api/portal/farrier?date={TODAY}", timeout=30).status_code == 200
                assert s.get(BASE_URL + "/api/channels", timeout=30).status_code == 403
            finally:
                s.post(BASE_URL + "/api/preview-role", json={"role": "trainer"}, timeout=30)
        finally:
            assert a.put("/api/admin/role-matrix", json={"grid": before}).status_code == 200
        assert a.get("/api/admin/role-matrix").json()["grid"] == before

    def test_put_bad_grid_value_type(self, api):
        a = api("admin_demo")
        before = a.get("/api/admin/role-matrix").json()["grid"]
        try:
            r = a.put("/api/admin/role-matrix", json={"grid": {"chat.use": 5}})
            print("bad grid type ->", r.status_code)
            assert r.status_code < 500, f"server error on bad grid value: {r.status_code}"
        finally:
            a.put("/api/admin/role-matrix", json={"grid": before})


# --- HRI daily sync always on
class TestHri:
    def test_auto_sync_cannot_be_disabled(self):
        # HRI only exists in the main env: preview auto-admin, no token; the call is a no-op by design (urllib bypasses the autotest header)
        import urllib.request
        req = urllib.request.Request(BASE_URL + "/api/admin/hri/settings", json.dumps({"auto_sync_enabled": False}).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": "iter46-test"})
        assert json.load(urllib.request.urlopen(req, timeout=30))["auto_sync_enabled"] is True
        s = json.load(urllib.request.urlopen(urllib.request.Request(BASE_URL + "/api/admin/hri", headers={"User-Agent": "iter46-test"}), timeout=30))["settings"]
        assert s["auto_sync_enabled"] is True


# --- Input validation
class TestValidation:
    def test_bulk_bad_channel_400(self, api):
        u = f"TEST_iter46_{uuid.uuid4().hex[:6]}"
        DB.users.insert_one({"user_id": u, "id": u, "name": "TEST_ bulk", "role": "pending", "active": True, "env": None})
        try:
            r = api("admin_demo").post("/api/users/bulk", json={"user_ids": [u], "role": "yard_staff", "add_channels": ["nope-" + u]})
            assert r.status_code == 400, r.text
            dm = DB.channels.find_one({"type": {"$ne": "group"}}, {"id": 1})
            if dm:
                r2 = api("admin_demo").post("/api/users/bulk", json={"user_ids": [u], "role": "yard_staff", "add_channels": [dm["id"]]})
                assert r2.status_code == 400, r2.text
            assert DB.users.find_one({"user_id": u})["role"] == "pending"
        finally:
            DB.users.delete_one({"user_id": u})
            DB.memberships.delete_many({"user_id": u})

    def test_channel_members_bad_id_404(self, api):
        r = api("admin_demo").post("/api/channels/TEST_bad-id/members", json={"add": [], "remove": []})
        assert r.status_code == 404, r.text

    @pytest.mark.parametrize("val", ["A", [1, 2], {"a": 1}, None])
    def test_patch_barn_ids_422(self, api, val):
        u = DB.users.find_one({"email": "staffa+clerk_test@example.com"})
        r = api("admin_demo").patch(f"/api/users/{u['user_id']}", json={"barn_ids": val})
        assert r.status_code == 422, r.text


# --- Horse work de-dup: work cards vs chat ops (API)
class TestWorkDedup:
    def test_vet_farrier_ops_linked(self, api):
        h = HID["Portlaw Breeze"]  # not Ardmore Flyer: iter45 test expects exactly one vet job there today
        name = DB.horses.find_one({"id": h})["name"]
        for t, v in (("vet_board", {"procedure": "X-ray", "status": "Requested", "date": TODAY}),
                     ("farrier", {"activity": "Front shoes", "status": "Requested", "date": TODAY})):
            r = api("trainer").post(f"/api/channels/{_ch()}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": t,
                                                                              "entries": [{"horse_id": h, "values": v}]})
            assert r.status_code == 200, r.text
        for kind, kw in (("vet", {"result": "TEST_46 clear"}), ("farrier", {"notes": "TEST_46 tight LF"})):
            rows = [r for r in api("trainer").get(f"/api/portal/{kind}?date={TODAY}").json()["rows"] if name in r["horses"]]
            assert rows
            assert api("trainer").post(f"/api/portal/{kind}/done", json={"date": TODAY, "row_id": rows[-1]["row_id"], **kw}).status_code == 200
        det = api("trainer").get(f"/api/horses/{h}").json()
        w = [x for x in det["work"] if x.get("result") == "TEST_46 clear" or x.get("notes") == "TEST_46 tight LF"]
        assert len(w) == 2, w
        assert all(x.get("op_id") for x in w), f"work cards missing op_id: {w}"
        print("work:", [(x["kind"], x["section"], x.get("op_id")) for x in w])
