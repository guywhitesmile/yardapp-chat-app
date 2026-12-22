"""Iteration 3: preview auto-login / view-as, Dailies > Accounts 'flagged from chats', chat -> potential charge -> decisions -> conversion."""
import time, uuid
import pytest

SUPERSEDED = pytest.mark.skip(reason="Superseded 2026-12-04: chat charges now come only from confirmed completed activities (instructions/service requests never flag a charge)")
import requests
from dotenv import dotenv_values
from pymongo import MongoClient
from conftest import BASE_URL

E = dotenv_values("/app/backend/.env")
DB = MongoClient(E["MONGO_URL"])[__import__("os").environ["DB_NAME"]]
CT = DB.horses.find_one({"aliases": "Ardmore Flyer"})["id"]
MM = DB.horses.find_one({"aliases": "Helvick Dancer"})["id"]
CLIP_CH = DB.channels.find_one({"name": "Horses for clipping"})["id"]
SEED_POT = {c["id"] for c in DB.charge_candidates.find({"status": "potential", "source.seed": True}, {"id": 1})}
S = {"msgs": [], "pids": []}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    requests.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"}, timeout=30)
    pids = S["pids"]
    srs = [i for p in DB.proposals.find({"id": {"$in": pids}}) for it in p.get("items", []) for i in (it.get("ref") or {}).get("ids", [])
           if (it.get("ref") or {}).get("collection") == "service_requests"]
    DB.charge_candidates.delete_many({"$or": [{"source.proposal_id": {"$in": pids}}, {"source.service_request_id": {"$in": srs}}]})
    DB.events.delete_many({"$or": [{"ref.id": {"$in": srs}}, {"source.proposal_id": {"$in": pids}}]})
    DB.tasks.delete_many({"source.proposal_id": {"$in": pids}})
    DB.service_requests.delete_many({"id": {"$in": srs}})
    DB.notifications.delete_many({"dedupe_key": {"$regex": "^chg\\|(" + "|".join(pids or ["none"]) + ")"}})
    DB.proposals.delete_many({"id": {"$in": pids}})
    DB.messages.delete_many({"id": {"$in": S["msgs"]}})


def post_and_wait(api, text, timeout=120):
    m = api("trainer").post(f"/api/channels/{CLIP_CH}/messages", json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex}).json()
    S["msgs"].append(m["id"])
    for _ in range(timeout // 3):
        p = DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})
        if p and p["status"] != "processing":
            break
        time.sleep(3)
    S["pids"].append(p["id"])
    return p


def pots(pid):
    return list(DB.charge_candidates.find({"source.proposal_id": pid}, {"_id": 0}))


# ---------- preview auto-login & view-as ----------
class TestPreview:
    def test_me_no_token_is_guy_trainer(self):
        r = requests.get(f"{BASE_URL}/api/me", timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["email"] == "owner@redacted.invalid" and d["preview_auto"] is True
        assert d["role"] == "trainer" and d["real_role"] == "admin"
        assert {x["role"] for x in d["view_as_roles"]} >= {"trainer", "accounts", "yard_staff", "admin"}

    def test_preview_role_404_for_bearer(self, api):
        r = api("staff_a").post("/api/preview-role", json={"role": "admin"})
        assert r.status_code == 404
        assert api("staff_a").get("/api/me").json()["view_as_roles"] == []

    def test_switch_roles(self):
        assert requests.post(f"{BASE_URL}/api/preview-role", json={"role": "bogus"}, timeout=30).status_code == 422
        assert requests.post(f"{BASE_URL}/api/preview-role", json={"role": "accounts"}, timeout=30).status_code == 200
        me = requests.get(f"{BASE_URL}/api/me", timeout=30).json()
        assert me["role"] == "accounts" and "accounts.view" in me["perms"]
        requests.post(f"{BASE_URL}/api/preview-role", json={"role": "yard_staff"}, timeout=30)
        me = requests.get(f"{BASE_URL}/api/me", timeout=30).json()
        assert me["role"] == "yard_staff" and "accounts.view" not in me["perms"]
        assert requests.get(f"{BASE_URL}/api/dailies", timeout=30).json()["accounts"] is None
        requests.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"}, timeout=30)
        assert requests.get(f"{BASE_URL}/api/me", timeout=30).json()["role"] == "trainer"


# ---------- Dailies accounts.from_chats ----------
class TestDailiesFromChats:
    @SUPERSEDED
    @pytest.mark.skip(reason="Requires the 3 removed demo seed potential charges (demo data deleted 2026-12-04)")
    def test_seed_flagged(self):
        d = requests.get(f"{BASE_URL}/api/dailies", timeout=30).json()
        fc = d["accounts"]["from_chats"]
        ids = {c["id"] for c in fc}
        assert SEED_POT <= ids and len(SEED_POT) == 3
        assert all(c["status"] == "potential" for c in fc)
        ct = next(c for c in fc if c["horse_name"] == "Ardmore Flyer" and c["service_code"] == "CHIRO")
        assert ct["amount"] == "60.00"
        kl = [c for c in fc if c["horse_name"] == "Portlaw Breeze"]
        assert len(kl) == 2 and all(c["share"] == "0.5" for c in kl)
        assert not any(r["status"] == "potential" for r in d["accounts"]["rows"])


# ---------- chat -> potential charge flow ----------
@SUPERSEDED
class TestChatCharges:
    def test_01_billable_and_untick(self, api):
        p = post_and_wait(api, "TEST_ Can Ted clip Ardmore Flyer on Friday please, and get the farrier to reshoe Helvick Dancer")
        print("ITEMS", [(i["type"], i.get("service"), i.get("billable"), [h.get("name") for h in i["horses"]]) for i in p["items"]])
        srs = [i for i in p["items"] if i["type"] == "service_request"]
        assert len(srs) >= 2 and all(i.get("billable") is True for i in srs), p["items"]
        clip = next(i for i in srs if i["service"] == "clipping")
        farr = next(i for i in srs if i["service"] == "farrier")
        items = [{"idx": clip["idx"], "accept": True, "edits": {}},
                 {"idx": farr["idx"], "accept": True, "edits": {"billable": False}}]
        items += [{"idx": i["idx"], "accept": False} for i in p["items"] if i["idx"] not in (clip["idx"], farr["idx"])]
        r = api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": items})
        assert r.status_code == 200, r.text
        assert all(x["ok"] for x in r.json()["results"]), r.json()["results"]
        c = pots(p["id"])
        assert len(c) == 1 and c[0]["horse_id"] == CT and c[0]["status"] == "potential" and c[0]["service_code"] == "CLIP", c
        assert c[0]["amount"] == "45.00"
        S["clip_pot"], S["clip_prop"] = c[0]["id"], p["id"]
        S["clip_sr"] = next(i for i in DB.proposals.find_one({"id": p["id"]})["items"] if i["idx"] == clip["idx"])["ref"]["ids"][0]
        d = requests.get(f"{BASE_URL}/api/dailies", timeout=30).json()
        assert c[0]["id"] in {x["id"] for x in d["accounts"]["from_chats"]}

    def test_02_routine_not_billable(self, api):
        p = post_and_wait(api, "TEST_ trot Helvick Dancer at 5pm tomorrow")
        print("ITEMS", [(i["type"], i.get("billable")) for i in p["items"]])
        assert p["items"] and all(not i.get("billable") for i in p["items"]), p["items"]
        api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": [{"idx": i["idx"], "accept": False} for i in p["items"]]})

    def test_03_decisions_rights(self, api):
        cid = S["clip_pot"]
        t = api("trainer")
        r = t.post(f"/api/accounts/candidates/{cid}/decision", json={"action": "amend", "amount": "50"})
        assert r.status_code == 403
        assert t.post(f"/api/accounts/candidates/{cid}/decision", json={"action": "query"}).status_code == 400
        # nothing flagged is exported unless approved
        r = api("accounts").post("/api/accounts/exports", json={"ids": [cid]})
        assert r.status_code == 409, r.text
        assert DB.charge_candidates.find_one({"id": cid})["status"] == "potential"

    def test_04_complete_converts(self, api):
        r = api("trainer").post(f"/api/services/requests/{S['clip_sr']}/complete", json={"outcome": "TEST_ done"})
        assert r.status_code == 200, r.text
        pot = DB.charge_candidates.find_one({"id": S["clip_pot"]})
        real = list(DB.charge_candidates.find({"source.service_request_id": S["clip_sr"]}))
        assert pot["status"] == "converted", pot["status"]
        assert len(real) == 1 and real[0]["status"] == "pending" and pot["converted_to"] == [real[0]["id"]]

    def test_05_deferred_or_approved_then_complete_no_duplicate(self, api):
        """A flagged charge Henry deferred/queried/approved should still be reconciled with the real charge when work is done."""
        p = post_and_wait(api, "TEST_ Please get the chiropractor to see Helvick Dancer on Friday")
        print("ITEMS", [(i["type"], i.get("service"), i.get("billable")) for i in p["items"]])
        sr = next(i for i in p["items"] if i["type"] == "service_request" and i.get("service") == "chiropractor")
        api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": [{"idx": i["idx"], "accept": i["idx"] == sr["idx"]} for i in p["items"]]})
        (c,) = pots(p["id"])
        t = api("trainer")
        r = t.post(f"/api/accounts/candidates/{c['id']}/decision", json={"action": "approve"})
        assert r.status_code == 200 and r.json()["status"] == "approved", r.text
        srid = next(i for i in DB.proposals.find_one({"id": p["id"]})["items"] if i["idx"] == sr["idx"])["ref"]["ids"][0]
        assert t.post(f"/api/services/requests/{srid}/complete", json={}).status_code == 200
        live = list(DB.charge_candidates.find({"$or": [{"id": c["id"]}, {"source.service_request_id": srid}],
                                               "status": {"$in": ["potential", "pending", "needs_information", "queried", "deferred", "approved"]}}))
        print("LIVE", [(x["status"], x.get("dup_status"), x.get("amount")) for x in live])
        assert len(live) == 1, f"duplicate pair left live: {[(x['status'], x.get('dup_status')) for x in live]}"

    def test_06_accounts_amend_on_potential(self, api):
        # use the seeded potential? no — create via chat
        p = post_and_wait(api, "TEST_ Ted to clip Ardmore Flyer next Monday please")
        sr = next(i for i in p["items"] if i["type"] == "service_request")
        api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": [{"idx": i["idx"], "accept": i["idx"] == sr["idx"]} for i in p["items"]]})
        (c,) = pots(p["id"])
        t, a = api("trainer"), api("accounts")
        assert t.post(f"/api/accounts/candidates/{c['id']}/decision", json={"action": "query", "reason": "TEST_ which owner?"}).json()["status"] == "queried"
        r = a.post(f"/api/accounts/candidates/{c['id']}/decision", json={"action": "amend", "amount": "50"})
        assert r.status_code == 200 and r.json()["amount"] == "50.00", r.text
        assert t.post(f"/api/accounts/candidates/{c['id']}/decision", json={"action": "defer", "reason": "TEST_ later"}).json()["status"] == "deferred"
        assert t.post(f"/api/accounts/candidates/{c['id']}/decision", json={"action": "decline", "reason": "TEST_ no"}).json()["status"] == "rejected"
