"""Iteration 4: V1 without formal task management (FEATURE_TASK_MANAGEMENT=off).
Covers: feature flag + 404 routes, chat instructions / follow-ups / completion / service request (AI), dose alerts without tasks,
Ask YardApp V1 answers, notification inbox filter, and light regressions."""
import time, uuid
from datetime import date, timedelta
import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient
from conftest import BASE_URL

E = dotenv_values("/app/backend/.env")
DB = MongoClient(E["MONGO_URL"])[__import__("os").environ["DB_NAME"]]
CT = DB.horses.find_one({"aliases": "Ardmore Flyer"})["id"]
KL = DB.horses.find_one({"aliases": "Portlaw Breeze"})["id"]
WORK = DB.channels.find_one({"name": "Work"})["id"]
S = {"msgs": [], "pids": [], "ins": [], "chg_before": DB.charge_candidates.count_documents({}), "tasks_before": DB.tasks.count_documents({})}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    requests.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"}, timeout=30)
    for rid in S.get("srs", []):
        DB.charge_candidates.delete_many({"$or": [{"source.service_request_id": rid}, {"service_request_id": rid}]})
        DB.events.delete_many({"ref.id": rid})
    for iid in S["ins"]:
        occ = [o["id"] for o in DB.administrations.find({"instruction_id": iid}, {"id": 1})]
        DB.jobs.delete_many({"payload.administration_id": {"$in": occ}})
        DB.administrations.delete_many({"instruction_id": iid})
        DB.events.delete_many({"$or": [{"ref.id": {"$in": occ + [iid]}}]})
        DB.treatment_instructions.delete_one({"id": iid})


def post(api, text, reply_to=None, ch=WORK, timeout=150):
    m = api("trainer").post(f"/api/channels/{ch}/messages", json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex, "reply_to": reply_to}).json()
    S["msgs"].append(m["id"])
    p = None
    for _ in range(timeout // 3):
        p = DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})
        if p and p["status"] != "processing":
            break
        time.sleep(3)
    assert p, "no proposal"
    S["pids"].append(p["id"])
    return m, p


def confirm(api, p, idxs, edits=None):
    r = api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": [{"idx": i, "accept": True, "edits": (edits or {}).get(i, {})} for i in idxs]})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- feature flag ----------
class TestFlag:
    def test_me_features(self, api):
        d = api("trainer").get("/api/me").json()
        assert d.get("features", {}).get("tasks") is False

    @pytest.mark.parametrize("m,path", [("get", "/api/tasks"), ("post", "/api/tasks"), ("get", "/api/tasks/x"), ("post", "/api/tasks/x/complete"),
                                        ("get", "/api/task-series"), ("get", "/api/tasks/workload")])
    def test_task_routes_404(self, api, m, path):
        r = getattr(api("trainer"), m)(path, json={})
        assert r.status_code == 404, (path, r.status_code, r.text[:100])

    def test_notifications_hide_task(self, api):
        d = api("trainer").get("/api/notifications").json()
        assert all(not i.get("task_id") for i in d["items"])

    def test_ask_workload(self, api):
        r = api("trainer").post("/api/ask", json={"question": "staff workload"})
        assert r.status_code == 200, r.text
        assert "not part of" in " ".join(r.json()["lines"]).lower()


# ---------- chat instruction flow (AI) ----------
@pytest.mark.skip(reason="Superseded 2026-12-04: V1 silent capture — low-risk items are auto-captured, no confirm cards")
class TestChatV1:
    def test_01_instruction(self, api):
        m, p = post(api, "TEST_ Give Ardmore Flyer two easy days and get the vet to look at his near fore tomorrow")
        S["m1"], S["p1"] = m, p
        types = [i["type"] for i in p["items"]]
        print("ITEMS1", [(i["type"], i.get("title"), i.get("due_local"), i.get("billable")) for i in p["items"]])
        assert not {"task", "task_update", "task_cancel"} & set(types)
        assert "instruction" in types
        for it in p["items"]:
            assert it["billable"] is False and not it.get("assignee_id")
            assert all(h.get("horse_id") == CT for h in it["horses"])
        res = confirm(api, p, [i["idx"] for i in p["items"]])
        assert all(r["ok"] for r in res["results"]), res["results"]
        ins = [r["ref"]["id"] for r, it in zip(res["results"], p["items"]) if it["type"] == "instruction"]
        S["instr"] = ins[0]
        pl = DB.plans.find_one({"id": ins[0]})
        assert pl["status"] == "planned" and pl["planned_for"]
        S["instr_day"] = pl["planned_for"]

    def test_02_dailies_and_horse(self, api):
        pl = DB.plans.find_one({"id": S["instr"]})
        from zoneinfo import ZoneInfo
        from datetime import datetime
        day = datetime.fromisoformat(pl["planned_for"]).astimezone(ZoneInfo("Europe/Dublin")).date().isoformat()
        d = api("trainer").get(f"/api/dailies?date={day}").json()
        rows = [r for c in d["categories"] if c["key"] == "instructions" for r in c["rows"]]
        mine = [r for r in rows if r["ref"].get("plan_id") == S["instr"]]
        assert mine and mine[0]["status"] == "instruction", rows[:3]
        h = api("trainer").get(f"/api/horses/{CT}").json()
        assert S["instr"] in [x["id"] for x in h["yard_instructions"]]
        assert any(e.get("ref", {}).get("id") == S["instr"] for e in h["timeline"])

    def test_03_followup_update(self, api):
        m, p = post(api, "TEST_ vet can't make tomorrow, move that to Monday at 10", reply_to=S["m1"]["id"])
        print("ITEMS2", [(i["type"], i.get("task_ref"), i.get("new_due_local"), i.get("missing")) for i in p["items"]])
        up = [i for i in p["items"] if i["type"] == "instruction_update"]
        assert up and up[0]["task_ref"] == S["instr"] and up[0]["ref_task"]
        n_before = DB.plans.count_documents({"subtype": "instruction", "horse_ids": CT})
        confirm(api, p, [up[0]["idx"]])
        pl = DB.plans.find_one({"id": S["instr"]})
        from zoneinfo import ZoneInfo
        from datetime import datetime
        loc = datetime.fromisoformat(pl["planned_for"]).astimezone(ZoneInfo("Europe/Dublin"))
        assert loc.weekday() == 0 and loc.hour == 10, loc
        assert pl["version"] > 1
        assert DB.plans.count_documents({"subtype": "instruction", "horse_ids": CT}) == n_before

    def test_04_completion_billable(self, api):
        m, p = post(api, "TEST_ Vet scanned Ardmore Flyer near fore this morning, all clear")
        print("ITEMS3", [(i["type"], i.get("task_ref"), i.get("billable"), i.get("charge_hint")) for i in p["items"]])
        ac = [i for i in p["items"] if i["type"] == "activity_completed"]
        assert ac and ac[0]["billable"] is True
        res = confirm(api, p, [ac[0]["idx"]])
        assert res["results"][0]["ok"], res
        cc = list(DB.charge_candidates.find({"source.proposal_id": p["id"]}, {"_id": 0}))
        assert cc and cc[0]["status"] == "potential" and cc[0]["service_code"] == "VET", cc
        print("CHARGE", {k: cc[0].get(k) for k in ("service_code", "amount", "unit_price", "status", "from_chat")})
        pl = DB.plans.find_one({"id": S["instr"]})
        print("INSTR status after completion:", pl["status"], "task_ref:", ac[0].get("task_ref"))
        assert pl["status"] == "reported_done"
        ev = DB.events.find_one({"source.proposal_id": p["id"], "type": "activity.completed"})
        assert ev and ev["summary"].startswith("Done:")
        d = api("trainer").get("/api/dailies").json()
        assert any(r.get("id") == cc[0]["id"] for r in d["accounts"]["from_chats"]), "not in from_chats"

    def test_05_service_request_no_charge(self, api):
        m, p = post(api, "TEST_ can Ted clip Portlaw Breeze on Friday")
        print("ITEMS4", [(i["type"], i.get("service"), i.get("billable")) for i in p["items"]])
        sr = [i for i in p["items"] if i["type"] == "service_request"]
        assert sr and sr[0]["billable"] is False
        # even if client forces billable=true, no charge
        res = confirm(api, p, [sr[0]["idx"]], {sr[0]["idx"]: {"billable": True}})
        assert res["results"][0]["ok"], res
        assert DB.charge_candidates.count_documents({"source.proposal_id": p["id"]}) == 0
        rid = res["results"][0]["ref"]["ids"][0]
        S.setdefault("srs", []).append(rid)
        r = api("trainer").post(f"/api/services/requests/{rid}/complete", json={"outcome": "TEST_ done"})
        assert r.status_code == 200, r.text
        cc = list(DB.charge_candidates.find({"source.service_request_id": rid}, {"_id": 0}))
        print("SR charge", [(c["service_code"], c["status"], c.get("amount")) for c in cc])
        assert cc and cc[0]["status"] != "potential"

    def test_06_cancel(self, api):
        m, p = post(api, "TEST_ Get the vet to look at Ardmore Flyer's off hind on Thursday")
        it = [i for i in p["items"] if i["type"] in ("instruction", "service_request")]
        print("ITEMS5", [(i["type"], i.get("title")) for i in p["items"]])
        inst = [i for i in p["items"] if i["type"] == "instruction"]
        if not inst:
            pytest.skip(f"AI produced {[i['type'] for i in p['items']]} (not instruction) — cannot test cancel on it")
        res = confirm(api, p, [inst[0]["idx"]])
        pid2 = res["results"][0]["ref"]["id"]
        m2, p2 = post(api, "TEST_ forget the vet for Ardmore Flyer", reply_to=m["id"])
        print("ITEMS6", [(i["type"], i.get("task_ref"), i.get("missing")) for i in p2["items"]])
        c = [i for i in p2["items"] if i["type"] == "instruction_cancel"]
        assert c and c[0]["task_ref"] == pid2
        confirm(api, p2, [c[0]["idx"]])
        assert DB.plans.find_one({"id": pid2})["status"] == "cancelled"

    def test_07_ask_instructions(self, api):
        r = api("trainer").post("/api/ask", json={"question": "what instructions are open for Portlaw Breeze?"})
        assert r.status_code == 200, r.text
        txt = " ".join(r.json()["lines"]).lower()
        print("ASK", txt[:400])
        assert "task" not in txt

    def test_08_no_tasks_created(self):
        assert DB.tasks.count_documents({}) == S["tasks_before"]


# ---------- medication alerts without tasks ----------
class TestDoseAlerts:
    def test_activate_creates_jobs_not_tasks(self, api):
        tb = DB.tasks.count_documents({})
        tom = (date.today() + timedelta(days=1)).isoformat()
        body = {"horse_id": CT, "product": "TEST_ Bute", "dose": "2", "unit": "g", "route": "oral", "frequency": "twice daily",
                "times_local": ["08:00", "18:00"], "start_date": tom, "end_date": tom, "prescriber": "TEST_ vet", "reason": "TEST_"}
        r = api("vet").post("/api/treatments", json=body)
        assert r.status_code == 200, r.text
        iid = r.json()["id"]
        S["ins"].append(iid)
        r = api("vet").post(f"/api/treatments/{iid}/activate", json={"version": r.json().get("version")})
        assert r.status_code == 200, r.text
        assert r.json()["occurrences_created"] == 2
        occ = [o["id"] for o in DB.administrations.find({"instruction_id": iid})]
        jt = {j["type"] for j in DB.jobs.find({"payload.administration_id": {"$in": occ}})}
        assert {"dose_due", "dose_unrecorded"} <= jt, jt
        assert DB.tasks.count_documents({}) == tb
        assert all(not o.get("task_id") for o in DB.administrations.find({"instruction_id": iid}))
        S["occ"] = occ[0]

    def test_record_administration(self, api):
        r = api("vet").post(f"/api/administrations/{S['occ']}/record", json={"status": "given", "actual_dose": "2", "unit": "g", "route": "oral",
                                                                              "administered_at": (date.today() + timedelta(days=1)).isoformat() + "T08:00:00+00:00"})
        assert r.status_code == 200, r.text
        assert DB.administrations.find_one({"id": S["occ"]})["status"] == "given"


# ---------- regressions ----------
class TestRegression:
    @pytest.mark.parametrize("path", ["/api/channels", "/api/dailies", f"/api/horses/{CT}", "/api/treatments", "/api/services/requests",
                                      "/api/services/appointments", "/api/racing/races", "/api/trips", "/api/incidents", "/api/accounts/candidates",
                                      "/api/yardman/status", "/api/notifications", "/api/horses"])
    def test_get_ok(self, api, path):
        r = api("trainer").get(path)
        assert r.status_code == 200, (path, r.text[:200])

    def test_dailies_no_task_rows(self, api):
        d = api("trainer").get("/api/dailies").json()
        kinds = {r["kind"] for c in d["categories"] for r in c["rows"]}
        assert "task" not in kinds, kinds
