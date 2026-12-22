# Chats -> Dailies -> Horse profile medication journey. Runs ONLY against the isolated backend (:8002, db test_database_reliability).
#   python scripts/reliability_env.py setup && python scripts/reliability_env.py start
#   cd backend && python -m pytest tests/test_meds_dailies_isolated.py -q
import concurrent.futures as cf
import json
import os
import subprocess
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

ISO = "http://localhost:8002"
TEST_DB = "test_database_reliability"
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
mc = MongoClient(os.environ["MONGO_URL"])
db = mc[TEST_DB]
assert db.name.endswith("_reliability")
DEMO = mc[os.environ["DB_NAME"]].config.find_one({"key": "demo_accounts"})["value"]
PEOPLE = {"trainer": ("trainer", "Henry de Bromhead"), "staff_a": ("yard_staff", "Aoife Murphy"), "barn_a": ("barn_manager", "Siobhán Byrne"),
          "racing": ("racing_office", "Seán Doyle"), "hs": ("pending", "Declan Power")}
T = datetime.now(timezone.utc).astimezone().date()
try:
    from zoneinfo import ZoneInfo
    T = datetime.now(ZoneInfo("Europe/Dublin")).date()
except Exception:
    pass
D = lambda n: (T + timedelta(days=n)).isoformat()
LOG = []


def note(*a):
    LOG.append(" ".join(str(x) for x in a))


@pytest.fixture(scope="module")
def s():
    if requests.get(f"{ISO}/api/health", timeout=5).status_code != 200:
        pytest.skip("isolated backend not running")
    out = {}
    for k, (role, name) in PEOPLE.items():
        uid_ = DEMO[k]
        db.users.update_one({"user_id": uid_}, {"$set": {"user_id": uid_, "id": uid_, "role": role, "name": name, "active": True, "barn_ids": []}}, upsert=True)
        for ch in db.channels.find({"type": "group"}, {"_id": 0, "id": 1}):
            db.memberships.update_one({"channel_id": ch["id"], "user_id": uid_}, {"$setOnInsert": {"id": str(uuid.uuid4()), "channel_id": ch["id"], "user_id": uid_,
                                                                                                  "pinned": False, "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
        jwt = subprocess.check_output(["python", "/app/scripts/demo_token.py", k], text=True).strip()
        se = requests.Session()
        se.headers["Authorization"] = f"Bearer {jwt}"
        out[k] = se
    yield out
    os.makedirs("/app/test_reports", exist_ok=True)
    open("/app/test_reports/meds_journey_log.txt", "w").write("\n".join(LOG) + "\n")


@pytest.fixture(scope="module")
def ctx():
    hs = list(db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).limit(5))
    work = db.channels.find_one({"name": "Work"}, {"_id": 0, "id": 1})["id"]
    return {"h": hs, "cid": work}


def card(se, cid, kind, horses, start, last):
    r = se.post(f"{ISO}/api/channels/{cid}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": kind,
                                                             "entries": [{"horse_id": h["id"], "start_date": start, "last_date": last} for h in horses]})
    assert r.status_code == 200, r.text
    return r.json()


def day(se, d):
    r = se.get(f"{ISO}/api/meds/day", params={"date": d})
    assert r.status_code == 200, r.text
    return r.json()


def rows(dv, key=None):
    return [r for s_ in dv["sections"] if key in (None, s_["key"]) for r in s_["rows"]]


def confirm(se, ins, d, status="given", cid=None, at=None, reason=None):
    return se.post(f"{ISO}/api/meds/confirm", json={"client_id": cid or f"TEST_{uuid.uuid4()}", "instruction_id": ins, "date": d, "status": status,
                                                    "administered_at": at, "reason": reason})


class TestJourney:
    def test_01_henry_issues_course_in_chat(self, s, ctx):
        m = card(s["trainer"], ctx["cid"], "peptizole", ctx["h"][:3], D(0), D(7))
        assert m["kind"] == "structured" and all(e["status"] == "saved" for e in m["structured"]["entries"])  # the chat card works as before
        ctx["msg"] = m["id"]
        ins = list(db.treatment_instructions.find({"source.message_id": m["id"]}, {"_id": 0}))
        assert len(ins) == 3 and all(i["course"]["status"] == "scheduled" and i["course"]["issued_by_name"] == "Henry de Bromhead" for i in ins)
        ctx["ins"] = {i["horse_id"]: i["id"] for i in ins}
        note("1. Henry posted a Peptizole card for", ", ".join(h["name"] for h in ctx["h"][:3]), f"{D(0)} to {D(7)}; 3 courses scheduled")

    def test_02_starters_continuing_finishers(self, s, ctx):
        a = rows(day(s["staff_a"], D(0)), "peptizole_starters")
        assert {r["horse"]["id"] for r in a} == {h["id"] for h in ctx["h"][:3]}
        assert all(r["state"] == "due" and r["day_no"] == 1 and r["total"] == 8 and r["author"] == "Henry de Bromhead" and r["source"]["message_id"] == ctx["msg"] for r in a)
        assert len(rows(day(s["staff_a"], D(3)), "peptizole_continuing")) == 3
        f = rows(day(s["staff_a"], D(7)), "peptizole_finishers")
        assert len(f) == 3 and all(r["state"] == "scheduled" and not r["can_confirm"] for r in f)
        assert not rows(day(s["staff_a"], D(8))) and not rows(day(s["staff_a"], D(-1)))
        note(f"2. Dailies {D(0)}: 3 Peptizole Starters (due); {D(3)}: 3 Continuing; {D(7)}: 3 Finishers (scheduled); {D(8)} and {D(-1)}: none")

    def test_03_staff_confirms_one_horse(self, s, ctx):
        h0 = ctx["h"][0]
        at = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
        r = confirm(s["staff_a"], ctx["ins"][h0["id"]], D(0), at=at)
        assert r.status_code == 200, r.text
        a = db.administrations.find_one({"instruction_id": ctx["ins"][h0["id"]], "med_key": {"$type": "string"}}, {"_id": 0})
        assert a["horse_id"] == h0["id"] and a["medication"] == "peptizole" and a["scheduled_date"] == D(0) and a["status"] == "given"
        assert a["administered_at"] == at and a["confirmed_by_name"] == "Aoife Murphy" and a["administered_by"] == DEMO["staff_a"] and a["source"]["message_id"] == ctx["msg"]
        others = [r_ for r_ in rows(day(s["staff_a"], D(0))) if r_["horse"]["id"] != h0["id"]]
        assert all(r_["state"] == "due" for r_ in others)  # never ticked automatically
        note(f"3. Aoife ticked {h0['name']} for {D(0)}: record {a['id']} keeps horse, medication, instruction, scheduled day, time given, name, user id and chat message")

    def test_04_horse_profile_history(self, s, ctx):
        h0 = ctx["h"][0]
        hd = s["trainer"].get(f"{ISO}/api/horses/{h0['id']}").json()
        t = next(x for x in hd["treatments"] if x["id"] == ctx["ins"][h0["id"]])
        log = t["course_log"]
        assert log["status"] == "scheduled" and log["given"] == 1 and log["issued_by_name"] == "Henry de Bromhead"
        d0 = next(x for x in log["days"] if x["date"] == D(0))
        assert d0["state"] == "given" and d0["adm"]["by_name"] == "Aoife Murphy"
        assert next(x for x in log["days"] if x["date"] == D(3))["state"] == "scheduled"
        note(f"4. {h0['name']} profile: course instructed by Henry, {D(0)} 'Administration confirmed · Aoife Murphy', later days 'Scheduled'")

    def test_05_second_staff_sees_it(self, s, ctx):
        h0 = ctx["h"][0]
        r = next(x for x in rows(day(s["barn_a"], D(0))) if x["horse"]["id"] == h0["id"])
        assert r["state"] == "given" and r["adm"]["by_name"] == "Aoife Murphy" and r["given"] == 1
        note(f"5. Siobhán (second staff member) sees {h0['name']} given by Aoife Murphy")

    def test_06_repeats_and_simultaneous_never_duplicate(self, s, ctx):
        h1 = ctx["h"][1]
        ins = ctx["ins"][h1["id"]]
        cid = f"TEST_{uuid.uuid4()}"
        assert confirm(s["staff_a"], ins, D(0), cid=cid).status_code == 200
        r2 = confirm(s["staff_a"], ins, D(0), cid=cid)
        assert r2.status_code == 200 and r2.json()["repeat"] is True
        with cf.ThreadPoolExecutor(6) as ex:
            rs = list(ex.map(lambda i: confirm(s["barn_a" if i % 2 else "staff_a"], ins, D(0)), range(6)))  # racing office no longer confirms medication (2026-12-21)
        assert all(r.status_code == 409 for r in rs), [r.status_code for r in rs]
        assert db.administrations.count_documents({"instruction_id": ins, "med_key": {"$type": "string"}}) == 1
        h2 = ctx["h"][2]
        with cf.ThreadPoolExecutor(6) as ex:
            rs = list(ex.map(lambda i: confirm(s["barn_a" if i % 2 else "staff_a"], ctx["ins"][h2["id"]], D(0)), range(6)))
        assert sorted(r.status_code for r in rs) == [200] + [409] * 5, [r.status_code for r in rs]
        assert db.administrations.count_documents({"instruction_id": ctx["ins"][h2["id"]], "med_key": {"$type": "string"}}) == 1
        note("6. Same tick sent twice -> one record; 6 ticks at the same moment by two people -> exactly one saved, 5 told 'Already recorded by …'")

    def test_07_offline_tick_keeps_original_time(self, s, ctx):
        h2 = ctx["h"][2]
        ins = ctx["ins"][h2["id"]]
        a = db.administrations.find_one({"instruction_id": ins, "med_key": {"$type": "string"}}, {"_id": 0})
        fix = s["trainer"].post(f"{ISO}/api/meds/administrations/{a['id']}/correct", json={"reason": "TEST ticked the wrong horse"})
        assert fix.status_code == 200, fix.text
        kept = db.administrations.find_one({"id": a["id"]}, {"_id": 0})
        assert kept["status"] == "corrected" and kept["correction"]["by_name"] == "Henry de Bromhead" and kept["confirmed_by_name"]  # never deleted
        offline_at = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        cid = f"TEST_{uuid.uuid4()}"
        r = confirm(s["staff_a"], ins, D(0), cid=cid, at=offline_at)
        assert r.status_code == 200 and r.json()["administration"]["administered_at"] == offline_at
        assert confirm(s["staff_a"], ins, D(0), cid=cid, at=offline_at).json()["repeat"] is True  # the phone retries after signal returns
        assert db.administrations.count_documents({"instruction_id": ins}) == 2 and db.administrations.count_documents({"instruction_id": ins, "med_key": {"$type": "string"}}) == 1
        note("7. Mistaken tick corrected by Henry (original kept, marked corrected); a tick made 2 hours earlier without signal synced with its original time, once")

    def test_08_amend_last_day(self, s, ctx):
        h0 = ctx["h"][0]
        ins = ctx["ins"][h0["id"]]
        r = s["trainer"].post(f"{ISO}/api/meds/courses/{ins}/amend", json={"start_date": D(0), "last_date": D(9), "reason": "TEST extend two days"})
        assert r.status_code == 200, r.text
        assert h0["id"] not in {x["horse"]["id"] for x in rows(day(s["staff_a"], D(7)), "peptizole_finishers")}
        assert h0["id"] in {x["horse"]["id"] for x in rows(day(s["staff_a"], D(7)), "peptizole_continuing")}
        assert h0["id"] in {x["horse"]["id"] for x in rows(day(s["staff_a"], D(9)), "peptizole_finishers")}
        assert next(x for x in rows(day(s["staff_a"], D(0))) if x["horse"]["id"] == h0["id"])["state"] == "given"  # history kept
        h = db.treatment_instructions.find_one({"id": ins})["course"]["history"]
        assert h[0]["action"] == "issued" and h[-1]["action"] == "amended" and h[-1]["from"]["last_date"] == D(7)
        note(f"8. Henry changed {h0['name']} last day {D(7)} -> {D(9)}: finisher moved to {D(9)}, {D(7)} now continuing, {D(0)} tick kept, audit: issued -> amended")

    def test_09_cancel_keeps_history(self, s, ctx):
        h0 = ctx["h"][0]
        ins = ctx["ins"][h0["id"]]
        assert s["trainer"].post(f"{ISO}/api/meds/courses/{ins}/cancel", json={"reason": "TEST vet stopped it"}).status_code == 200
        assert next(x for x in rows(day(s["staff_a"], D(0))) if x["horse"]["id"] == h0["id"])["state"] == "given"
        assert h0["id"] not in {x["horse"]["id"] for x in rows(day(s["staff_a"], D(1)))}
        assert h0["id"] not in {x["horse"]["id"] for x in rows(day(s["staff_a"], D(9)))}
        log = next(x for x in s["trainer"].get(f"{ISO}/api/horses/{h0['id']}").json()["treatments"] if x["id"] == ins)["course_log"]
        assert log["status"] == "cancelled" and [d["date"] for d in log["days"]] == [D(0)] and log["days"][0]["state"] == "given"
        note(f"9. Henry cancelled {h0['name']}'s course: future days gone, the {D(0)} administration still shown on Dailies and the horse profile")

    def test_10_permissions(self, s, ctx):
        h1 = ctx["h"][1]
        ins = ctx["ins"][h1["id"]]
        assert s["staff_a"].post(f"{ISO}/api/meds/courses/{ins}/amend", json={"start_date": D(0), "last_date": D(3)}).status_code == 403
        assert s["staff_a"].post(f"{ISO}/api/meds/courses/{ins}/cancel", json={"reason": "TEST"}).status_code == 403
        assert s["racing"].post(f"{ISO}/api/meds/courses/{ins}/cancel", json={"reason": "TEST"}).status_code == 403
        assert confirm(s["hs"], ins, D(0)).status_code == 403  # awaiting approval
        assert confirm(s["staff_a"], ins, D(3)).status_code == 422  # a future day can't be ticked
        m = card(s["staff_a"], ctx["cid"], "antepsin", [ctx["h"][3]], D(0), D(2))
        assert m["structured"]["entries"][0]["status"] == "saved"  # yard staff's card still posts as before
        i = db.treatment_instructions.find_one({"source.message_id": m["id"]}, {"_id": 0})
        assert i["course"]["status"] == "not_scheduled" and ctx["h"][3]["id"] not in {x["horse"]["id"] for x in rows(day(s["staff_a"], D(0)))}
        assert s["barn_a"].post(f"{ISO}/api/meds/courses/{ins}/amend", json={"start_date": D(0), "last_date": D(7)}).status_code == 200  # barn manager may
        note("10. Yard staff / racing office cannot change or cancel (403); unapproved user cannot tick (403); future day cannot be ticked (422); "
             "yard staff's Antepsin card posts but is not scheduled; barn manager can amend")

    def test_11_overlap_flagged_and_exact_duplicate(self, s, ctx):
        h1 = ctx["h"][1]
        card(s["trainer"], ctx["cid"], "peptizole", [h1], D(0), D(7))  # same horse, same dates
        dup = db.treatment_instructions.find_one({"horse_id": h1["id"], "course.status": "duplicate"}, {"_id": 0})
        assert dup and dup["course"]["duplicate_of"] == ctx["ins"][h1["id"]]
        card(s["trainer"], ctx["cid"], "peptizole", [h1], D(2), D(4))  # overlapping, different dates
        rs = [x for x in rows(day(s["staff_a"], D(3))) if x["horse"]["id"] == h1["id"]]
        assert len(rs) == 2 and all(x["conflict"] and not x["can_confirm"] for x in rs)
        assert len([x for x in rows(day(s["staff_a"], D(1))) if x["horse"]["id"] == h1["id"]]) == 1
        note(f"11. Same course sent twice -> second marked duplicate (not scheduled); overlapping course for {h1['name']} -> both flagged 'overlap — check' on {D(3)}, ticking blocked")

    def test_12_not_given_and_antepsin(self, s, ctx):
        h4 = ctx["h"][4]
        card(s["vet"] if "vet" in s else s["trainer"], ctx["cid"], "antepsin", [h4], D(-2), D(0))
        past = rows(day(s["staff_a"], D(-1)), "antepsin_continuing")
        assert len(past) == 1 and past[0]["state"] == "not_confirmed"
        ins = past[0]["instruction_id"]
        assert confirm(s["staff_a"], ins, D(-1), status="not_given", reason="TEST horse off feed").status_code == 200
        r = rows(day(s["barn_a"], D(-1)), "antepsin_continuing")[0]
        assert r["state"] == "not_given" and r["adm"]["reason"] == "TEST horse off feed"
        assert rows(day(s["staff_a"], D(-2)), "antepsin_starters")[0]["state"] == "not_confirmed"
        assert rows(day(s["staff_a"], D(0)), "antepsin_finishers")[0]["state"] == "due"
        note(f"12. Antepsin {D(-2)}–{D(0)} for {h4['name']}: {D(-2)} 'not confirmed', {D(-1)} reported 'not given' with reason, {D(0)} finisher due")
