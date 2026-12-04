"""Customer case: replay batch 6bd0a7d9 (Work group, 2026-12-02). READ-ONLY checks — never modifies the replay records.
Covers: observation vs completion (Work:5/6), farrier charge needs_information, historical Dailies (as_of), horse page source links,
Ask YardApp wording, restricted candidate filtering, notifications off, replay report artefacts + scorer, Yardman mock label."""
import asyncio, csv, json, os, subprocess, sys
import pytest
import requests
from conftest import BASE_URL, DB, token

DAY = "2026-12-02"
_latest = DB.messages.find_one({"replay_batch": {"$ne": None}, "created_at": {"$regex": "^2026-12-0[12]"}}, sort=[("_id", -1)])
BATCH = (_latest or {}).get("replay_batch") or "none"
REP = f"/app/test_reports/replay_{DAY}_{BATCH[:8]}"
H = {h["name"]: h["id"] for h in DB.horses.find({"replay_batch": BATCH}, {"name": 1, "id": 1})}
pytestmark = pytest.mark.skipif(not H, reason="replay batch 6bd0a7d9 not present")


def msg(text_start):
    m = DB.messages.find_one({"replay_batch": BATCH, "text": {"$regex": "^" + text_start}})
    assert m, text_start
    return m, DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})


def dailies(day=None, role=None):
    s = requests.Session()
    if role:
        s.headers["Authorization"] = f"Bearer {token(role)}"
    r = s.get(f"{BASE_URL}/api/dailies" + (f"?date={day}" if day else ""), timeout=60)
    assert r.status_code == 200, r.text
    return r.json()


def cat(d, key):
    return next((c["rows"] for c in d["categories"] if c["key"] == key), None)


# ---------- Observation vs completion ----------
class TestObservationFix:
    def test_work5_lost_shoe_is_observation_not_billable(self):
        m, p = msg("Knockeen Lantern lost a front shoe")
        types = [i["type"] for i in p["items"]]
        assert types == ["observation"], types
        assert not any(i.get("billable") for i in p["items"])
        assert DB.charge_candidates.count_documents({"source.message_id": m["id"]}) == 0
        assert DB.service_requests.count_documents({"source.message_id": m["id"], "status": "completed"}) == 0

    def test_work6_farrier_completed_charge_needs_information(self):
        m, p = msg("Farrier has replaced")
        assert [i["type"] for i in p["items"]] == ["service_completed"]
        fc = dailies()["accounts"]["from_chats"]
        c = [x for x in fc if x["source"].get("message_id") == m["id"]]
        assert len(c) == 1 and c[0]["status"] == "needs_information" and c[0]["amount"] is None and c[0]["service_code"] == "FARR", c

    def test_every_item_has_why(self):
        o = json.load(open(REP + ".json"))
        items = [i for r in o["results"] for i in r["items"]]
        assert items and all((i.get("why") or "").strip() for i in items)


# ---------- Historical Dailies (status as it stood that day) ----------
class TestHistoricalDailies:
    def test_vet_planned_not_unconfirmed(self):
        vet = cat(dailies(DAY), "vet")
        ct = [r for r in vet if r["horse"]["name"] == "Copper Tide"]
        assert ct and ct[0]["status"] == "planned", ct

    def test_exercise_easy_days_and_trot(self):
        ex = cat(dailies(DAY), "exercise")
        st = {r["title"]: r["status"] for r in ex}
        assert any("easy" in t and s == "planned" for t, s in st.items()), st
        trot = [r for r in ex if "Trot" in r["title"]]
        assert trot and trot[0]["status"] == "reported_completed", trot
        a = DB.plans.find_one({"id": trot[0]["ref"]["activity_id"]})
        assert a["planned_for"].startswith("2026-12-02T16:30"), a["planned_for"]

    def test_farriery_observations_no_instructions(self):
        d = dailies(DAY)
        assert cat(d, "farriery") and cat(d, "observations")
        assert "instructions" not in [c["key"] for c in d["categories"]]

    def test_trot_completion_attributed_to_completer(self):
        # Work:10 was posted by Siobhán Byrne; the completion row must not say it was reported by the instruction author
        trot = [r for r in cat(dailies(DAY), "exercise") if "Trot" in r["title"]][0]
        assert "Siobh" in trot["detail"], trot["detail"]

    def test_today_has_no_replayed_rows(self):
        # replayed 02 Dec content must not leak into today's Dailies via ingestion timestamps
        d = dailies()
        leaked = [(c["key"], r["title"]) for c in d["categories"] for r in c["rows"]
                  if r["horse"] and r["horse"]["id"] in H.values() and "requested" in r["title"].lower()]
        assert not leaked, leaked

    def test_staff_dailies_no_accounts(self):
        assert not dailies(DAY, "staff_a").get("accounts")


# ---------- effective_status(as_of) uses source time, not ingestion time ----------
class TestAsOfUnit:
    def test_history_uses_source_time(self):
        sys.path.insert(0, "/app/backend")
        from activities import effective_status
        a = {"status": "cancelled", "planned_date": "2026-12-03", "history": [
            {"at": "2026-12-04T14:00:00+00:00", "status": "planned", "source": {"at": "2026-12-02T06:52:00+00:00"}},
            {"at": "2026-12-04T14:01:00+00:00", "status": "cancelled", "source": {"at": "2026-12-03T08:12:00+00:00"}}]}
        # viewed as of 02 Dec it was still planned (cancellation came on 03 Dec) even though both were ingested on 04 Dec
        assert effective_status(a, "2026-12-02") == "planned"


# ---------- Horse page / Ask ----------
class TestHorseAndAsk:
    def test_horse_activities_source_linked(self):
        h = requests.get(f"{BASE_URL}/api/horses/{H['Copper Tide']}", timeout=60).json()
        acts = h["activities"]
        assert acts and all(a["verified_label"] == "staff-reported" and (a.get("source") or {}).get("text") for a in acts), acts

    def test_ask_planned_or_done(self):
        r = requests.post(f"{BASE_URL}/api/ask", json={"question": "what was planned or done for Copper Tide?"}, timeout=150)
        assert r.status_code == 200, r.text
        s = json.dumps(r.json())
        print("ASK", s[:1500])
        assert "planned" in s.lower() and ("reported by staff" in s or "nobody has reported" in s or "cancelled" in s)
        assert "Give Copper Tide two easy days" in s or "easy days" in s


# ---------- Restricted info: candidates filtered, resolution central ----------
class TestRestricted:
    def test_candidates_filtered_resolution_central(self):
        sys.path.insert(0, "/app/backend")
        import ai

        async def run():
            m = {"user_id": (DB.users.find_one({"whatsapp_name": "Pádraig Kelly", "replay_batch": BATCH}) or {}).get("user_id"), "role": "yard_staff", "barn_ids": []}
            idx = await ai.horse_index(None)
            amb = await ai.resolve_horse("Minella", None, idx)
            v_amb = await ai.validate_item(m, 0, {"type": "observation", "horse_mentions": ["Minella"], "notes": "x"}, "Minella is lame", idx, [], [])
            v_ok = await ai.validate_item(m, 0, {"type": "observation", "horse_mentions": ["Knockeen Lantern"], "notes": "x"}, "Knockeen Lantern lame", idx, [], [])
            return amb, v_amb, v_ok
        amb, v_amb, v_ok = asyncio.run(run())
        print("AMB", amb, "\nVAMB", {k: v_amb.get(k) for k in ("horse_resolutions", "horses", "status", "missing")})
        assert amb["status"] == "ambiguous" and len(amb["candidates"]) >= 2
        s_amb, s_ok = json.dumps(v_amb, default=str), json.dumps(v_ok, default=str)
        assert "Minella Machine" not in s_amb and "Minella Mist" not in s_amb, s_amb[:800]
        assert H["Knockeen Lantern"] in s_ok

    def test_padraig_message_resolved(self):
        m, p = msg("Knockeen Lantern lost")
        assert m["author_id"].startswith("wa_pdraigkelly_")
        assert H["Knockeen Lantern"] in json.dumps(p["items"])


# ---------- No notifications, artefacts, scorer, mock label ----------
class TestReplaySafety:
    def test_notifications_off(self):
        assert DB.notifications.count_documents({}) == 0
        assert (open("/app/backend/.env").read().find("NOTIFICATIONS_OFF=on")) >= 0

    def test_no_financial_transactions(self):
        assert DB.external_transactions.count_documents({}) == 0 and DB.export_batches.count_documents({"replay_batch": BATCH}) == 0
        assert DB.charge_candidates.count_documents({"status": {"$in": ["approved", "posted", "exported"]}, "source.channel_id": {"$exists": True},
                                                     "horse_id": {"$in": list(H.values())}}) == 0

    def test_artefacts_exist(self):
        for ext in (".json", ".md", "_review.csv"):
            assert os.path.exists(REP + ext), ext

    def test_scorer(self, tmp_path):
        rows = list(csv.DictReader(open(REP + "_review.csv")))
        fill = {"Work:5": ("problem", "Knockeen Lantern", "", "no", "no"), "Work:6": ("completed", "Knockeen Lantern", "", "yes", "no"),
                "Work:9": ("reschedule", "Minella Machine", "Work:4", "no", "no")}
        for r in rows:
            if r["msg_key"] in fill:
                r["expected_types"], r["expected_horses"], r["expected_link"], r["expected_charge"], r["clarification_needed"] = fill[r["msg_key"]]
        rv = tmp_path / "TEST_reviewed.csv"
        with open(rv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
        js = tmp_path / "TEST_replay.json"
        js.write_text(open(REP + ".json").read())  # score a copy so the owner's report folder is untouched
        out = subprocess.run([sys.executable, "/app/scripts/whatsapp_replay.py", "--score", str(js), "--reviewed", str(rv)],
                             capture_output=True, text=True, cwd="/app", timeout=120)
        assert out.returncode == 0, out.stderr[-1500:]
        rep = json.load(open(str(js).replace(".json", "_score.json")))["summary"]
        for k in ("correct", "incorrect_interpretation", "missed", "incorrect_completion", "unnecessary_clarification", "missed_or_incorrect_charge",
                  "incorrect_horse", "incorrect_link", "duplicates", "human_interventions", "accuracy_vs_review"):
            assert k in rep, k
        assert rep["correct"] == 3 and rep["incorrect_link"] == 0 and rep["missed_or_incorrect_charge"] == 0, rep

    def test_yardman_status_is_mock(self):
        r = requests.get(f"{BASE_URL}/api/yardman/status", timeout=60).json()
        assert "mock" in json.dumps(r).lower(), r
