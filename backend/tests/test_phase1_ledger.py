"""Phase 1+2: one operation, consistent everywhere (ledger, Dailies data, Ask, Accounts), corrections, merges, Yardman manual marks,
readiness guard, permissions, historical dates. Deterministic API tests unless marked AI."""
import time, uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
import requests
from conftest import BASE_URL, DB

TZ = ZoneInfo("Europe/Dublin")
TODAY = datetime.now(TZ).date().isoformat()
YDAY = (datetime.now(TZ).date() - timedelta(days=1)).isoformat()
CT = DB.horses.find_one({"aliases": "Ardmore Flyer"})["id"]
OTHER = DB.horses.find_one({"aliases": "Portlaw Breeze"})["id"]  # barn C: outside staff_a's barn A
WORK = DB.channels.find_one({"name": "Work"})["id"]
S = {"reqs": [], "msgs": [], "ops": [], "charges": []}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    mids = S["msgs"]
    src = {"$or": [{"source.message_id": {"$in": mids}}, {"id": {"$in": S["reqs"] + S["charges"]}}, {"source.service_request_id": {"$in": S["reqs"]}}]}
    for c in ("plans", "events", "charge_candidates", "service_requests", "observations", "treatment_instructions", "proposals"):
        DB[c].delete_many(src)
    DB.events.delete_many({"ref.id": {"$in": S["reqs"]}})
    DB.operations.delete_many({"$or": [{"id": {"$in": S["ops"]}}, {"evidence.message_id": {"$in": mids}}, {"links.id": {"$in": S["reqs"]}}]})
    DB.proposals.delete_many({"message_id": {"$in": mids}})
    DB.messages.delete_many({"id": {"$in": mids}})


def farrier_done(api, horse=CT):
    r = api("trainer").post("/api/services/requests", json={"service": "farrier", "horse_ids": [horse], "detail": "TEST_ front shoe"}).json()[0]
    S["reqs"].append(r["id"])
    api("trainer").post(f"/api/services/requests/{r['id']}/complete", json={"outcome": "TEST_ shoe on"})
    sr = DB.service_requests.find_one({"id": r["id"]})
    S["ops"].append(sr["op_id"])
    ch = list(DB.charge_candidates.find({"source.service_request_id": r["id"]}))
    S["charges"] += [c["id"] for c in ch]
    return sr, ch


class TestOneOperationEverywhere:
    def test_request_then_completion_is_one_operation(self, api):
        sr, ch = farrier_done(api)
        op = DB.operations.find_one({"id": sr["op_id"]})
        assert op["state"] == "reported_completed" and op["horse_outcomes"][CT] == "reported_completed"
        assert [h["state"] for h in op["history"]] == ["planned", "reported_completed"], op["history"]
        assert {"request", "completion"} <= {ln["role"] for ln in op["links"]}
        assert ch and all(c["op_id"] == op["id"] and c["ready"] is True for c in ch)
        S["op"], S["charge"] = op["id"], ch[0]["id"]

    def test_dailies2_and_operations_agree(self, api):
        d = api("trainer").get(f"/api/dailies2?date={TODAY}").json()
        row = next(x for x in d["groups"]["services"] if x["op_id"] == S["op"])
        assert row["state"] == "reported_completed" and row["verification"] == "source_reported"
        assert "accounts" in d and d["accounts"]["yardman"].startswith("not connected")
        ops = api("trainer").get(f"/api/operations?horse_id={CT}").json()
        assert [o for o in ops if o["id"] == S["op"]][0]["state"] == row["state"]

    def test_ask_uses_the_same_operation(self, api):
        r = api("trainer").post("/api/ask", json={"question": "Has Ardmore Flyer been shod?"}, timeout=90).json()
        txt = " ".join(r["lines"]).lower()
        assert "reported by staff" in txt and "not verified" in txt, r["lines"]
        assert any(e["op_id"] == S["op"] for e in r.get("evidence") or []) or "farrier" in txt

    def test_no_record_is_not_proof(self, api):
        r = api("trainer").post("/api/ask", json={"question": "Was Ardmore Flyer clipped in 2019?"}, timeout=90).json()
        assert any("doesn't mean it didn't happen" in ln for ln in r["lines"]), r["lines"]

    def test_correction_keeps_history_and_updates_open_charge(self, api):
        api("trainer").post(f"/api/operations/{S['op']}/correct", json={"changes": {"title": "Farrier — TEST_ hind shoe"}, "reason": "TEST"})
        op = DB.operations.find_one({"id": S["op"]})
        assert op["title"] == "Farrier — TEST_ hind shoe" and op["history"][-1]["correction"]["before"]["title"].startswith("Farrier")
        assert DB.charge_candidates.find_one({"id": S["charge"]})["description"] == "Farrier — TEST_ hind shoe"

    def test_correction_after_approval_goes_to_query(self, api):
        DB.charge_candidates.update_one({"id": S["charge"]}, {"$set": {"amount": "45.00", "status": "approved"}})
        api("trainer").post(f"/api/operations/{S['op']}/correct", json={"changes": {"occurred_date": YDAY}, "reason": "TEST"})
        c = DB.charge_candidates.find_one({"id": S["charge"]})
        assert c["status"] == "queried" and c["changed_after_approval"] is True

    def test_not_ready_charge_cannot_be_approved(self, api):
        DB.charge_candidates.update_one({"id": S["charge"]}, {"$set": {"status": "pending", "ready": False}})
        r = api("trainer").post(f"/api/accounts/candidates/{S['charge']}/decision", json={"action": "approve", "reason": ""})
        assert r.status_code == 409 and "linked" in r.text
        DB.charge_candidates.update_one({"id": S["charge"]}, {"$set": {"ready": True}})

    def test_merge_holds_duplicate_charge(self, api):
        sr2, ch2 = farrier_done(api)
        res = api("trainer").post("/api/operations/merge", json={"keep": S["op"], "duplicate": sr2["op_id"], "reason": "TEST same visit"}).json()
        assert res["kept"] == S["op"] and ch2[0]["id"] in res["held_duplicate_charges"], res
        assert DB.operations.find_one({"id": sr2["op_id"]})["merged_into"] == S["op"]
        assert DB.service_requests.find_one({"id": sr2["id"]})["op_id"] == S["op"]
        DB.charge_candidates.update_one({"id": ch2[0]["id"]}, {"$set": {"amount": "45.00", "status": "pending"}})
        r = api("trainer").post(f"/api/accounts/candidates/{ch2[0]['id']}/decision", json={"action": "approve", "reason": ""})
        assert r.status_code == 409

    def test_yardman_manual_mark(self, api):
        r = api("staff_a").post(f"/api/accounts/candidates/{S['charge']}/already-in-yardman", json={"reference": "X"})
        assert r.status_code == 403
        r = api("accounts").post(f"/api/accounts/candidates/{S['charge']}/already-in-yardman", json={"reference": "TEST_YM-123"})
        assert r.status_code == 200, r.text
        c = DB.charge_candidates.find_one({"id": S["charge"]})
        assert c["status"] == "recorded_in_yardman_manual" and c["yardman_manual"]["verification"] == "manually_reported_not_reconciled"
        r = api("trainer").post(f"/api/accounts/candidates/{S['charge']}/decision", json={"action": "approve", "reason": ""})
        assert r.status_code == 409

    def test_integrity_report(self, api):
        r = api("admin_demo").get("/api/admin/integrity").json()
        assert not [m for m in r["state_mismatch"] if m["op"] in S["ops"]], r


class TestPermissions:
    def test_staff_cannot_see_other_barn_ops(self, api):
        sr, _ = farrier_done(api, OTHER)
        ops = api("staff_a").get("/api/operations").json()
        assert sr["op_id"] not in {o["id"] for o in ops}
        assert sr["op_id"] in {o["id"] for o in api("trainer").get("/api/operations").json()}

    def test_confidential_ops_hidden(self, api):
        oid = "TEST_op_conf_" + uuid.uuid4().hex[:6]
        S["ops"].append(oid)
        DB.operations.insert_one({"id": oid, "confidential": True, "merged_into": None, "horse_ids": [CT], "state": "observed", "title": "TEST_ conf",
                                  "updated_at": datetime.now(TZ).isoformat()})
        assert oid not in {o["id"] for o in api("trainer").get("/api/operations").json()}

    def test_merge_needs_manager(self, api):
        assert api("staff_a").post("/api/operations/merge", json={"keep": "a", "duplicate": "b", "reason": "x"}).status_code == 403


def post(api, text):
    m = api("trainer").post(f"/api/channels/{WORK}/messages", json={"text": text, "client_id": "TEST_" + uuid.uuid4().hex}).json()
    S["msgs"].append(m["id"])
    for _ in range(50):
        p = DB.proposals.find_one({"message_id": m["id"]})
        if p and p["status"] not in ("processing", "pending_review"):
            return m, p
        time.sleep(3)
    raise AssertionError("no proposal")


class TestAIDates:
    """AI-interpretation tests (reported separately from deterministic results)."""
    def test_yesterday_is_occurrence_not_report_date(self, api):
        m, p = post(api, "TEST_ the farrier did Ardmore Flyer's front shoes yesterday")
        op = DB.operations.find_one({"evidence.message_id": m["id"]})
        assert op, [(i["type"], i["status"]) for i in p["items"]]
        assert op["occurred_date"] == YDAY and op["occurred_precision"] in ("date", "reported") and op["reported_at"][:10] >= YDAY, op
        assert op["occurred_at"] is None or op["occurred_precision"] == "time"

    def test_lost_shoe_is_observation_only(self, api):
        m, p = post(api, "TEST_ Ardmore Flyer lost a hind shoe on the gallops")
        ops = list(DB.operations.find({"evidence.message_id": m["id"]}))
        assert ops and all(o["state"] == "observed" for o in ops), [(o["state"], o["title"]) for o in ops]
        assert not DB.charge_candidates.find_one({"source.message_id": m["id"]})
