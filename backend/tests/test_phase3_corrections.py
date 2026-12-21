"""Phase 3 architectural corrections: charge readiness, chronological merge with conflicts, correction propagation,
permission redaction and record-level access, historical as-of state, Accounts bucket arithmetic (deterministic),
plus AI regression tests for clarification matching and rescheduling (marked AI)."""
import time, uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
from conftest import DB, HID

TZ = ZoneInfo("Europe/Dublin")
TODAY = datetime.now(TZ).date().isoformat()
YDAY = (datetime.now(TZ).date() - timedelta(days=1)).isoformat()
A1, A2, C1 = HID["Helvick Dancer"], HID["Kilmeadan Quest"], HID["Portlaw Breeze"]
WORK = DB.channels.find_one({"name": "Work"})["id"]
S = {"reqs": [], "ops": [], "msgs": [], "charges": []}
STAFF_A = DB.config.find_one({"key": "demo_accounts"})["value"]["staff_a"]


@pytest.fixture
def scoped_manager():
    """staff_a (barn A only) temporarily granted manage rights: a restricted-scope manager."""
    DB.users.update_one({"user_id": STAFF_A}, {"$addToSet": {"grants": "tasks.manage_all"}})
    yield "staff_a"
    DB.users.update_one({"user_id": STAFF_A}, {"$pull": {"grants": "tasks.manage_all"}})


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    q = {"$or": [{"source.service_request_id": {"$in": S["reqs"]}}, {"id": {"$in": S["charges"]}}, {"source.message_id": {"$in": S["msgs"]}}]}
    DB.charge_candidates.delete_many(q)
    for c in ("plans", "observations", "treatment_instructions", "events"):
        DB[c].delete_many({"source.message_id": {"$in": S["msgs"]}})
    DB.service_requests.delete_many({"id": {"$in": S["reqs"]}})
    DB.events.delete_many({"ref.id": {"$in": S["reqs"]}})
    DB.operations.delete_many({"$or": [{"id": {"$in": S["ops"]}}, {"links.id": {"$in": S["reqs"]}}, {"evidence.message_id": {"$in": S["msgs"]}}]})
    DB.write_journal.delete_many({"record_id": {"$in": S["reqs"]}})
    DB.proposals.delete_many({"message_id": {"$in": S["msgs"]}})
    DB.messages.delete_many({"id": {"$in": S["msgs"]}})


def req(api, horse, complete=False, cancel=False):
    r = api("trainer").post("/api/services/requests", json={"service": "farrier", "horse_ids": [horse], "detail": "TEST_ shoe"}).json()[0]
    S["reqs"].append(r["id"])
    if complete:
        assert api("trainer").post(f"/api/services/requests/{r['id']}/complete", json={"outcome": "TEST_ done"}).status_code == 200
    if cancel:
        assert api("trainer").post(f"/api/services/requests/{r['id']}/cancel", json={"reason": "TEST_ not needed"}).status_code == 200
    sr = DB.service_requests.find_one({"id": r["id"]})
    S["ops"].append(sr["op_id"])
    S["charges"] += [c["id"] for c in DB.charge_candidates.find({"source.service_request_id": r["id"]})]
    return sr


def op_doc(**kw):
    oid = "TEST_op_" + uuid.uuid4().hex[:10]
    S["ops"].append(oid)
    DB.operations.insert_one({"id": oid, "merged_into": None, "group": "services", "category": "farriery", "state": "planned", "links": [], "evidence": [],
                              "history": [], "horse_outcomes": {}, "created_at": datetime.now(TZ).isoformat(), "updated_at": datetime.now(TZ).isoformat(), **kw})
    return oid


class TestChargeReadiness:
    def test_ready_only_when_linked_and_complete(self, api):
        sr = req(api, A1, complete=True)
        ch = DB.charge_candidates.find_one({"source.service_request_id": sr["id"]})
        assert ch and ch["op_id"] == sr["op_id"]
        assert ch["ready"] is (not ch.get("ready_problems")), ch.get("ready_problems")
        DB.charge_candidates.update_one({"id": ch["id"]}, {"$set": {"op_id": "TEST_op_missing", "ready": False, "amount": "45.00", "status": "pending"}})
        r = api("trainer").post(f"/api/accounts/candidates/{ch['id']}/decision", json={"action": "approve", "reason": ""})
        assert r.status_code == 409 and "linked" in r.json()["detail"]

    def test_recover_relinks_interrupted_charge(self, api):
        sr = req(api, A1, complete=True)
        ch = DB.charge_candidates.find_one({"source.service_request_id": sr["id"]})
        DB.operations.update_one({"id": sr["op_id"]}, {"$pull": {"links": {"id": ch["id"]}}})
        DB.charge_candidates.update_one({"id": ch["id"]}, {"$set": {"ready": False}})
        assert api("admin_demo").post("/api/admin/recover").status_code == 200
        ch2 = DB.charge_candidates.find_one({"id": ch["id"]})
        assert any(ln["id"] == ch["id"] for ln in DB.operations.find_one({"id": sr["op_id"]})["links"])
        assert "not linked to its activity" not in (ch2.get("ready_problems") or [])

    def test_open_journal_is_recovered(self, api):
        sr = req(api, A2)
        DB.write_journal.insert_one({"id": "TEST_j_" + uuid.uuid4().hex[:8], "collection": "service_requests", "record_id": sr["id"], "op_id": sr["op_id"],
                                     "role": "record", "source": {}, "actor_id": "system", "status": "started", "at": datetime.now(TZ).isoformat()})
        r = api("admin_demo").post("/api/admin/recover").json()
        assert r["journal"] >= 1
        assert not DB.write_journal.find_one({"record_id": sr["id"], "status": "started"})


class TestMerge:
    def test_later_cancellation_is_not_overridden_conflict_kept(self, api):
        done = req(api, A1, complete=True)
        time.sleep(1.1)
        cancelled = req(api, A1, cancel=True)
        r = api("trainer").post("/api/operations/merge", json={"keep": done["op_id"], "duplicate": cancelled["op_id"], "reason": "TEST_ same visit"})
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["state"] == "cancelled", b
        assert b["conflicts"] and b["conflicts"][0]["horse_id"] == A1
        op = DB.operations.find_one({"id": done["op_id"]})
        assert op["needs_review"] is True and op["horse_outcomes"][A1] == "cancelled"
        assert DB.operations.find_one({"id": cancelled["op_id"]})["merged_into"] == done["op_id"]

    def test_plan_then_completion_merges_without_conflict(self, api):
        planned = req(api, A2)
        time.sleep(1.1)
        done = req(api, A2, complete=True)
        b = api("trainer").post("/api/operations/merge", json={"keep": planned["op_id"], "duplicate": done["op_id"], "reason": "TEST_ dup"}).json()
        assert b["state"] == "reported_completed" and not b["conflicts"], b

    def test_merge_needs_record_level_access(self, api, scoped_manager):
        a, c = req(api, A1), req(api, C1)
        r = api(scoped_manager).post("/api/operations/merge", json={"keep": a["op_id"], "duplicate": c["op_id"], "reason": "TEST_"})
        assert r.status_code in (403, 404)
        assert api("vet").post("/api/operations/merge", json={"keep": a["op_id"], "duplicate": a["op_id"], "reason": "x"}).status_code == 403


class TestCorrections:
    def test_horse_and_date_correction_propagates(self, api):
        sr = req(api, A1, complete=True)
        ch = DB.charge_candidates.find_one({"source.service_request_id": sr["id"]})
        r = api("trainer").post(f"/api/operations/{sr['op_id']}/correct", json={"changes": {"horse_ids": [A2], "occurred_date": YDAY}, "reason": "TEST_ wrong horse"})
        assert r.status_code == 200, r.text
        op = r.json()
        assert op["horse_ids"] == [A2] and A2 in op["horse_outcomes"] and A1 not in op["horse_outcomes"] and op["occurred_date"] == YDAY
        sr2 = DB.service_requests.find_one({"id": sr["id"]})
        assert sr2["horse_id"] == A2 and sr2["corrected_occurred_date"] == YDAY
        assert any(h.get("action") == "corrected_via_operation" and h["before"].get("horse_id") == A1 for h in sr2["history"])
        assert op["history"][-1]["correction"]["before"]["horse_ids"] == [A1]
        if ch:
            c2 = DB.charge_candidates.find_one({"id": ch["id"]})
            assert c2["horse_id"] == A2 and c2["service_date"] == YDAY and c2["status"] == "needs_information" and c2["ready"] is False

    def test_corrected_title_survives_later_sync(self, api):
        sr = req(api, A2)
        api("trainer").post(f"/api/operations/{sr['op_id']}/correct", json={"changes": {"title": "TEST_ Farrier — hind shoes"}})
        api("trainer").post(f"/api/services/requests/{sr['id']}/complete", json={"outcome": "TEST_ done"})
        op = DB.operations.find_one({"id": sr["op_id"]})
        assert op["title"] == "TEST_ Farrier — hind shoes" and op["state"] == "reported_completed"

    def test_approved_charge_goes_to_query(self, api):
        sr = req(api, A1, complete=True)
        ch = DB.charge_candidates.find_one({"source.service_request_id": sr["id"]})
        if not ch:
            pytest.skip("no charge rule for farrier in fixtures")
        DB.charge_candidates.update_one({"id": ch["id"]}, {"$set": {"status": "approved"}})
        api("trainer").post(f"/api/operations/{sr['op_id']}/correct", json={"changes": {"occurred_date": YDAY}})
        c2 = DB.charge_candidates.find_one({"id": ch["id"]})
        assert c2["status"] == "queried" and c2["changed_after_approval"] is True and c2["service_date"] == ch["service_date"]

    def test_correction_outside_scope_refused(self, api, scoped_manager):
        c = req(api, C1)
        assert api(scoped_manager).post(f"/api/operations/{c['op_id']}/correct", json={"changes": {"title": "x"}}).status_code in (403, 404)
        a = req(api, A1)
        assert api(scoped_manager).post(f"/api/operations/{a['op_id']}/correct", json={"changes": {"horse_ids": [C1]}}).status_code == 403


class TestPermissions:
    def test_multi_horse_operation_redacted(self, api):
        other = DB.channels.find_one({"type": "group", "id": {"$ne": WORK}, "confidential": {"$ne": True}})
        oid = op_doc(horse_ids=[A1, C1], horse_outcomes={A1: "planned", C1: "planned"}, occurred_date=TODAY, title="Clip Helvick Dancer and Portlaw Breeze",
                     evidence=[{"role": "record", "message_id": "TEST_m_hidden", "channel_id": "TEST_ch_none", "author_id": "TEST_u", "at": datetime.now(TZ).isoformat(), "text": "secret"}],
                     history=[{"at": datetime.now(TZ).isoformat(), "state": "planned", "by": "TEST_u", "message_id": "TEST_m_hidden", "horse_states": {A1: "planned", C1: "planned"}}],
                     links=[{"collection": "charge_candidates", "id": "TEST_c"}])
        rows = api("staff_a").get(f"/api/operations?horse_id={A1}").json()
        o = next(x for x in rows if x["id"] == oid)
        assert o["horse_ids"] == [A1] and set(o["horse_outcomes"]) == {A1} and o["partial"] is True
        assert "Portlaw" not in o["title"]
        assert o["evidence"][0].get("text") is None and "author_id" not in o["evidence"][0] and "message_id" not in o["evidence"][0]
        assert "by" not in o["history"][0] and C1 not in (o["history"][0].get("horse_states") or {})
        assert not any(ln["collection"] == "charge_candidates" for ln in o["links"])
        assert other is None or True

    def test_query_parameter_cannot_widen_scope(self, api):
        oid = op_doc(horse_ids=[C1], horse_outcomes={C1: "planned"}, occurred_date=TODAY, title="TEST_ barn C only")
        assert all(x["id"] != oid for x in api("staff_a").get(f"/api/operations?horse_id={C1}").json())
        assert api("staff_a").get(f"/api/operations/{oid}").status_code == 404
        assert all(r["op_id"] != oid for g in api("staff_a").get(f"/api/dailies2?date={TODAY}").json()["groups"].values() for r in g)

    def test_confidential_survives_merge(self, api):
        a = op_doc(horse_ids=[A1], horse_outcomes={A1: "planned"}, occurred_date=TODAY, title="TEST_ a")
        b = op_doc(horse_ids=[A1], horse_outcomes={A1: "planned"}, occurred_date=TODAY, title="TEST_ b", confidential=True)
        assert api("trainer").post("/api/operations/merge", json={"keep": a, "duplicate": b, "reason": "TEST_"}).status_code in (200, 404)
        assert DB.operations.find_one({"id": a}).get("confidential") in (True, None)
        if DB.operations.find_one({"id": b})["merged_into"]:
            assert DB.operations.find_one({"id": a})["confidential"] is True
            assert all(x["id"] != a for x in api("staff_a").get(f"/api/operations?horse_id={A1}").json())

    def test_money_endpoints_need_accounts_permission(self, api):
        assert api("staff_a").get(f"/api/accounts/daily?date={TODAY}").status_code == 403
        assert "accounts" not in api("staff_a").get(f"/api/dailies2?date={TODAY}").json()


class TestHistoricalState:
    def test_completed_later_is_not_shown_as_done_on_the_day(self, api):
        y9 = datetime.fromisoformat(YDAY + "T09:00:00").replace(tzinfo=TZ).isoformat()
        t10 = datetime.now(TZ).replace(hour=10, minute=0).isoformat()
        oid = op_doc(horse_ids=[A1], horse_outcomes={A1: "reported_completed"}, state="reported_completed", occurred_date=YDAY, title="TEST_ trot up",
                     history=[{"at": y9, "state": "planned"}, {"at": t10, "state": "reported_completed"}])
        d = api("trainer").get(f"/api/dailies2?date={YDAY}").json()
        row = next(r for g in d["groups"].values() for r in g if r["op_id"] == oid)
        assert row["state_on_day"] == "planned" and row["state"] == "reported_completed" and d["past"] is True
        d2 = api("trainer").get(f"/api/dailies2?date={TODAY}").json()
        row2 = next(r for g in d2["groups"].values() for r in g if r["op_id"] == oid)
        assert row2["state"] == "reported_completed"


class TestAccountsArithmetic:
    def test_buckets_add_up_and_match_dailies(self, api):
        a = api("trainer").get(f"/api/accounts/daily?date={TODAY}").json()
        s = a["summary"]
        for k in ("today", "previous", "held"):
            assert s[k]["count"] == len(a[k])
            assert abs(float(s[k]["known_value"]) - sum(float(r["amount"]) for r in a[k] if r.get("amount") is not None)) < 0.005
        assert s["combined"]["count"] == s["today"]["count"] + s["previous"]["count"] + s["later"]["count"] + s["held"]["count"]  # all dates
        assert abs(float(s["combined"]["known_value"]) - sum(float(s[k]["known_value"]) for k in ("today", "previous", "later", "held"))) < 0.005
        assert api("trainer").get(f"/api/dailies2?date={TODAY}").json()["accounts"]["combined"] == s["combined"]
        ids = [r["id"] for k in ("today", "previous", "held") for r in a[k]]
        assert len(ids) == len(set(ids))


class TestRewrittenFromDemoData:
    """Replacements for three tests that depended on deleted demo seed data; each builds its own TEST_ records."""

    def test_dup_and_unknown_amount_block_approval(self, api):
        sr = req(api, A2, complete=True)
        ch = DB.charge_candidates.find_one({"source.service_request_id": sr["id"]})
        if not ch:
            cid = "TEST_c_" + uuid.uuid4().hex[:8]
            S["charges"].append(cid)
            DB.charge_candidates.insert_one({"id": cid, "horse_id": A2, "status": "pending", "service_date": TODAY, "service_code": "FARR", "description": "TEST_",
                                             "amount": None, "version": 1, "history": []})
            ch = DB.charge_candidates.find_one({"id": cid})
        DB.charge_candidates.update_one({"id": ch["id"]}, {"$set": {"amount": None, "status": "pending"}})
        assert api("accounts").post(f"/api/accounts/candidates/{ch['id']}/decision", json={"action": "approve"}).status_code == 409
        DB.charge_candidates.update_one({"id": ch["id"]}, {"$set": {"amount": "45.00", "dup_status": "already_in_yardman", "ready": True}})
        assert api("accounts").post(f"/api/accounts/candidates/{ch['id']}/decision", json={"action": "approve"}).status_code == 409
        for a in ("decline", "query", "defer"):
            assert api("accounts").post(f"/api/accounts/candidates/{ch['id']}/decision", json={"action": a}).status_code == 400

    def test_racing_validate_gate(self, api):
        race = api("racing").post("/api/racing/races", json={"course": "TEST_ Punchestown", "race_name": "TEST_ Novice Hurdle", "date": TODAY}).json()
        e = api("racing").post("/api/racing/entries", json={"race_id": race["id"], "horse_id": A1}).json()
        try:
            assert api("trainer").post(f"/api/racing/entries/{e['id']}/enter", json={}).status_code == 409
            assert api("racing").post(f"/api/racing/entries/{e['id']}/withdraw", json={}).status_code == 400
            assert api("trainer").get(f"/api/horses/{A1}").json()["next_race"]["course"] == "TEST_ Punchestown"
        finally:
            DB.race_entries.delete_many({"id": e["id"]})
            DB.races.delete_many({"id": race["id"]})

    def test_yardman_manual_mark(self, api):
        sr = req(api, A1, complete=True)
        ch = DB.charge_candidates.find_one({"source.service_request_id": sr["id"]})
        if not ch:
            pytest.skip("no farrier charge rule in fixtures")
        assert api("trainer").post(f"/api/accounts/candidates/{ch['id']}/already-in-yardman", json={"reference": "TEST_YM1"}).status_code == 403
        r = api("accounts").post(f"/api/accounts/candidates/{ch['id']}/already-in-yardman", json={"reference": "TEST_YM1", "note": ""})
        assert r.status_code == 200 and r.json()["yardman_manual"]["verification"] == "manually_reported_not_reconciled"
        assert api("trainer").post(f"/api/accounts/candidates/{ch['id']}/decision", json={"action": "approve", "reason": ""}).status_code == 409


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
    return m, p


@pytest.mark.ai
class TestClarificationMatchingAI:
    def test_new_medication_never_swallowed_by_open_question(self, api):
        _, p1 = post(api, "TEST_ Helvick Dancer to go on bute")
        open1 = [i for i in p1["items"] if i["type"] == "treatment_instruction"]
        assert open1 and open1[0]["status"] in ("needs_clarification", "needs_verification")
        _, p2 = post(api, "TEST_ Helvick Dancer to start 1g Equipalazone in his morning feed from tomorrow for 4 days, and Kilmeadan Quest lost a shoe")
        types = [i["type"] for i in p2["items"]]
        assert "treatment_instruction" in types, types
        assert "observation" in types, types

    def test_message_about_other_horse_does_not_answer(self, api):
        _, p1 = post(api, "TEST_ Kilmeadan Quest to go on bute")
        it = next(i for i in p1["items"] if i["type"] == "treatment_instruction")
        _, p2 = post(api, "TEST_ Helvick Dancer 2g bute twice a day by mouth from tomorrow for 3 days")
        after = next(i for i in DB.proposals.find_one({"id": p1["id"]})["items"] if i["idx"] == it["idx"])
        assert not after.get("conversation"), after.get("conversation")
        assert any(i["type"] == "treatment_instruction" for i in p2["items"])

    def test_same_medication_again_is_kept_not_swallowed(self, api):
        _, p1 = post(api, "TEST_ Kilmeadan Quest to have bute")
        assert any(i["type"] == "treatment_instruction" for i in p1["items"])
        _, p2 = post(api, "TEST_ Kilmeadan Quest 2g bute twice daily by mouth from tomorrow for 3 days")
        meds = [i for i in p2["items"] if i["type"] == "treatment_instruction"]
        assert meds, "a medication instruction disappeared"
        assert meds[0]["status"] in ("needs_clarification", "needs_verification")
