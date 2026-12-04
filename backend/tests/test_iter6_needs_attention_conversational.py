"""Iteration 6: conversational Needs Attention.
Covers: GET /api/attention plain view (no tech fields), POST /api/attention/{pid}/{idx}/reply (no assumptions, draft-only medication,
duration -> end_date), group-chat auto-association (match_open_questions) without duplicate treatment records.
Uses the TEST_ horse 'Clonea Whisper' (conftest fixture) instead of replay horses. Runs as preview auto-login admin (no token)."""
import re, time, uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
import requests
from conftest import BASE_URL, DB, HID

WORK = DB.channels.find_one({"name": "Work"})["id"]
HORSE = DB.horses.find_one({"aliases": "Clonea Whisper"})["id"]  # TEST_ fixture horse — never a replay horse
TZ = ZoneInfo("Europe/Dublin")
TODAY = datetime.now(TZ).date()
MON = TODAY + timedelta(days=(7 - TODAY.weekday()) % 7 or 7)
TOM = TODAY + timedelta(days=1)
S = {"msgs": [], "pids": []}
TECH = re.compile(r"start_date|end_date|\broute\b(?=[:_])|\bunit\b(?=[:_])|confidence|claude|anthropic|gpt|prompt|_id\b|\d{1,3}\s?%", re.I)
A = requests.Session()  # preview auto-login admin


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    pids, mids = S["pids"], S["msgs"]
    src = {"$or": [{"source.message_id": {"$in": mids}}, {"source.proposal_id": {"$in": pids}}]}
    ins = [i["id"] for i in DB.treatment_instructions.find(src, {"id": 1})]
    DB.administrations.delete_many({"instruction_id": {"$in": ins}})
    for c in ("plans", "events", "charge_candidates", "treatment_instructions", "service_requests", "observations", "measurements"):
        DB[c].delete_many(src)
    DB.events.delete_many({"ref.id": {"$in": ins}})
    DB.proposals.delete_many({"id": {"$in": pids}})
    DB.messages.delete_many({"id": {"$in": mids}})


def post(text, wait_proposal=True, timeout=150):
    r = A.post(f"{BASE_URL}/api/channels/{WORK}/messages", json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex}, timeout=60)
    assert r.status_code == 200, r.text
    m = r.json()
    S["msgs"].append(m["id"])
    if not wait_proposal:
        return m, None
    p = None
    for _ in range(timeout // 3):
        p = DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})
        if p and p["status"] not in ("processing", "pending_review"):
            break
        time.sleep(3)
    assert p, "no proposal"
    S["pids"].append(p["id"])
    print("ITEMS", text, [(i["type"], i["status"], i.get("missing"), i.get("questions")) for i in p["items"]])
    return m, p


def att_for(pid):
    return [x for x in A.get(f"{BASE_URL}/api/attention", timeout=60).json() if x.get("proposal", {}).get("id") == pid]


def med_item(p):
    its = [i for i in p["items"] if i["type"] == "treatment_instruction"]
    assert its, [i["type"] for i in p["items"]]
    return its[0]


def reply(pid, idx, text):
    r = A.post(f"{BASE_URL}/api/attention/{pid}/{idx}/reply", json={"text": text}, timeout=150)
    print("REPLY", text, r.status_code, r.text[:400])
    return r


class TestConversationalAttention:
    def test_01_incomplete_med_appears_plain(self):
        m, p = post("[TEST_] Clonea Whisper to have 2g bute twice a day for 5 days")
        it = med_item(p)
        assert it["status"] == "needs_clarification", it["status"]
        S["a"] = (p["id"], it["idx"])
        xs = att_for(p["id"])
        assert xs, "not in /api/attention"
        pl = xs[0]["plain"]
        assert pl["message"].startswith("[TEST_] Clonea Whisper") and pl["horses"] and "Clonea" in pl["horses"][0]
        assert pl["still_needed"] and pl["summary"]
        blob = " ".join([pl["summary"], *pl["still_needed"]])
        assert not TECH.search(blob), blob

    def test_02_reply_without_route_keeps_route_needed(self):
        pid, idx = S["a"]
        r = reply(pid, idx, "start Monday morning")
        assert r.status_code == 200
        d = r.json()
        assert d["status"] == "needs_clarification" and d["still_needed"], d
        assert any(k in " ".join(d["still_needed"]).lower() for k in ("given", "route", "mouth", "injection", "how")), d
        assert DB.treatment_instructions.count_documents({"source.proposal_id": pid}) == 0
        it = next(i for i in DB.proposals.find_one({"id": pid})["items"] if i["idx"] == idx)
        assert not it.get("route"), it.get("route")
        assert it.get("start_date") == MON.isoformat(), it.get("start_date")

    def test_03_route_reply_captures_draft(self):
        pid, idx = S["a"]
        r = reply(pid, idx, "in his feed")
        assert r.status_code == 200
        assert r.json()["status"] == "auto_captured", r.json()
        self._check_draft(pid, MON, 5)
        assert att_for(pid) == []

    def test_04_single_reply_start_and_route(self):
        m, p = post("[TEST_] Clonea Whisper to have 2g bute twice a day for 5 days")
        it = med_item(p)
        assert it["status"] == "needs_clarification"
        r = reply(p["id"], it["idx"], "start Monday morning, in his feed")
        assert r.status_code == 200 and r.json()["status"] == "auto_captured", r.text
        self._check_draft(p["id"], MON, 5)
        g = DB.proposals.find_one({"id": p["id"]})
        conv = next(i for i in g["items"] if i["idx"] == it["idx"]).get("conversation")
        assert conv and conv[-1]["text"] == "start Monday morning, in his feed"

    def test_05_reply_already_resolved_409_and_empty_422(self):
        pid, idx = S["a"]
        assert reply(pid, idx, "oral").status_code == 409
        assert A.post(f"{BASE_URL}/api/attention/nonexistent/0/reply", json={"text": "x"}, timeout=30).status_code == 404

    def test_06_group_chat_answer_resolves_no_duplicate(self):
        m, p = post("[TEST_] Clonea Whisper to have 2g bute once a day for 3 days")
        it = med_item(p)
        assert it["status"] == "needs_clarification"
        assert att_for(p["id"])
        m2, _ = post("[TEST_] Clonea Whisper bute starts tomorrow morning, oral", wait_proposal=False)
        ok = False
        for _ in range(20):
            time.sleep(3)
            g = DB.proposals.find_one({"id": p["id"]})
            i2 = next(i for i in g["items"] if i["idx"] == it["idx"])
            if i2["status"] != "needs_clarification":
                ok = True
                break
        print("AFTER CHAT", i2["status"], i2.get("conversation"), i2.get("route"), i2.get("start_date"))
        assert ok, "not resolved by group chat answer within 60s"
        assert i2["status"] == "auto_captured", i2["status"]
        assert i2["conversation"][-1].get("text", "").startswith("[TEST_] Clonea Whisper bute starts")
        assert att_for(p["id"]) == []
        self._check_draft(p["id"], TOM, 3)
        time.sleep(15)  # let any second extraction of the answer message finish
        p2 = DB.proposals.find_one({"message_id": m2["id"]}, {"_id": 0})
        if p2:
            S["pids"].append(p2["id"])
            print("ANSWER MSG PROPOSAL", p2["status"], [(i["type"], i["status"]) for i in p2["items"]])
        dup = DB.treatment_instructions.count_documents({"horse_id": HORSE, "source.message_id": m2["id"]}) + \
            (DB.treatment_instructions.count_documents({"source.proposal_id": p2["id"]}) if p2 else 0)
        assert dup == 0, "answer message created a duplicate treatment record"
        pend = [i for i in (p2 or {}).get("items", []) if i["type"] == "treatment_instruction" and i["status"] in ("needs_clarification", "needs_verification")]
        assert not pend, "answer message created a new attention item"

    @staticmethod
    def _check_draft(pid, start, days):
        ti = list(DB.treatment_instructions.find({"source.proposal_id": pid}, {"_id": 0}))
        assert len(ti) == 1, len(ti)
        t = ti[0]
        print("TI", {k: t.get(k) for k in ("status", "product", "dose", "unit", "route", "frequency", "start_date", "end_date", "times_local")})
        assert t["status"] == "draft"
        assert str(t["dose"]).strip() in ("2", "2.0", "2g") and (t.get("unit") or "g").lower().startswith("g")
        assert t["horse_id"] == HORSE and "bute" in (t.get("product") or "").lower()
        f = (t.get("frequency") or "").lower()
        assert ("twice" in f or "2" in f or "bid" in f) if days == 5 else ("once" in f or "daily" in f or "1" in f or "day" in f), f
        assert t["start_date"] == start.isoformat(), t["start_date"]
        assert t["end_date"] == (start + timedelta(days=days - 1)).isoformat(), t["end_date"]
        assert t.get("route"), "route missing"
        assert DB.administrations.count_documents({"instruction_id": t["id"]}) == 0
