# Antibiotics + Leavers chat categories, tubes on med ticks, 'Continuers' label. Runs ONLY against the isolated backend (:8002, db test_database_reliability).
#   python scripts/meds_seed_isolated.py   (fresh seed)  then  cd backend && python -m pytest tests/test_antibiotics_leavers_tubes_isolated.py -q -p no:xdist
import os
import subprocess
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

ISO = "http://localhost:8002"
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
mc = MongoClient(os.environ["MONGO_URL"])
db = mc["test_database_reliability"]
assert db.name.endswith("_reliability")
DEMO = mc[os.environ["DB_NAME"]].config.find_one({"key": "demo_accounts"})["value"]
PEOPLE = {"trainer": ("trainer", "Henry de Bromhead"), "staff_a": ("yard_staff", "Aoife Murphy"), "racing": ("racing_office", "Seán Doyle")}
T = datetime.now(ZoneInfo("Europe/Dublin")).date()
D = lambda n: (T + timedelta(days=n)).isoformat()


@pytest.fixture(scope="module")
def s():
    if requests.get(f"{ISO}/api/health", timeout=5).status_code != 200:
        pytest.skip("isolated backend not running")
    out = {}
    for k, (role, name) in PEOPLE.items():
        u = DEMO[k]
        db.users.update_one({"user_id": u}, {"$set": {"user_id": u, "id": u, "role": role, "name": name, "active": True, "barn_ids": []}}, upsert=True)
        for ch in db.channels.find({"type": "group"}, {"_id": 0, "id": 1}):
            db.memberships.update_one({"channel_id": ch["id"], "user_id": u}, {"$setOnInsert": {"id": str(uuid.uuid4()), "channel_id": ch["id"], "user_id": u,
                                                                                              "pinned": False, "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
        se = requests.Session()
        se.headers["Authorization"] = "Bearer " + subprocess.check_output(["python", "/app/scripts/demo_token.py", k], text=True).strip()
        out[k] = se
    return out


@pytest.fixture(scope="module")
def ctx():
    used = {i["horse_id"] for i in db.treatment_instructions.find({"course": {"$exists": True}}, {"horse_id": 1})}
    used |= {e["horse_id"] for e in db.structured_entries.find({"type": "leavers"}, {"horse_id": 1})}
    hs = [h for h in db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}) if h["id"] not in used][:6]
    assert len(hs) == 6
    return {"h": hs, "cid": db.channels.find_one({"name": "Work"}, {"_id": 0, "id": 1})["id"]}


def post(se, cid, kind, entries):
    return se.post(f"{ISO}/api/channels/{cid}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": kind, "entries": entries})


def day(se, d):
    r = se.get(f"{ISO}/api/meds/day", params={"date": d})
    assert r.status_code == 200, r.text
    return r.json()


def rows(dv, key):
    return [r for x in dv["sections"] if x["key"] == key for r in x["rows"]]


def confirm(se, ins, d, tubes=None):
    b = {"client_id": f"TEST_{uuid.uuid4()}", "instruction_id": ins, "date": d, "status": "given"}
    if tubes is not None:
        b["tubes"] = tubes
    return se.post(f"{ISO}/api/meds/confirm", json=b)


class TestAntibiotics:
    def test_validation(self, s, ctx):
        h = ctx["h"][0]
        assert post(s["trainer"], ctx["cid"], "antibiotics", [{"horse_id": h["id"], "start_date": D(0), "last_date": D(2)}]).status_code == 422
        assert post(s["trainer"], ctx["cid"], "antibiotics", [{"horse_id": h["id"], "start_date": D(0), "last_date": D(2), "product": "Penicillin"}]).status_code == 422
        assert post(s["trainer"], ctx["cid"], "antibiotics", [{"horse_id": h["id"], "start_date": D(2), "last_date": D(0), "product": "Doxivet"}]).status_code == 422

    def test_two_horses_two_antibiotics(self, s, ctx):
        a, b = ctx["h"][0], ctx["h"][1]
        r = post(s["trainer"], ctx["cid"], "antibiotics", [{"horse_id": a["id"], "start_date": D(0), "last_date": D(2), "product": "Doxivet", "note": "TEST_note"},
                                                           {"horse_id": b["id"], "start_date": D(0), "last_date": D(2), "product": "Baytril"}])  # 'Demo 3' was renamed Baytril on 2026-12-21 (user's request)
        assert r.status_code == 200, r.text
        m = r.json()
        es = m["structured"]["entries"]
        assert [e["status"] for e in es] == ["saved", "saved"] and [e["values"].get("product") for e in es] == ["Doxivet", "Baytril"]
        ins = {i["horse_id"]: i for i in db.treatment_instructions.find({"source.message_id": m["id"]}, {"_id": 0})}
        assert ins[a["id"]]["course"]["type"] == "doxivet" and ins[b["id"]]["course"]["type"] == "demo3"
        assert ins[a["id"]]["course"]["status"] == "scheduled"
        ctx["ab"] = {a["id"]: ins[a["id"]]["id"], b["id"]: ins[b["id"]]["id"]}
        dv = day(s["staff_a"], D(0))
        assert a["id"] in {r_["horse"]["id"] for r_ in rows(dv, "doxivet_starters")}
        assert b["id"] in {r_["horse"]["id"] for r_ in rows(dv, "demo3_starters")}
        assert b["id"] in {r_["horse"]["id"] for r_ in rows(day(s["staff_a"], D(1)), "demo3_continuing")}
        assert a["id"] in {r_["horse"]["id"] for r_ in rows(day(s["staff_a"], D(2)), "doxivet_finishers")}
        assert not any(r_["horse"]["id"] == a["id"] for x in day(s["staff_a"], D(3))["sections"] for r_ in x["rows"])
        labels = {x["key"]: x["label"] for x in dv["sections"]}
        assert "Continuers" in labels.get("demo3_continuing", "Continuers") and not any("Continuing" in l for l in labels.values())

    def test_staff_cannot_issue_antibiotic_course(self, s, ctx):
        h = ctx["h"][2]
        r = post(s["staff_a"], ctx["cid"], "antibiotics", [{"horse_id": h["id"], "start_date": D(0), "last_date": D(1), "product": "Wondercef"}])
        if r.status_code == 200:
            ins = db.treatment_instructions.find_one({"source.message_id": r.json()["id"]}, {"_id": 0})
            assert ins is None or ins.get("course", {}).get("status") != "scheduled"
            assert h["id"] not in {r_["horse"]["id"] for r_ in rows(day(s["trainer"], D(0)), "wondercef_starters")}
        else:
            assert r.status_code in (403, 422)


class TestTubes:
    def test_tubes_validation_and_record(self, s, ctx):
        a = ctx["h"][0]
        ins = ctx["ab"][a["id"]]
        assert confirm(s["staff_a"], ins, D(0), tubes=3).status_code == 422
        assert confirm(s["staff_a"], ins, D(0), tubes=0).status_code == 422
        r = confirm(s["staff_a"], ins, D(0), tubes=2)
        assert r.status_code == 200, r.text
        row = next(x for x in rows(day(s["trainer"], D(0)), "doxivet_starters") if x["instruction_id"] == ins)
        assert row["state"] == "given" and row["adm"]["tubes"] is None  # antibiotics have no tubes (agreed 2026-12-20)

    def test_default_one_tube(self, s, ctx):
        b = ctx["h"][1]
        ins = ctx["ab"][b["id"]]
        row = next(x for x in rows(day(s["trainer"], D(0)), "demo3_starters") if x["instruction_id"] == ins)
        assert row["tubes_default"] == 1
        assert confirm(s["staff_a"], ins, D(0)).status_code == 200
        row = next(x for x in rows(day(s["trainer"], D(0)), "demo3_starters") if x["instruction_id"] == ins)
        assert row["adm"]["tubes"] is None  # antibiotics have no tubes (agreed 2026-12-20)


class TestLeavers:
    def test_validation(self, s, ctx):
        h = ctx["h"][3]
        assert post(s["staff_a"], ctx["cid"], "leavers", [{"horse_id": h["id"]}]).status_code == 422
        assert post(s["staff_a"], ctx["cid"], "leavers", [{"horse_id": h["id"], "amount_left": "4"}]).status_code == 422
        assert post(s["staff_a"], ctx["cid"], "leavers", [{"horse_id": h["id"], "amount_left": "1", "temperature": 50}]).status_code == 422

    def test_leavers_flow(self, s, ctx):
        a, b, c = ctx["h"][3], ctx["h"][4], ctx["h"][5]
        r = post(s["staff_a"], ctx["cid"], "leavers", [{"horse_id": a["id"], "amount_left": "1/2", "temperature": 38.6},
                                                       {"horse_id": b["id"], "amount_left": "1"},
                                                       {"horse_id": c["id"], "amount_left": "3", "temperature": 37.9}])
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        d = s["trainer"].get(f"{ISO}/api/dailies2", params={"date": D(0)}).json()
        lv = {x["horse"]["id"]: x for x in d["leavers"] if x["message_id"] == mid}
        assert lv[a["id"]]["amount_left"] == "1/2" and lv[a["id"]]["temperature_c"] == 38.6 and lv[a["id"]]["high"] is True
        assert lv[b["id"]]["temperature_c"] is None and lv[b["id"]]["high"] is False
        assert lv[c["id"]]["amount_left"] == "3" and lv[c["id"]]["high"] is False
        for g in d["groups"].values():  # not duplicated as separate rows
            for row in g:
                assert not set(row["horses"]) & {a["name"], b["name"], c["name"]}, row
        hp = s["trainer"].get(f"{ISO}/api/horses/{a['id']}").json()
        assert any(o["text"] == "Leaver · left 1/2 scoop · 38.6°" for o in hp["observations"])
        assert any(m_["type"] == "temperature" and m_["value"] == "38.6" for m_ in hp["measurements"])
        hp = s["trainer"].get(f"{ISO}/api/horses/{b['id']}").json()
        assert any(o["text"] == "Leaver · left 1 scoop" for o in hp["observations"])
        assert not any(m_["type"] == "temperature" and m_.get("source", {}).get("message_id") == mid for m_ in hp["measurements"])
