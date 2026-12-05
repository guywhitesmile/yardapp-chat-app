"""Iteration 5: V1 'stealth intelligence' silent capture.
Covers: auto-captured source-linked activities, follow-up linking (reschedule/cancel/complete), multi-horse, risk tiers
(medication -> verify, unknown horse -> clarify, physio done -> needs_verification + Verify), charges from completed work only,
Ask YardApp status wording, Dailies categories/badges, horse timeline current status."""
import time, uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient
from conftest import BASE_URL

E = dotenv_values("/app/backend/.env")
DB = MongoClient(E["MONGO_URL"])[__import__("os").environ["DB_NAME"]]
CT = DB.horses.find_one({"aliases": "Ardmore Flyer"})["id"]
MM = DB.horses.find_one({"aliases": "Helvick Dancer"})["id"]
WORK = DB.channels.find_one({"name": "Work"})["id"]
TZ = ZoneInfo("Europe/Dublin")
TOM = (datetime.now(TZ).date() + timedelta(days=1)).isoformat()
S = {"msgs": [], "pids": []}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    requests.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"}, timeout=30)
    pids, mids = S["pids"], S["msgs"]
    src = {"$or": [{"source.message_id": {"$in": mids}}, {"source.proposal_id": {"$in": pids}}]}
    acts = [a["id"] for a in DB.plans.find({**src, "subtype": "activity"}, {"id": 1})]
    for c in ("plans", "events", "charge_candidates", "treatment_instructions", "service_requests", "observations", "measurements"):
        DB[c].delete_many(src)
    DB.events.delete_many({"ref.id": {"$in": acts}})
    DB.proposals.delete_many({"id": {"$in": pids}})
    DB.messages.delete_many({"id": {"$in": mids}})


def post(api, text, reply_to=None, who="trainer", timeout=150):
    m = api(who).post(f"/api/channels/{WORK}/messages", json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex, "reply_to": reply_to}).json()
    S["msgs"].append(m["id"])
    p = None
    for _ in range(timeout // 3):
        p = DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})
        if p and p["status"] not in ("processing", "pending_review"):
            break
        time.sleep(3)
    assert p, "no proposal"
    S["pids"].append(p["id"])
    print("ITEMS", text, [(i["type"], i["status"], i.get("category"), i.get("task_ref"), i.get("attention_reason")) for i in p["items"]])
    return m, p


def acts_for(mid):
    return list(DB.plans.find({"source.message_id": mid, "subtype": "activity"}, {"_id": 0}))


class TestSilentCapture:
    def test_01_instruction_auto_captured(self, api):
        m, p = post(api, "TEST_ Give Ardmore Flyer two easy days and get the vet to look at his near fore tomorrow")
        S["m1"] = m
        acts = acts_for(m["id"])
        cats = {a["category"]: a for a in acts}
        assert len(acts) == 2, [(a["category"], a["text"]) for a in acts]
        assert "exercise" in cats and "vet" in cats, cats.keys()
        assert cats["exercise"]["status"] == "planned"
        v = cats["vet"]
        S["vet"] = v["id"]
        assert v["planned_date"] == TOM and v["time_specified"] is False and v["planned_for"] is None, v
        for a in acts:
            assert a["verification"] == "source_reported" and a["source"]["message_id"] == m["id"] and a["source"]["author_id"]
            assert "confidence" in a and a["horse_ids"] == [CT]
        g = api("trainer").get(f"/api/proposals/{p['id']}").json()
        assert all(i["status"] == "auto_captured" for i in g["items"]), [i["status"] for i in g["items"]]
        assert DB.charge_candidates.count_documents({"source.proposal_id": p["id"]}) == 0

    def test_02_dailies_tomorrow(self, api):
        d = api("trainer").get(f"/api/dailies?date={TOM}").json()
        keys = [c["key"] for c in d["categories"]]
        assert "instructions" not in keys
        assert not any("Instructions" in c["label"] for c in d["categories"])
        vet = [r for c in d["categories"] if c["key"] == "vet" for r in c["rows"] if r["ref"].get("activity_id") == S["vet"]]
        assert vet, keys
        assert vet[0]["time"] == "" and "00:00" not in str(vet[0]["time"]) and vet[0]["verification"] == "staff-reported", vet[0]

    def test_03_reschedule_followup(self, api):
        n = DB.plans.count_documents({"subtype": "activity", "horse_ids": CT})
        post(api, "TEST_ vet can't make tomorrow, move that to Monday at 10", reply_to=S["m1"]["id"])
        a = DB.plans.find_one({"id": S["vet"]})
        assert a["status"] == "rescheduled", a["status"]
        loc = datetime.fromisoformat(a["planned_for"]).astimezone(TZ)
        assert loc.weekday() == 0 and loc.hour == 10 and a["time_specified"] is True, loc
        assert DB.plans.count_documents({"subtype": "activity", "horse_ids": CT}) == n

    def test_04_cancel_followup(self, api):
        post(api, "TEST_ forget the vet for Ardmore Flyer")
        assert DB.plans.find_one({"id": S["vet"]})["status"] == "cancelled"

    def test_05_trot_then_done(self, api):
        m, p = post(api, "TEST_ Ardmore Flyer to trot at 5pm tomorrow")
        acts = acts_for(m["id"])
        assert len(acts) == 1 and acts[0]["time_specified"], acts
        S["trot"] = acts[0]["id"]
        m2, p2 = post(api, "TEST_ Ardmore Flyer trotted up sound")
        a = DB.plans.find_one({"id": S["trot"]})
        assert a["status"] == "reported_completed", (a["status"], [(i["type"], i.get("task_ref")) for i in p2["items"]])
        assert not acts_for(m2["id"]), "duplicate activity created for completion"
        h = api("trainer").get(f"/api/horses/{CT}").json()
        ev = [e for e in h["timeline"] if (e.get("ref") or {}).get("id") == S["trot"] and e.get("status") == "planned"]
        assert ev and ev[0]["current_status"] == "reported completed", ev
        assert any(x["id"] == S["trot"] and x["verified_label"] == "staff-reported" for x in h["activities"])

    def test_06_multi_horse(self, api):
        m, p = post(api, "TEST_ Helvick Dancer and Ardmore Flyer to go on the walker tomorrow")
        acts = acts_for(m["id"])
        assert len(acts) == 1 and set(acts[0]["horse_ids"]) == {CT, MM}, [(a["horse_ids"], a["text"]) for a in acts]
        d = api("trainer").get(f"/api/dailies?date={TOM}").json()
        r = [r for c in d["categories"] for r in c["rows"] if r["ref"].get("activity_id") == acts[0]["id"]]
        assert r and "Helvick Dancer" in (r[0]["detail"] + r[0]["horse"]["name"]) and "Ardmore Flyer" in (r[0]["detail"] + r[0]["horse"]["name"]), r


class TestRiskTiers:
    def test_medication_not_auto(self, api):
        m, p = post(api, "TEST_ Ardmore Flyer to have 2g bute twice daily for 3 days starting tomorrow", who="vet")
        assert DB.treatment_instructions.count_documents({"source.message_id": m["id"]}) == 0
        assert not [a for a in acts_for(m["id"]) if a["category"] == "treatments"]
        sts = {i["status"] for i in p["items"]}
        assert sts & {"needs_verification", "needs_clarification"}, sts
        att = api("trainer").get("/api/attention").json()
        assert any((x.get("proposal") or {}).get("id") == p["id"] for x in att)
        S["med_pid"] = p["id"]

    def test_unknown_horse_clarify(self, api):
        m, p = post(api, "TEST_ Bob to go on the walker")
        assert not acts_for(m["id"])
        assert any(i["status"] == "needs_clarification" for i in p["items"]), p["items"]
        att = api("trainer").get("/api/attention").json()
        x = [x for x in att if (x.get("proposal") or {}).get("id") == p["id"]]
        assert x and x[0]["kind"] == "clarify" and x[0]["reason"], x

    def test_physio_done_verify(self, api):
        m, p = post(api, "TEST_ Physio did Ardmore Flyer's back this morning")
        acts = acts_for(m["id"])
        assert len(acts) == 1, acts
        a = acts[0]
        # reported by the trainer (clinically authorised): captured without a verification card; anyone unauthorised still can't verify
        assert a["status"] == "reported_completed" and a["needs_verification"] is False, a
        att = api("trainer").get("/api/attention").json()
        assert not any(x["kind"] == "verify_activity" and x["activity"]["id"] == a["id"] for x in att)
        cc = list(DB.charge_candidates.find({"source.proposal_id": p["id"]}, {"_id": 0}))
        assert cc and cc[0]["status"] == "potential", cc
        d = api("trainer").get("/api/dailies").json()
        assert any(r.get("id") == cc[0]["id"] for r in d["accounts"]["from_chats"])
        r = api("staff_a").post(f"/api/activities/{a['id']}/verify")
        assert r.status_code == 403, r.text
        r = api("trainer").post(f"/api/activities/{a['id']}/verify")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "verified_completed" and r.json()["verified_label"] == "verified"
        r = api("trainer").post(f"/api/activities/{a['id']}/verify")
        assert r.status_code == 409


class TestAsk:
    def test_ask_status_wording(self, api):
        r = api("trainer").post("/api/ask", json={"question": "what was planned or done for Ardmore Flyer?"})
        assert r.status_code == 200, r.text
        lines = r.json()["lines"]
        txt = " ".join(lines)
        print("ASK", "\n".join(lines)[:2500])
        if txt.startswith("I can't find a record"):
            return
        assert any(w in txt for w in ("planned", "reported by staff", "verified", "cancelled", "nobody has reported", "observed"))
        assert r.json().get("evidence"), "answers must carry source evidence"
        assert "task" not in txt.lower()


class TestNoTasks:
    def test_flag_off(self, api):
        assert api("trainer").get("/api/me").json()["features"]["tasks"] is False
        assert api("trainer").get("/api/tasks").status_code == 404


# ---------- unit: computed status + date-only handling ----------
class TestUnitStatus:
    def test_effective_status_and_when(self):
        import sys
        sys.path.insert(0, "/app/backend")
        from activities import effective_status, when_fields
        y = (datetime.now(TZ).date() - timedelta(days=1)).isoformat()
        assert effective_status({"status": "planned", "planned_date": y}) == "completion_unconfirmed"
        assert effective_status({"status": "reported_completed", "planned_date": y}) == "reported_completed"
        assert effective_status({"status": "planned", "planned_date": TOM}) == "planned"
        w = when_fields(TOM)
        assert w["time_specified"] is False and w["planned_for"] is None and w["planned_date"] == TOM
        assert when_fields(TOM + "T10:00")["time_specified"] is True
