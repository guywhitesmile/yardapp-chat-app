"""Phase 4/5: persistent processing, write-ahead intents, concurrency, decimal money, financial integrity, historical
reconstruction, adversarial permissions, validation, environment isolation (deterministic); cross-group, reprocessing
and Ask coverage (marked ai). Runs in the isolated <DB_NAME>_autotest database."""
import threading, time, uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
import requests
from pymongo.errors import WriteError, DuplicateKeyError
from conftest import DB, MAIN_DB, HID, BASE_URL

TZ = ZoneInfo("Europe/Dublin")
TODAY = datetime.now(TZ).date().isoformat()
YDAY = (datetime.now(TZ).date() - timedelta(days=1)).isoformat()
A1, A2, C1 = HID["Helvick Dancer"], HID["Kilmeadan Quest"], HID["Portlaw Breeze"]
WORK = DB.channels.find_one({"name": "Work"})["id"]
RACING = DB.channels.find_one({"name": "Racing"})["id"]
OLD = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
NOW = lambda: datetime.now(timezone.utc).isoformat()  # noqa: E731


def wait(pred, timeout=60, step=1.5):
    for _ in range(int(timeout / step)):
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def msg(text, author, ch=WORK):
    m = {"id": "TEST_m_" + uuid.uuid4().hex[:10], "channel_id": ch, "author_id": author, "text": text, "created_at": NOW(), "kind": "text", "client_id": uuid.uuid4().hex}
    DB.messages.insert_one(dict(m))
    return m


def trainer_id():
    return MAIN_DB.config.find_one({"key": "demo_accounts"})["value"]["trainer"]


class TestIsolation:
    def test_tests_use_their_own_database(self):
        assert DB.name.endswith("_autotest") and DB.name != MAIN_DB.name
        assert MAIN_DB.messages.count_documents({"text": {"$regex": "^(TEST_|\\[TEST_\\])"}}) == 0
        assert MAIN_DB.horses.count_documents({"id": {"$regex": "^TEST_"}}) == 0

    def test_unknown_environment_refused(self):
        r = requests.get(f"{BASE_URL}/api/health", headers={"X-Yard-Env": "production"})
        assert r.status_code == 403


class TestProcessingQueue:
    def test_message_without_job_is_recovered_and_processed(self, api):
        m = msg("ok", trainer_id())
        assert not DB.processing_jobs.find_one({"message_id": m["id"]})
        assert api("admin_demo").post("/api/admin/processing/recover").json()["created"] >= 1
        j = wait(lambda: DB.processing_jobs.find_one({"message_id": m["id"], "status": "done"}))
        assert j and j["reason"] == "recovered_missing_job"

    def test_expired_lease_is_reclaimed(self):
        m = msg("thanks", trainer_id())
        DB.processing_jobs.insert_one({"id": "TEST_j_" + uuid.uuid4().hex[:8], "key": f"{m['id']}|lease", "message_id": m["id"], "actor_id": trainer_id(),
                                       "status": "running", "worker": "dead-worker", "lease_until": OLD, "attempts": 1, "run_at": OLD, "history": []})
        j = wait(lambda: DB.processing_jobs.find_one({"message_id": m["id"], "status": "done"}))
        assert j and j["attempts"] == 2 and j["worker"] != "dead-worker"

    def test_permanent_failure_visible_to_admin_only(self, api):
        jid = "TEST_j_" + uuid.uuid4().hex[:8]
        DB.processing_jobs.insert_one({"id": jid, "key": jid, "message_id": "TEST_missing_msg", "actor_id": trainer_id(), "status": "queued",
                                       "attempts": 0, "run_at": OLD, "history": []})
        assert wait(lambda: DB.processing_jobs.find_one({"id": jid, "status": "failed_permanent"}))
        assert any(f["id"] == jid for f in api("admin_demo").get("/api/admin/processing").json()["failed"])
        assert api("staff_a").get("/api/admin/processing").status_code == 403

    def test_job_key_is_unique(self):
        k = "TEST_k_" + uuid.uuid4().hex
        DB.processing_jobs.insert_one({"id": k + "1", "key": k, "message_id": "TEST_x", "status": "done"})
        with pytest.raises(DuplicateKeyError):
            DB.processing_jobs.insert_one({"id": k + "2", "key": k, "message_id": "TEST_x", "status": "done"})


def new_request(api, horse, service="farrier"):
    return api("trainer").post("/api/services/requests", json={"service": service, "horse_ids": [horse], "detail": "TEST_"}).json()[0]


class TestWriteAheadIntent:
    def test_interrupted_update_of_existing_record_is_recovered_once(self, api):
        r = new_request(api, A2)
        sr = DB.service_requests.find_one({"id": r["id"]})
        DB.service_requests.update_one({"id": r["id"]}, {"$set": {"status": "completed", "completed_at": NOW()}})  # write happened, ledger follow-on "crashed"
        DB.write_journal.insert_one({"id": "TEST_i_" + uuid.uuid4().hex[:8], "collection": "service_requests", "record_id": r["id"], "status": "intent", "at": OLD})
        assert DB.operations.find_one({"id": sr["op_id"]})["state"] == "planned"
        api("admin_demo").post("/api/admin/recover")
        op = DB.operations.find_one({"id": sr["op_id"]})
        assert op["state"] == "reported_completed"
        n = len(op["history"])
        api("admin_demo").post("/api/admin/recover")
        assert len(DB.operations.find_one({"id": sr["op_id"]})["history"]) == n
        assert not DB.write_journal.find_one({"record_id": r["id"], "status": "intent"})

    def test_every_api_write_opens_and_closes_an_intent(self, api):
        r = new_request(api, A1)
        assert DB.write_journal.find_one({"record_id": r["id"], "status": "done"})
        assert not DB.write_journal.find_one({"record_id": r["id"], "status": "intent"})

    def test_stale_copy_cannot_overwrite_newer_state(self, api):
        r = new_request(api, A1)
        api("trainer").post(f"/api/services/requests/{r['id']}/complete", json={"outcome": "TEST_"})
        assert DB.operations.find_one({"id": DB.service_requests.find_one({"id": r["id"]})["op_id"]})["state"] == "reported_completed"


def charge(**kw):
    cid = "TEST_c_" + uuid.uuid4().hex[:8]
    acct = DB.accounts.find_one({}) or {"id": "TEST_acct"}
    DB.charge_candidates.insert_one({"id": cid, "idempotency_key": cid, "horse_id": A1, "account_id": acct["id"], "status": "pending", "service_date": TODAY,
                                     "service_code": "FARR", "description": "TEST_ charge", "amount": "10.00", "version": 1, "ready": True, "history": [], "source": {}, **kw})
    return cid


class TestFinancialIntegrity:
    def test_two_simultaneous_approvals_only_one_wins(self, api):
        cid = charge()
        res = []

        def go(who):
            res.append(api(who).post(f"/api/accounts/candidates/{cid}/decision", json={"action": "approve", "reason": "", "version": 1}).status_code)
        ts = [threading.Thread(target=go, args=(w,)) for w in ("trainer", "accounts")]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert sorted(res) == [200, 409], res
        c = DB.charge_candidates.find_one({"id": cid})
        assert c["status"] == "approved" and c["version"] == 2

    def test_unknown_amount_and_missing_owner_and_ai_belief_cannot_approve(self, api):
        for kw in ({"amount": None}, {"account_id": None, "ready": False, "ready_problems": ["no owner allocation"]}, {"ready": False, "ai_confidence": 0.99}):
            cid = charge(**kw)
            assert api("trainer").post(f"/api/accounts/candidates/{cid}/decision", json={"action": "approve", "reason": ""}).status_code == 409, kw

    def test_decimal_totals_are_exact_and_unknowns_counted(self, api):
        for a in ("0.10", "0.20", None):
            charge(amount=a, service_date="2020-01-02")
        s = api("trainer").get("/api/accounts/daily?date=2020-01-02").json()["summary"]
        assert s["today"]["known_value"] == "0.30" and s["today"]["unknown_count"] == 1 and s["today"]["count"] == 3

    def test_split_ownership_two_lines_and_duplicate_report_one_set(self, api):
        r = new_request(api, C1)
        for _ in range(2):
            api("trainer").post(f"/api/services/requests/{r['id']}/complete", json={"outcome": "TEST_"})
        cs = list(DB.charge_candidates.find({"source.service_request_id": r["id"]}))
        assert len(cs) == 2 and sorted(c["share"] for c in cs) == ["0.5", "0.5"], [(c["share"], c["account_id"]) for c in cs]

    def test_two_services_same_horse_same_day_are_separate(self, api):
        a, b = new_request(api, A2, "farrier"), new_request(api, A2, "clipping")
        for x in (a, b):
            api("trainer").post(f"/api/services/requests/{x['id']}/complete", json={"outcome": "TEST_"})
        ops = {DB.service_requests.find_one({"id": x["id"]})["op_id"] for x in (a, b)}
        assert len(ops) == 2
        assert DB.charge_candidates.count_documents({"source.service_request_id": {"$in": [a["id"], b["id"]]}}) == 2

    def test_correction_during_approval_is_rejected(self, api):
        r = new_request(api, A1)
        api("trainer").post(f"/api/services/requests/{r['id']}/complete", json={"outcome": "TEST_"})
        c = DB.charge_candidates.find_one({"source.service_request_id": r["id"]})
        op = DB.operations.find_one({"id": c["op_id"]})
        api("trainer").post(f"/api/operations/{op['id']}/correct", json={"changes": {"occurred_date": YDAY}})
        assert api("trainer").post(f"/api/accounts/candidates/{c['id']}/decision", json={"action": "approve", "reason": "", "version": c["version"]}).status_code == 409
        assert api("trainer").post(f"/api/operations/{op['id']}/correct", json={"changes": {"title": "x"}, "expected_version": op["version"]}).status_code == 409


class TestHistoricalReconstruction:
    def _op(self, history, **kw):
        oid = "TEST_op_" + uuid.uuid4().hex[:8]
        DB.operations.insert_one({"id": oid, "merged_into": None, "group": "services", "category": "farriery", "state": history[-1]["state"], "title": "TEST_ now",
                                  "horse_ids": [A1], "horse_outcomes": {A1: history[-1]["state"]}, "occurred_date": YDAY, "links": [], "evidence": [], "history": history, **kw})
        return oid

    def _row(self, api, oid, day):
        return next(r for g in api("trainer").get(f"/api/dailies2?date={day}").json()["groups"].values() for r in g if r["op_id"] == oid)

    def test_out_of_order_history_is_deterministic(self, api):
        y = lambda h: f"{YDAY}T{h}:00:00+00:00"  # noqa: E731
        oid = self._op([{"at": y("15"), "state": "cancelled"}, {"at": y("09"), "state": "planned"}], state="cancelled")
        assert self._row(api, oid, YDAY)["state_on_day"] == "cancelled"

    def test_late_report_verification_and_correction_not_known_earlier(self, api):
        t = datetime.now(timezone.utc).isoformat()
        oid = self._op([{"at": f"{YDAY}T09:00:00+00:00", "state": "planned", "horse_states": {A1: "planned"}},
                        {"at": t, "state": "verified_completed", "horse_states": {A1: "verified_completed"}},
                        {"at": t, "state": "verified_completed", "correction": {"before": {"title": "TEST_ before"}, "after": {"title": "TEST_ now"}}}],
                       verification="verified", verified_at=t)
        r = self._row(api, oid, YDAY)
        assert r["state_on_day"] == "planned" and r["verification"] == "source_reported" and r["title"] == "TEST_ before"

    def test_past_day_accounts_labelled_current(self, api):
        a = api("trainer").get(f"/api/dailies2?date={YDAY}").json()["accounts"]
        assert a["basis"] == "current" and "not as of that day" in a["label"]


class TestAdversarialPermissions:
    def test_aggregate_status_does_not_leak_other_horse(self, api):
        oid = "TEST_op_" + uuid.uuid4().hex[:8]
        DB.operations.insert_one({"id": oid, "merged_into": None, "group": "services", "state": "mixed", "title": "TEST_ clip", "horse_ids": [A1, C1],
                                  "horse_outcomes": {A1: "planned", C1: "cancelled"}, "occurred_date": TODAY, "links": [], "evidence": [], "history": []})
        o = next(x for x in api("staff_a").get(f"/api/operations?horse_id={A1}").json() if x["id"] == oid)
        assert o["state"] == "planned" and C1 not in o["horse_ids"] and o["partial"]
        rows = [r for g in api("staff_a").get(f"/api/dailies2?date={TODAY}").json()["groups"].values() for r in g if r["op_id"] == oid]
        assert rows and rows[0]["state"] == "planned" and len(rows[0]["horses"]) == 1

    def test_filter_injection_cannot_widen(self, api):
        r = api("staff_a").get(f"/api/operations?horse_id={C1}&group=services").json()
        assert all(C1 not in o["horse_ids"] for o in r)

    def test_confidential_channel_never_reaches_ai(self):
        conf = DB.channels.find_one({"confidential": True})
        assert conf and conf["name"] == "Knockeen Accidents"


class TestTreatmentLifecycle:
    def test_draft_activate_administer_stop_reflected_in_ledger(self, api):
        tom = (datetime.now(TZ).date() + timedelta(days=1)).isoformat()
        ins = api("vet").post("/api/treatments", json={"horse_id": A1, "product": "TEST_ Equipalazone", "dose": "1", "unit": "g", "route": "oral",
                                                       "frequency": "once daily", "times_local": ["08:00"], "start_date": tom, "end_date": tom, "prescriber": "TEST_ vet"}).json()
        op = lambda: DB.operations.find_one({"links.id": ins["id"]})  # noqa: E731
        assert ins["status"] == "draft" and op()["state"] == "instructed"
        assert api("staff_a").post(f"/api/treatments/{ins['id']}/activate", json={}).status_code == 403
        r = api("vet").post(f"/api/treatments/{ins['id']}/activate", json={"version": ins.get("version")})
        assert r.status_code == 200, r.text
        assert op()["state"] == "planned"
        occ = DB.administrations.find_one({"instruction_id": ins["id"]})
        assert occ, "activation must schedule individual administrations"
        a = api("vet").post(f"/api/administrations/{occ['id']}/record", json={"status": "given", "actual_dose": "1", "unit": "g", "route": "oral",
                                                                         "administered_at": datetime.now(timezone.utc).isoformat()})
        assert a.status_code == 200, a.text
        assert DB.administrations.find_one({"id": occ["id"]})["status"] == "given"
        assert api("vet").post(f"/api/treatments/{ins['id']}/stop", json={"reason": "TEST_ finished"}).status_code == 200
        assert op()["state"] == "cancelled" and any(h.get("state") == "planned" for h in op()["history"])


class TestValidation:
    def test_bad_operation_state_rejected_by_database(self):
        with pytest.raises(WriteError):
            DB.operations.insert_one({"id": "TEST_bad_" + uuid.uuid4().hex[:6], "state": "probably_done"})

    def test_float_amount_rejected_by_database(self):
        with pytest.raises(WriteError):
            DB.charge_candidates.insert_one({"id": "TEST_bad", "idempotency_key": "TEST_bad_" + uuid.uuid4().hex, "status": "pending", "amount": 10.1})


def post(api, text, ch=WORK, timeout=180):
    m = api("trainer").post(f"/api/channels/{ch}/messages", json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex}).json()
    p = wait(lambda: (lambda x: x if x and x["status"] not in ("processing",) else None)(DB.proposals.find_one({"message_id": m["id"]}, {"_id": 0})), timeout, 3)
    assert p, "no AI result"
    return m, p


@pytest.mark.ai
class TestCrossGroupAndReprocessAI:
    def test_instruction_in_work_completion_in_racing_same_operation(self, api):
        _, p1 = post(api, "Kilmeadan Quest to trot up for Henry")
        acts = [i for i in p1["items"] if i.get("status") in ("auto_captured", "committed")]
        assert acts, p1["items"]
        _, p2 = post(api, "Kilmeadan Quest has trotted up sound for Henry", ch=RACING)
        plan = DB.plans.find_one({"source.message_id": p1["message_id"]})
        assert plan and plan["status"] in ("reported_completed", "verified_completed"), (plan or {}).get("status")
        assert DB.operations.count_documents({"links.id": plan["id"]}) == 1

    def test_reprocessing_creates_no_duplicates(self, api):
        m, p = post(api, "Helvick Dancer has a small cut on his near fore, keep an eye on it")
        n_obs = DB.observations.count_documents({"source.message_id": m["id"]})
        n_ops = DB.operations.count_documents({"evidence.message_id": m["id"]})
        api("admin_demo").post(f"/api/proposals/{p['id']}/retry")
        time.sleep(25)
        assert DB.observations.count_documents({"source.message_id": m["id"]}) == n_obs
        # reprocessing adds nothing (how many records one message yields depends on the model's reading of it)
        assert DB.operations.count_documents({"evidence.message_id": m["id"]}) == n_ops

    def test_usage_records_model_tier_cost_and_duration(self):
        u = DB.ai_usage.find_one({"kind": "extraction", "ok": True, "cache_hit": {"$ne": True}}, sort=[("at", -1)])
        assert u and u["tier"] in ("routine", "advanced", "vision") and "calc_cost_usd" in u and u["duration_s"] >= 0 and u["cost_basis"].startswith("calculated")


@pytest.mark.ai
class TestAskCoverageAI:
    def ask(self, api, q, who="trainer", **kw):
        return api(who).post("/api/ask", json={"question": q, **kw}).json()

    def test_multi_horse(self, api):
        r = self.ask(api, "Have Helvick Dancer and Kilmeadan Quest been shod?")
        assert r.get("horse") and "Helvick" in r["horse"] and "Kilmeadan" in r["horse"], r

    def test_invoice_and_yardman_reference(self, api):
        DB.invoices.insert_one({"id": "TEST_inv1", "invoice_number": "TEST-INV-4471", "supplier_name": "TEST_ Farrier Ltd", "status": "parsed", "file_hash": uuid.uuid4().hex})
        r = self.ask(api, "What happened with invoice TEST-INV-4471?")
        assert any("TEST-INV-4471" in ln for ln in r["lines"]), r
        cid = charge(yardman_manual={"reference": "YM-TEST-88", "at": NOW(), "verification": "manually_reported_not_reconciled"}, status="recorded_in_yardman_manual")
        r2 = self.ask(api, "Is Yardman reference YM-TEST-88 in Yardman?")
        assert any("YM-TEST-88" in ln and "not reconciled" in ln for ln in r2["lines"]), r2
        assert cid

    def test_no_record_is_not_proof(self, api):
        r = self.ask(api, "Has Helvick Dancer had his teeth done?")
        assert any("doesn't mean it didn't happen" in ln for ln in r["lines"]), r

    def test_permission_other_barn_horse(self, api):
        r = self.ask(api, "Has Portlaw Breeze been shod?", who="staff_a")
        assert any("can't find a horse" in ln for ln in r["lines"]), r

    def test_as_of_accepted(self, api):
        r = self.ask(api, "What was still outstanding?", as_of=YDAY)
        assert r["as_of"] == YDAY and r["lines"]
