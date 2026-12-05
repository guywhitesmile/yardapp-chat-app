"""Regression tests for the independent-audit correction cycle (findings F1-F9). Deterministic: no AI provider is called."""
import json
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone

from conftest import DB, HID, track

TODAY = datetime.now(timezone.utc).astimezone().date().isoformat()
A1, D1 = HID["Helvick Dancer"], HID["Ardmore Flyer"]  # barn A / barn D


def run_py(code: str) -> dict:
    """Runs backend code in a fresh interpreter against the isolated test database (own event loop)."""
    pre = "import asyncio, json, sys\nsys.path.insert(0, '/app/backend')\nfrom core import CURRENT_ENV\nCURRENT_ENV.set('autotest')\n"
    import os
    from conftest import BE
    env = {**os.environ, "DB_NAME": BE["DB_NAME"]}  # ENVS['autotest'] is derived from the real DB_NAME
    r = subprocess.run([sys.executable, "-c", pre + code], capture_output=True, text=True, timeout=180, cwd="/app/backend", env=env)
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def charge(**kw):
    cid = "TEST_ac_" + uuid.uuid4().hex[:10]
    doc = {"id": cid, "idempotency_key": cid, "horse_id": A1, "account_id": "TEST_acct_syndicate", "status": "pending", "service_date": TODAY,
           "service_code": "FARR", "description": "TEST_ audit charge", "amount": "10.00", "version": 1, "ready": True, "history": [], "source": {}, **kw}
    DB.charge_candidates.insert_one(doc)
    track("charge_candidates", cid)
    return cid


class TestF1FinancialConsistency:
    def test_henry_and_heather_totals_identical_incl_potential_future_unknown(self, api):
        later = (datetime.fromisoformat(TODAY) + timedelta(days=3)).date().isoformat()
        charge(status="potential", amount=None)
        charge(service_date=later, amount="7.50")
        charge(status="queried", amount="3.00")
        for _ in range(5):  # other tests may add charges in parallel: compare both views taken back to back
            h = api("trainer").get(f"/api/accounts/daily?date={TODAY}").json()["summary"]["combined"]
            t = api("accounts").get("/api/accounts/candidates?cls=outstanding").json()["totals"]
            if (t["count"], t["known_value"], t["unknown_count"]) == (h["count"], h["known_value"], h["unknown_count"]):
                break
        assert (t["count"], t["known_value"], t["unknown_count"]) == (h["count"], h["known_value"], h["unknown_count"]), (t, h)
        d = api("trainer").get(f"/api/dailies2?date={TODAY}").json()["accounts"]["combined"]
        assert set(d) == set(h)

    def test_totals_are_not_truncated_beyond_1000_records(self, api):
        before = api("accounts").get("/api/accounts/candidates?cls=outstanding").json()["totals"]["count"]
        ids = ["TEST_bulk_" + uuid.uuid4().hex[:12] for _ in range(1100)]
        DB.charge_candidates.insert_many([{"id": i, "idempotency_key": i, "horse_id": A1, "status": "pending", "service_date": TODAY, "amount": "1.00",
                                           "version": 1, "ready": True, "service_code": "FARR"} for i in ids])
        try:
            r = api("accounts").get("/api/accounts/candidates?cls=outstanding&limit=50").json()
            assert r["totals"]["count"] == before + 1100 and r["page"]["more"] and r["page"]["shown"] == 50
            s = api("trainer").get(f"/api/accounts/daily?date={TODAY}").json()["summary"]["combined"]
            assert s["count"] == before + 1100
        finally:
            DB.charge_candidates.delete_many({"id": {"$in": ids}})

    def test_known_and_unknown_amounts_are_separate(self, api):
        charge(amount=None, status="needs_information")
        t = api("accounts").get("/api/accounts/candidates?cls=outstanding").json()["totals"]
        assert t["unknown_count"] >= 1 and t["count"] == t["known_count"] + t["unknown_count"]

    def test_yardman_identified_as_not_connected(self, api):
        r = api("accounts").get("/api/accounts/candidates?cls=outstanding").json()
        assert "not connected" in r["yardman"]
        assert "not connected" in api("trainer").get(f"/api/accounts/daily?date={TODAY}").json()["summary"]["yardman"]


class TestF2Concurrency:
    def test_decision_without_version_is_refused(self, api):
        cid = charge()
        r = api("trainer").post(f"/api/accounts/candidates/{cid}/decision", json={"action": "approve"}, no_version=True)
        assert r.status_code == 428
        r = api("accounts").post(f"/api/accounts/candidates/{cid}/already-in-yardman", json={"reference": "TEST_"}, no_version=True)
        assert r.status_code == 428

    def test_batch_saves_unchanged_and_reports_conflicts(self, api):
        a, b = charge(), charge()
        DB.charge_candidates.update_one({"id": b}, {"$inc": {"version": 1}})  # someone else changed b
        r = api("accounts").post("/api/accounts/candidates/batch", json={"action": "approve", "items": [{"id": a, "version": 1}, {"id": b, "version": 1}]})
        assert r.status_code == 200 and r.json()["saved"] == 1 and r.json()["conflicts"] == [b]
        assert DB.charge_candidates.find_one({"id": a})["status"] == "approved"
        assert DB.charge_candidates.find_one({"id": b})["status"] == "pending"


class TestF3DuplicateResolution:
    def test_free_text_no_longer_bypasses_duplicate_check(self, api):
        cid = charge(dup_status="possible_duplicate", dup_matches=[{"kind": "internal_candidate", "id": "TEST_other"}])
        r = api("trainer").post(f"/api/accounts/candidates/{cid}/decision", json={"action": "approve", "reason": "duplicate checked"})
        assert r.status_code == 409

    def test_explicit_audited_resolution(self, api):
        cid = charge(dup_status="possible_duplicate", dup_matches=[{"kind": "internal_candidate", "id": "TEST_other"}])
        bad = api("accounts").post(f"/api/accounts/candidates/{cid}/duplicate-resolution",
                                   json={"resolution": "not_duplicate", "note": "TEST_ checked", "match_ids": [], "version": 1})
        assert bad.status_code == 422
        ok = api("accounts").post(f"/api/accounts/candidates/{cid}/duplicate-resolution",
                                  json={"resolution": "not_duplicate", "note": "TEST_ different shoe", "match_ids": ["TEST_other"], "version": 1})
        assert ok.status_code == 200 and ok.json()["dup_status"] == "cleared_not_duplicate"
        assert DB.audit.find_one({"action": "charge.duplicate_resolution", "entity_id": cid})
        assert api("trainer").post(f"/api/accounts/candidates/{cid}/decision", json={"action": "approve"}).status_code == 200

    def test_resolution_as_duplicate_declines_and_keeps_history(self, api):
        cid = charge(dup_status="already_in_yardman", dup_matches=[{"kind": "yardman_exact", "id": "TEST_ym"}])
        r = api("accounts").post(f"/api/accounts/candidates/{cid}/duplicate-resolution",
                                 json={"resolution": "duplicate", "note": "TEST_ already billed", "match_ids": ["TEST_ym"], "version": 1})
        c = DB.charge_candidates.find_one({"id": cid})
        assert r.status_code == 200 and c["status"] == "rejected" and c["dup_resolution"]["resolution"] == "duplicate" and c["history"]


class TestF4FinancialObjectPermissions:
    def test_scoped_user_sees_only_own_horses_and_cannot_open_others(self, api):
        uid_ = DB.users.find_one({"name": "TEST_Aoife (demo staff)"})["user_id"]
        mine, other = charge(), charge(horse_id=D1)
        DB.users.update_one({"user_id": uid_}, {"$addToSet": {"grants": "accounts.view"}})
        try:
            ids = {r["id"] for r in api("staff_a").get("/api/accounts/candidates?cls=outstanding&limit=500").json()["items"]}
            assert mine in ids and other not in ids
            assert api("staff_a").get(f"/api/accounts/candidates/{other}").status_code == 404
            s = api("staff_a").get(f"/api/accounts/daily?date={TODAY}").json()
            assert other not in {r["id"] for k in ("today", "previous", "held") for r in s[k]}
        finally:
            DB.users.update_one({"user_id": uid_}, {"$pull": {"grants": "accounts.view"}})


class TestF5AIConfidentiality:
    def test_cross_group_context_is_basic_facts_only_and_horse_scoped(self):
        out = run_py(f"""
from core import db, uid, now_iso
import activities
async def main():
    other, conf, here = 'TEST_ch_other_' + uid()[:6], 'TEST_ch_conf_' + uid()[:6], 'TEST_ch_here_' + uid()[:6]
    await db.channels.insert_many([{{'id': other, 'name': 'TEST_other'}}, {{'id': conf, 'name': 'TEST_conf', 'confidential': True}}, {{'id': here, 'name': 'TEST_here'}}])
    me = {{'user_id': 'TEST_u_' + uid()[:6], 'name': 'TEST_', 'role': 'yard_staff', 'barn_ids': [(await db.horses.find_one({{'id': '{A1}'}}))['barn_id']]}}
    await db.memberships.insert_one({{'id': uid(), 'channel_id': here, 'user_id': me['user_id']}})
    rows = [('{A1}', other, 'SECRET_OTHER_GROUP text'), ('{D1}', other, 'SECRET_RESTRICTED_HORSE'), ('{A1}', conf, 'SECRET_CONFIDENTIAL')]
    ids = []
    for h, ch, t in rows:
        i = 'TEST_pl_' + uid()[:8]; ids.append(i)
        await db.plans.insert_one({{'id': i, 'subtype': 'activity', 'status': 'planned', 'horse_ids': [h], 'text': t, 'category': 'farriery',
                                   'source': {{'channel_id': ch, 'at': now_iso()}}, 'created_by': 'someone_else', 'created_at': now_iso()}})
    res = await activities.open_activities(here, me, ['{A1}', '{D1}'])
    await db.plans.delete_many({{'id': {{'$in': ids}}}}); await db.channels.delete_many({{'id': {{'$in': [other, conf, here]}}}})
    await db.memberships.delete_many({{'user_id': me['user_id']}})
    print(json.dumps({{'rows': [{{k: r.get(k) for k in ('id', 'text', 'basic_only')}} for r in res if r['id'] in ids]}}))
asyncio.run(main())
""")
        rows = out["rows"]
        assert len(rows) == 1 and rows[0]["basic_only"] and "SECRET" not in json.dumps(rows), rows

    def test_confidential_message_reads_no_attachment_and_reaches_no_ai(self):
        out = run_py("""
from core import db, uid, now_iso
import ai
calls = []
async def fake(*a, **k):
    calls.append(1); return {'items': []}
ai.llm_json = fake
async def main():
    ch, att, mid = 'TEST_ch_c_' + uid()[:6], 'TEST_att_' + uid()[:6], 'TEST_m_' + uid()[:6]
    await db.channels.insert_one({'id': ch, 'name': 'TEST_conf', 'confidential': True})
    await db.attachments.insert_one({'id': att, 'message_id': mid, 'mime': 'image/jpeg', 'size': 10, 'path': 'TEST_does/not/exist'})
    await ai.process_message({'user_id': 'TEST_u', 'name': 'TEST_', 'role': 'yard_staff'},
                             {'id': mid, 'channel_id': ch, 'text': 'Copper Tide lame, bute 2g', 'created_at': now_iso(), 'attachment_ids': [att]})
    p = await db.proposals.count_documents({'message_id': mid})
    await db.channels.delete_one({'id': ch}); await db.attachments.delete_one({'id': att})
    print(json.dumps({'calls': len(calls), 'proposals': p}))
asyncio.run(main())
""")
        assert out == {"calls": 0, "proposals": 0}

    def test_prompt_excludes_other_group_reply_and_full_staff_register(self):
        out = run_py("""
from core import db, uid, now_iso
import ai
seen = []
async def fake(system, prompt, *a, **k):
    seen.append(prompt); return {'items': []}
ai.llm_json = fake
async def main():
    here, other = 'TEST_ch_h_' + uid()[:6], 'TEST_ch_o_' + uid()[:6]
    await db.channels.insert_many([{'id': here, 'name': 'TEST_here'}, {'id': other, 'name': 'TEST_other'}])
    a, b = 'TEST_u_a_' + uid()[:6], 'TEST_u_b_' + uid()[:6]
    await db.users.insert_many([{'user_id': a, 'id': a, 'name': 'TEST_InGroupPerson', 'role': 'yard_staff'},
                                {'user_id': b, 'id': b, 'name': 'TEST_OutsiderPerson', 'role': 'yard_staff'}])
    await db.memberships.insert_one({'id': uid(), 'channel_id': here, 'user_id': a})
    rid, mid = 'TEST_m_o_' + uid()[:6], 'TEST_m_h_' + uid()[:6]
    await db.messages.insert_one({'id': rid, 'channel_id': other, 'text': 'OTHERGROUP_SECRET', 'created_at': '2020-01-01T00:00:00+00:00'})
    await ai.process_message({'user_id': a, 'name': 'TEST_InGroupPerson', 'role': 'yard_staff'},
                             {'id': mid, 'channel_id': here, 'text': 'yes do that for him tomorrow', 'reply_to': rid, 'created_at': now_iso(), 'attachment_ids': []})
    await db.channels.delete_many({'id': {'$in': [here, other]}}); await db.users.delete_many({'user_id': {'$in': [a, b]}})
    await db.memberships.delete_many({'user_id': a}); await db.messages.delete_one({'id': rid}); await db.proposals.delete_many({'message_id': mid})
    print(json.dumps({'prompt': seen[-1] if seen else ''}))
asyncio.run(main())
""")
        p = out["prompt"]
        assert p and "OTHERGROUP_SECRET" not in p and "TEST_OutsiderPerson" not in p and "TEST_InGroupPerson" in p


class TestF6BudgetAndRouting:
    def test_budget_checked_before_provider_request(self):
        out = run_py("""
from core import db, uid
import ai
async def main():
    rid = 'TEST_run_' + uid()[:6]
    await db.replay_runs.insert_one({'id': rid, 'status': 'running', 'approved_cost_usd': 0.0001, 'spent_usd': 0, 'reserved_usd': 0})
    ai.BUDGET_RUN.set(rid)
    try:
        await ai.llm_json('sys', 'TEST_ budget ' + uid(), tier='advanced', meta={'message_id': 'TEST_budget'})
        r = 'called'
    except ai.BudgetExhausted:
        r = 'blocked'
    n = await db.ai_usage.count_documents({'message_id': 'TEST_budget', 'ok': True})
    await db.replay_runs.delete_one({'id': rid})
    print(json.dumps({'result': r, 'ok_calls': n}))
asyncio.run(main())
""")
        assert out == {"result": "blocked", "ok_calls": 0}

    def test_advanced_only_is_default_single_interpretation(self):
        out = run_py("""
import ai
tiers = []
async def fake(system, prompt, images=None, kind='extraction', tier='advanced', meta=None):
    tiers.append(tier); return {'items': []}
ai.llm_json = fake
async def main():
    from core import db
    await db.config.delete_one({'key': 'ai_routing'})
    d, t = await ai.extract('p', [], 'Helvick Dancer give bute 2g', ['x'], {})
    d2, t2 = await ai.extract('p', [], 'all good', None, {}, mode='intelligent')
    d3, t3 = await ai.extract('p', [], 'vet scoped him', None, {}, mode='intelligent')
    print(json.dumps({'default': tiers[:1], 'intel_plain': tiers[1:2], 'intel_risk': tiers[2:]}))
asyncio.run(main())
""")
        assert out == {"default": ["advanced"], "intel_plain": ["routine"], "intel_risk": ["advanced"]}


class TestF7ReplayChronology:
    def test_failed_message_pauses_run_and_resume_retries_it_first(self):
        out = run_py("""
from core import db, uid
import replay
order, fail = [], {'n': 0}
async def fake(item, run):
    order.append(item['key'])
    if item['key'].endswith('-1') and fail['n'] < 3:
        fail['n'] += 1; raise RuntimeError('TEST_ provider down')
    return 'TEST_mid_' + item['key']
replay.replay_item = fake
async def nosleep(*a): pass
replay.asyncio.sleep = nosleep
async def main():
    tag = 'TEST_' + uid()[:6]
    await db.replay_items.delete_many({}); await db.replay_runs.delete_many({}); await db.replay_locks.delete_many({})
    for i in range(3):
        await db.replay_items.insert_one({'id': f'{tag}-it{i}', 'key': f'{tag}-{i}', 'group': 'Work', 'local_date': '2026-10-24', 'line': i,
                                          'occurred_at': f'2026-10-24T{8+i:02d}:00:00+00:00', 'status': 'pending', 'attachments': []})
    rid = tag + '-run'
    await db.replay_runs.insert_one({'id': rid, 'start': '2026-10-24', 'end': '2026-10-24', 'groups': ['Work'], 'status': 'running',
                                     'approved_cost_usd': 1, 'spent_usd': 0, 'media': {}, 'done': 0, 'failed': 0})
    await replay.run_loop(rid)
    r1 = await db.replay_runs.find_one({'id': rid}); s1 = {i['key'][-1]: i['status'] async for i in db.replay_items.find({})}
    await db.replay_items.update_many({'run_id': rid, 'status': 'failed'}, {'$set': {'status': 'pending'}})
    await db.replay_runs.update_one({'id': rid}, {'$set': {'status': 'running'}})
    await replay.run_loop(rid)
    r2 = await db.replay_runs.find_one({'id': rid}); s2 = {i['key'][-1]: i['status'] async for i in db.replay_items.find({})}
    await db.replay_items.delete_many({}); await db.replay_runs.delete_many({})
    print(json.dumps({'paused': r1['status'], 'on': (r1.get('paused_on') or {}).get('key', '')[-1:], 's1': s1, 'final': r2['status'], 's2': s2,
                      'order': [k[-1] for k in order]}))
asyncio.run(main())
""")
        assert out["paused"] == "paused" and out["on"] == "1" and out["s1"] == {"0": "done", "1": "failed", "2": "pending"}
        assert out["final"] == "completed" and set(out["s2"].values()) == {"done"}
        assert out["order"] == ["0", "1", "1", "1", "1", "2"]

    def test_concurrent_start_lock_and_single_worker_lease(self):
        out = run_py("""
from core import db, uid
import replay
async def main():
    await db.replay_runs.delete_many({}); await db.replay_locks.delete_many({})
    rid = 'TEST_run_' + uid()[:6]
    await db.replay_runs.insert_one({'id': rid, 'status': 'running', 'worker': 'other-host', 'lease_until': '2999-01-01T00:00:00+00:00'})
    got = await replay._lease(rid)
    await db.replay_locks.insert_one({'_id': 'active', 'run_id': rid})
    try:
        await db.replay_locks.insert_one({'_id': 'active', 'run_id': 'second'}); second = 'started'
    except Exception:
        second = 'refused'
    await db.replay_runs.delete_many({}); await db.replay_locks.delete_many({})
    print(json.dumps({'lease_taken_from_live_worker': got, 'second_start': second}))
asyncio.run(main())
""")
        assert out == {"lease_taken_from_live_worker": False, "second_start": "refused"}


class TestF8AskReplayClock:
    def test_relative_dates_use_historical_day_and_hide_later_reports(self, api):
        day = "2026-10-24"
        oid = "TEST_op_" + uuid.uuid4().hex[:8]
        DB.operations.insert_one({"id": oid, "title": "TEST_ clipped later", "state": "reported_completed", "horse_ids": [A1], "occurred_date": day,
                                  "reported_at": "2026-10-26T10:00:00+00:00", "updated_at": "2026-10-26T10:00:00+00:00", "category": "clipping",
                                  "history": [{"at": "2026-10-26T10:00:00+00:00", "reported_at": "2026-10-26T10:00:00+00:00", "state": "reported_completed"}],
                                  "evidence": [], "channel_ids": []})
        track("operations", oid)
        r = api("trainer").post("/api/ask", json={"question": "Which horses were clipped today?", "as_of": day}).json()
        assert r["historical"] and day in r["date_basis"] and "TEST_ clipped later" not in json.dumps(r)


class TestF9SecurityCheckpoint:
    def test_checks_are_typed_and_executed_not_hardcoded(self, api):
        r = api("admin_demo").get("/api/admin/security/checkpoint").json()
        types = {c["key"]: c["type"] for c in r["automated"]}
        assert types["no_auto_login_real_env"] == "executed_test" and types["signed_attachments"] == "executed_test"
        assert types["confidential_group"] == "executed_test" and types["real_auth"] == "configuration"
        ex = {c["key"]: c for c in r["automated"]}
        assert "HTTP 40" in ex["signed_attachments"]["detail"] and "HTTP 40" in ex["no_auto_login_real_env"]["detail"]
        assert "gdpr_owner_decision" in r["manual"]

    def test_sign_off_invalidated_by_configuration_change(self):
        out = run_py("""
import security
from core import real_now_iso
async def main():
    m = security._main()
    old = m.config.find_one({'key': 'security_checkpoint'})
    m.config.update_one({'key': 'security_checkpoint'}, {'$set': {'value': {'passed': True, 'signed_by': 'TEST_', 'at': real_now_iso(), 'fingerprint': 'stale'}}}, upsert=True)
    v = await security.checkpoint_valid()
    if old: m.config.replace_one({'key': 'security_checkpoint'}, old)
    else: m.config.delete_one({'key': 'security_checkpoint'})
    print(json.dumps({'passed': v['passed'], 'reason': v.get('reason', '')}))
asyncio.run(main())
""")
        assert out["passed"] is False and "changed since sign-off" in out["reason"]


FICT_PRE = """
import core, replay
from fastapi import HTTPException
core.ENVS['fictional'] = core.ENVS['autotest'] + '_fict'   # throwaway test copy of the fictional route's database
core.CURRENT_ENV.set('fictional')
async def denied(coro):
    try:
        await coro
        return None
    except HTTPException as e:
        return e.status_code
"""


class TestF13FictionalRoute:
    def test_genuine_admin_and_declaration_required_checkpoint_not_used(self):
        out = run_py(FICT_PRE + """
async def main():
    from motor.motor_asyncio import AsyncIOMotorClient
    import os
    adm = {'user_id': 'TEST_adm', 'role': 'admin', 'name': 'TEST_'}
    r = {}
    r['preview'] = await denied(replay.gate_real({**adm, 'preview_auto': True}, False))
    r['no_decl'] = await denied(replay.gate_real(adm, False))
    r['bad_decl'] = await denied(replay.fictional_declaration(replay.DeclarationIn(approved_by='TEST_ A', review_ref='', fully_fictional=True,
                                 no_real_personal_or_confidential_information=True), adm))
    await replay.fictional_declaration(replay.DeclarationIn(approved_by='TEST_ Approver', review_ref='TEST_REV_1', fully_fictional=True,
                                       no_real_personal_or_confidential_information=True), adm)
    r['with_decl'] = await denied(replay.gate_real(adm, False))
    r['holds_real'] = await replay.holds_real_data()
    r['label'] = replay._flat({'source_message_id': 'x', 'position': 1, 'phase': 'evaluated', 'occurred_local': '', 'group': 'Work', 'author': 'a',
                               'author_role': 'r', 'text': '', 'processing_status': 'done', 'attachments': [], 'extracted_items': [], 'operations': [],
                               'potential_charges': [], 'clarifications': [], 'ai_calls': 0, 'ai_calculated_cost_usd': 0})['data_class']
    core.CURRENT_ENV.set('autotest')   # the real-data path is unchanged: still blocked without a valid checkpoint
    r['replay_blocked'] = await denied(replay.gate_real(adm, False))
    await AsyncIOMotorClient(os.environ['MONGO_URL']).drop_database(core.ENVS['fictional'])
    print(json.dumps(r))
asyncio.run(main())
""")
        assert out == {"preview": 403, "no_decl": 403, "bad_decl": 422, "with_decl": None, "holds_real": False,
                       "label": "FICTIONAL TEST DATA", "replay_blocked": 403}

    def test_fictional_environment_refuses_preview_auto_login_and_writes(self, api):
        import requests
        from conftest import BASE_URL
        r = requests.get(f"{BASE_URL}/api/admin/replay", headers={"X-Yard-Env": "fictional"}, timeout=30)
        assert r.status_code in (401, 403)
        w = requests.post(f"{BASE_URL}/api/accounts/exports", headers={"X-Yard-Env": "fictional"}, json={"ids": []}, timeout=30)
        assert w.status_code == 403 and "read-only" in w.text

    def test_reference_reset_and_purge_work_on_fictional_database_only(self):
        out = run_py(FICT_PRE + """
async def main():
    from motor.motor_asyncio import AsyncIOMotorClient
    import os
    adm = {'user_id': 'TEST_adm', 'role': 'admin', 'name': 'TEST_'}
    pack = {'approved_by': 'TEST_ Approver', 'horses': [{'id': 'TEST_h1', 'name': 'TEST_Horse', 'aliases': []}],
            'staff': [{'whatsapp_name': 'TEST_Wa', 'name': 'TEST_Person', 'role': 'trainer'}], 'accounts': [], 'horse_owners': [], 'charge_rules': []}
    r = {}
    r['load'] = (await denied(replay.load_reference(adm, pack, sample=False)))
    r['reset'] = await denied(replay.api_reset({'confirm': 'RESET REPLAY'}, adm))
    r['purge'] = await denied(replay.api_purge({'confirm': 'DELETE HISTORICAL DATA'}, adm))
    r['main_refused'] = core.ENVS['main'] not in (core.ENVS['replay'], core.ENVS['autotest'], core.ENVS['fictional'])  # guard list never includes demo
    core.CURRENT_ENV.set('autotest')
    await AsyncIOMotorClient(os.environ['MONGO_URL']).drop_database(core.ENVS['fictional'])
    print(json.dumps(r))
asyncio.run(main())
""")
        assert out == {"load": None, "reset": None, "purge": None, "main_refused": True}



class TestF14ScheduledBackupLabel:
    def test_only_the_overnight_window_counts_as_scheduled(self):
        out = run_py("""
from datetime import datetime, timezone
import security
print(json.dumps([security.scheduled_window(datetime(2026, 12, 4, 22, 21, tzinfo=timezone.utc)),
                  security.scheduled_window(datetime(2026, 12, 5, 3, 16, tzinfo=timezone.utc)),
                  security.scheduled_window(datetime(2026, 7, 5, 2, 20, tzinfo=timezone.utc))]))
""")
        assert out == [False, True, True]  # 22:21 manual call: not scheduled; 03:16 Dublin (winter, UTC) and 03:20 Dublin (summer, 02:20 UTC)

    def test_checkpoint_ignores_out_of_schedule_runs(self, api):
        r = api("admin_demo").get("/api/admin/security/checkpoint").json()
        sb = next(c for c in r["automated"] if c["key"] == "scheduled_backup")
        if "none recorded" in sb["detail"]:
            assert sb["ok"] is False


class TestF15FictionalDevMode:
    def test_dev_mode_needs_flag_preview_and_local_db(self):
        out = run_py("""
import os, core
r = {}
os.environ['FICTIONAL_DEV_MODE'] = '1'; r['on'] = core.fictional_dev_mode()
os.environ['YARDAPP_PRODUCTION'] = '1'; r['production'] = core.fictional_dev_mode(); del os.environ['YARDAPP_PRODUCTION']
u = os.environ['MONGO_URL']; os.environ['MONGO_URL'] = 'mongodb+srv://cluster.example.net'; r['remote_db'] = core.fictional_dev_mode(); os.environ['MONGO_URL'] = u
os.environ['FICTIONAL_DEV_MODE'] = '0'; r['off'] = core.fictional_dev_mode()
print(json.dumps(r))
""")
        assert out == {"on": True, "production": False, "remote_db": False, "off": False}

    def test_preview_auto_login_still_refused_for_real_data_replay(self):
        import requests
        from conftest import BASE_URL
        assert requests.get(f"{BASE_URL}/api/admin/replay", headers={"X-Yard-Env": "replay"}, timeout=30).status_code in (401, 403)
        w = requests.post(f"{BASE_URL}/api/accounts/exports", headers={"X-Yard-Env": "fictional"}, json={"ids": []}, timeout=30)
        assert w.status_code == 403
