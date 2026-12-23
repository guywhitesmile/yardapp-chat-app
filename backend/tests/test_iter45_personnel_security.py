"""Iteration 45: personnel management (users list / bulk / roles / matrix), privilege escalation, revoke, back-dated meds,
horse_work sections, preview-role portals. Runs against the public URL with the autotest DB (X-Yard-Env header via conftest)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from conftest import DB, HID, BASE_URL

TODAY = datetime.now(timezone.utc).date().isoformat()
D = lambda n: (datetime.now(timezone.utc).date() + timedelta(days=n)).isoformat()  # noqa: E731
CREATED_USERS = []


def _ch():
    return DB.channels.find_one({"name": "Work"})["id"]


@pytest.fixture(scope="module", autouse=True)
def _cleanup():
    yield
    for u in CREATED_USERS:
        DB.users.delete_one({"user_id": u})
        DB.memberships.delete_many({"user_id": u})


def _new_pending(n=2):
    ids = []
    for i in range(n):
        u = f"TEST_iter45_{uuid.uuid4().hex[:6]}"
        DB.users.insert_one({"user_id": u, "id": u, "name": f"TEST_ New {i}", "role": "pending", "active": True, "env": None})
        ids.append(u)
        CREATED_USERS.append(u)
    return ids


# --- Personnel: list / bulk approve / multiple roles
class TestPersonnel:
    def test_users_list_admin(self, api):
        r = api("admin_demo").get("/api/users")
        assert r.status_code == 200
        d = r.json()
        assert isinstance(d["users"], list) and any(x["key"] == "admin" for x in d["roles"])

    def test_users_list_trainer_roles_capped(self, api):
        d = api("trainer").get("/api/users").json()
        keys = [x["key"] for x in d["roles"]]
        assert "admin" not in keys and "trainer" in keys

    def test_bulk_approve_and_channels(self, api):
        ids = _new_pending(2)
        r = api("trainer").post("/api/users/bulk", json={"user_ids": ids, "role": "yard_staff", "extra_roles": ["clipper"], "add_channels": [_ch()]})
        assert r.status_code == 200, r.text
        assert sorted(r.json()["done"]) == sorted(ids) and r.json()["refused"] == []
        for u in ids:
            doc = DB.users.find_one({"user_id": u})
            assert doc["role"] == "yard_staff" and doc["extra_roles"] == ["clipper"] and doc["approved_by"]
            assert DB.memberships.find_one({"channel_id": _ch(), "user_id": u})

    def test_bulk_refuses_admin_and_self_for_trainer(self, api):
        ids = _new_pending(1)
        me = DB.users.find_one({"email": "trainer+clerk_test@example.com"})["user_id"]
        r = api("trainer").post("/api/users/bulk", json={"user_ids": ids + [me], "role": "admin"}).json()
        assert r["done"] == [] and len(r["refused"]) == 2
        r = api("trainer").post("/api/users/bulk", json={"user_ids": [me], "role": "yard_staff"}).json()
        assert r["done"] == [] and "own role" in r["refused"][0]["reason"]

    def test_non_admin_cannot_escalate(self, api):
        me = DB.users.find_one({"email": "staffa+clerk_test@example.com"})["user_id"]
        ids = _new_pending(1)
        assert api("staff_a").patch(f"/api/users/{me}", json={"grants": ["system.admin"]}).status_code == 403
        assert api("staff_a").patch(f"/api/users/{me}/role", json={"role": "admin"}).status_code == 403
        assert api("staff_a").post("/api/users/bulk", json={"user_ids": ids + [me], "role": "admin"}).status_code == 403
        assert api("accounts").patch(f"/api/users/{ids[0]}/role", json={"role": "trainer"}).status_code == 403
        assert DB.users.find_one({"user_id": me})["role"] == "yard_staff"

    def test_trainer_cannot_touch_admin_or_grants(self, api):
        adm = DB.users.find_one({"email": "admindemo+clerk_test@example.com"})["user_id"]
        me = DB.users.find_one({"email": "trainer+clerk_test@example.com"})["user_id"]
        assert api("trainer").patch(f"/api/users/{adm}", json={"active": False}).status_code == 403
        assert api("trainer").patch(f"/api/users/{adm}/role", json={"role": "yard_staff"}).status_code == 403
        assert api("trainer").patch(f"/api/users/{me}", json={"grants": ["system.admin"]}).status_code == 403
        assert api("trainer").patch(f"/api/users/{me}/role", json={"role": "admin", "extra_roles": ["admin"]}).status_code == 403

    def test_admin_cannot_change_own_role_or_revoke_self(self, api):
        adm = DB.users.find_one({"email": "admindemo+clerk_test@example.com"})["user_id"]
        assert api("admin_demo").patch(f"/api/users/{adm}/role", json={"role": "trainer"}).status_code == 403
        assert api("admin_demo").patch(f"/api/users/{adm}", json={"active": False}).status_code == 403

    def test_revoke_then_403_then_restore(self, api):
        u = DB.users.find_one({"email": "racing+clerk_test@example.com"})["user_id"]
        assert api("racing").get("/api/horses").status_code == 200
        try:
            assert api("admin_demo").patch(f"/api/users/{u}", json={"active": False}).status_code == 200
            r = api("racing").get("/api/horses")
            assert r.status_code == 403 and "revoked" in r.text.lower()
            assert api("racing").get("/api/channels").status_code == 403
            assert api("racing").get("/api/me").status_code == 403
        finally:
            assert api("admin_demo").patch(f"/api/users/{u}", json={"active": True}).status_code == 200
        assert api("racing").get("/api/horses").status_code == 200


# --- Role permissions matrix
class TestMatrix:
    def test_matrix_shape(self, api):
        m = api("admin_demo").get("/api/admin/role-matrix").json()
        assert m["editable"] is True
        assert {"meds.confirm", "users.manage", "system.admin"} <= set(m["grid"])
        assert m["grid"]["system.admin"] == ["admin"]
        assert "pending" not in [r["key"] for r in m["roles"]]

    def test_matrix_forbidden_for_staff(self, api):
        assert api("staff_a").get("/api/admin/role-matrix").status_code == 403
        assert api("staff_a").put("/api/admin/role-matrix", json={"grid": {}}).status_code == 403
        assert api("accounts").put("/api/admin/role-matrix", json={"grid": {}}).status_code == 403

    def test_matrix_matches_enforcement(self, api):
        m = api("admin_demo").get("/api/admin/role-matrix").json()
        # accounts not in horses.read_all/racing.read; staff not in users.manage
        assert "accounts" in m["grid"]["accounts.view"] and api("accounts").get(f"/api/accounts/day?date={TODAY}").status_code == 200
        assert "yard_staff" not in m["grid"]["accounts.view"] and api("staff_a").get(f"/api/accounts/day?date={TODAY}").status_code == 403
        assert "yard_staff" not in m["grid"]["users.manage"] and api("staff_a").get("/api/users").status_code == 403


# --- Medication back-dating
class TestMeds:
    def test_back_dated_dose(self, api):
        h = HID["Helvick Dancer"]
        r = api("trainer").post(f"/api/channels/{_ch()}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "antepsin",
                                                                          "entries": [{"horse_id": h, "start_date": D(-2), "last_date": D(0)}]})
        assert r.status_code == 200, r.text
        ins = DB.treatment_instructions.find_one({"horse_id": h, "course.type": "antepsin"}, sort=[("created_at", -1)])
        c = api("barn_a").post("/api/meds/confirm", json={"client_id": f"TEST_m-{uuid.uuid4()}", "instruction_id": ins["id"], "date": D(-2)})
        assert c.status_code == 200, c.text
        a = DB.administrations.find_one({"instruction_id": ins["id"], "scheduled_date": D(-2)})
        assert a["administered_on"] == D(-2) and a["recorded_at"][:10] >= TODAY and a.get("administered_at") is None
        day = api("trainer").get(f"/api/meds/day?date={D(-2)}").json()
        rows = [x for s in day["sections"] for x in s["rows"] if x.get("horse_id") == h or h in str(x)]
        assert rows, "earlier day's dailies don't show the dose"
        assert "given" in str(rows).lower() or "confirmed" in str(rows).lower()


# --- Horse record work sections
class TestHorseWork:
    def test_vet_farrier_trip_once(self, api):
        h = HID["Ardmore Flyer"]
        name = DB.horses.find_one({"id": h})["name"]
        api("trainer").post(f"/api/channels/{_ch()}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "vet_board",
                            "entries": [{"horse_id": h, "values": {"procedure": "X-ray", "status": "Requested", "date": TODAY}}]})
        api("trainer").post(f"/api/channels/{_ch()}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "farrier",
                            "entries": [{"horse_id": h, "values": {"activity": "Front shoes", "status": "Requested", "date": TODAY}}]})
        for kind, kw in (("vet", {"result": "TEST_ clear"}), ("farrier", {"notes": "TEST_ tight LF"})):
            rows = [r for r in api("trainer").get(f"/api/portal/{kind}?date={TODAY}").json()["rows"] if name in r["horses"]]
            assert rows, f"{kind} row missing"
            d = api("trainer").post(f"/api/portal/{kind}/done", json={"date": TODAY, "row_id": rows[-1]["row_id"], **kw})
            assert d.status_code == 200, d.text
        cid = f"TEST_trip-{uuid.uuid4()}"
        t = api("trainer").post("/api/portal/transport/custom", json={"date": TODAY, "destination": "TEST_ Fethard", "horse_ids": [h],
                                                                     "client_id": cid, "total_miles": 30})
        assert t.status_code == 200, t.text
        t2 = api("trainer").post("/api/portal/transport/custom", json={"date": TODAY, "destination": "TEST_ Fethard", "horse_ids": [h],
                                                                      "client_id": cid, "total_miles": 30})
        assert t2.status_code == 200
        det = api("trainer").get(f"/api/horses/{h}").json()
        w = det["work"]
        vets = [x for x in w if x["kind"] == "vet" and x["date"] == TODAY and x["status"] == "done"]
        farr = [x for x in w if x["kind"] == "farrier" and x["date"] == TODAY and x["status"] == "done"]
        trips = [x for x in w if x["kind"] == "custom_trip" and x["title"] == "TEST_ Fethard"]
        assert len(vets) == 1 and vets[0]["result"] == "TEST_ clear"
        assert len(farr) == 1 and farr[0]["notes"] == "TEST_ tight LF"
        assert len(trips) == 1 and trips[0]["section"] == "racing" and trips[0]["miles"] == 30
        print("sections:", {x["kind"]: x["section"] for x in w})


# --- Preview role portals (no token = preview auto admin)
class TestPreviewRole:
    @pytest.mark.parametrize("role,path", [("visiting_vet", "/api/portal/vet"), ("farrier", "/api/portal/farrier"), ("clipper", "/api/portal/clipping"),
                                           ("driver", "/api/portal/transport"), ("chiropractor", "/api/portal/chiropractor"), ("physio", "/api/portal/physio")])
    def test_portal(self, role, path):
        s = requests.Session()
        try:
            assert s.post(BASE_URL + "/api/preview-role", json={"role": role}, timeout=30).status_code == 200
            me = s.get(BASE_URL + "/api/me", timeout=30).json()
            assert me["role"] == role and me["portal"]
            assert s.get(f"{BASE_URL}{path}?date={TODAY}", timeout=30).status_code == 200
            assert s.get(BASE_URL + "/api/channels", timeout=30).status_code == 403
        finally:
            assert s.post(BASE_URL + "/api/preview-role", json={"role": "trainer"}, timeout=30).status_code == 200
