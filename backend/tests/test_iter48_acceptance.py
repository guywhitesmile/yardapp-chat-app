# iter48 acceptance regression: archived-horse courses excluded, role protection via strongest (secondary) role
import os, subprocess, json
import pytest, requests
from pymongo import MongoClient
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

BASE = os.environ.get("REACT_APP_BACKEND_URL") or open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0]
B = BASE.rstrip("/") + "/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
IDS = db.config.find_one({"key": "demo_accounts"})["value"]
ARCHIVED_MM, ACTIVE_MM = "1085c15a-8b33-4a21-a49f-cbc9917c6d21", "69602a27-d1a3-47ae-a7a2-44901924435d"


def jwt(k):
    return subprocess.check_output(["python", "/app/scripts/demo_token.py", k], cwd="/app").decode().strip()


# --- Fix 1: courses on archived horses never appear in Dailies / Vet portal
@pytest.mark.parametrize("day", ["2026-12-11", "2026-12-15", "2026-12-20", "2026-12-24"])
def test_meds_day_excludes_archived_minella(day):
    d = requests.get(B + "/meds/day", params={"date": day}).json()
    assert ARCHIVED_MM not in json.dumps(d)


def test_vet_portal_treatments_exclude_archived():
    for day in ("2026-12-15", "2026-12-23"):
        d = requests.get(B + "/portal/vet/treatments", params={"date": day}).json()
        assert ARCHIVED_MM not in json.dumps(d)


def test_active_minella_record_has_own_course():
    h = requests.get(B + f"/horses/{ACTIVE_MM}").json()
    pep = [t for t in h["treatments"] if t["product"] == "Peptizole"]
    assert any(t["start_date"] == "2026-12-12" and t["end_date"] == "2026-12-18" for t in pep)


# --- Fix 3: role protection uses strongest of main + secondary roles
@pytest.fixture(scope="module")
def secondary_admin():
    """admin_demo set admin in DB (preview auto-login acts as preview role 'trainer'); it grants staff_a yard_staff + secondary admin"""
    requests.get(B + "/me", headers={"Authorization": "Bearer " + jwt("admin_demo")})
    db.users.update_one({"user_id": IDS["admin_demo"]}, {"$set": {"role": "admin", "extra_roles": []}})
    uid = IDS["staff_a"]
    prev = db.users.find_one({"user_id": uid}, {"_id": 0, "role": 1, "extra_roles": 1})
    r = requests.patch(B + f"/users/{uid}/role", json={"role": "yard_staff", "extra_roles": ["admin"]}, headers={"Authorization": "Bearer " + jwt("admin_demo")})
    assert r.status_code == 200, r.text
    yield uid
    r = requests.patch(B + f"/users/{uid}/role", json={"role": prev["role"], "extra_roles": []}, headers={"Authorization": "Bearer " + jwt("admin_demo")})
    assert r.status_code == 200, r.text
    db.users.update_one({"user_id": IDS["admin_demo"]}, {"$set": {"role": "pending", "extra_roles": []}})


def test_lower_rank_cannot_change_secondary_admin(secondary_admin):
    r = requests.patch(B + f"/users/{secondary_admin}/role", json={"role": "yard_staff", "extra_roles": []},
                       headers={"Authorization": "Bearer " + jwt("trainer")})
    assert r.status_code == 403
    assert db.users.find_one({"user_id": secondary_admin})["extra_roles"] == ["admin"]


def test_admin_count_includes_secondary_admin(secondary_admin):
    q = {"$or": [{"role": "admin"}, {"extra_roles": "admin"}], "active": {"$ne": False}, "env": "preview"}
    assert db.users.count_documents(q) >= 3


def test_secondary_admin_can_list_users(secondary_admin):
    r = requests.get(B + "/users", headers={"Authorization": "Bearer " + jwt("staff_a")})
    assert r.status_code == 200
    assert any(x["key"] == "admin" for x in r.json()["roles"])


def test_cannot_change_own_role(secondary_admin):
    r = requests.patch(B + f"/users/{secondary_admin}/role", json={"role": "admin"}, headers={"Authorization": "Bearer " + jwt("staff_a")})
    assert r.status_code == 403
