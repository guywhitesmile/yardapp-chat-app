"""Independent test runner: budget coverage, advanced-intelligence verification, role honesty and validation. Deterministic:
no AI provider is called, and the scripted fakes run against the isolated automated-test database."""
from test_audit_corrections import run_py

PRE = r"""
import sys, os, tempfile
sys.path.insert(0, '/app/scripts')
import independent_test as it
from core import CURRENT_ENV
CURRENT_ENV.set('autotest')
from core import db, uid
import ai
"""


class TestRunnerValidation:
    def test_budgets_ids_and_blind_package(self):
        out = run_py(PRE + r"""
d = tempfile.mkdtemp(); pkg = os.path.join(d, 'UT_9'); os.makedirs(pkg + '/inputs')
open(pkg + '/inputs/Reference_pack.xlsx', 'wb').write(b'x'); open(pkg + '/inputs/01_Work.zip', 'wb').write(b'x')
good = {'schema': 'yardapp-test-config-v1', 'test_id': 'UT_9', 'request_id': 'r1', 'authorised_by': 'TEST reviewer', 'fully_fictional': True,
        'no_real_personal_or_confidential_information': True, 'period': {'start': '2026-06-12', 'end': '2026-06-12'},
        'groups': {'01_Work.zip': 'Work'}, 'reference_pack': 'Reference_pack.xlsx', 'approved_budget_usd': 5}
env = {'MAX_BUDGET_USD': '25', 'MAX_TOTAL_BUDGET_USD': '50'}
def ref(cfg, e=env):
    try:
        it.validate(cfg, pkg + '/inputs', e); return None
    except it.Refused as x:
        return str(x)
res = {'good': ref(dict(good)), 'nan': ref({**good, 'approved_budget_usd': 'NaN'}), 'inf': ref({**good, 'approved_budget_usd': float('inf')}),
       'neg': ref({**good, 'approved_budget_usd': -2}), 'cap': ref({**good, 'approved_budget_usd': 30}), 'nocap': ref(dict(good), {}),
       'rq': ref({**good, 'request_id': '../x'}), 'reps_no_total': ref({**good, 'repeats': 3}),
       'reps_low_total': ref({**good, 'repeats': 3, 'approved_total_budget_usd': 10}), 'reps_ok': ref({**good, 'repeats': 3, 'approved_total_budget_usd': 15}),
       'file': ref({**good, 'groups': {'../01_Work.zip': 'Work'}}), 'group': ref({**good, 'groups': {'01_Work.zip': 'Knockeen Accidents'}})}
open(pkg + '/expected_answers.json', 'w').write('{}')
res['blind'] = ref(dict(good))
print(json.dumps(res))
""")
        assert out["good"] is None and out["reps_ok"] is None
        for k in ("nan", "inf", "neg", "cap", "nocap", "rq", "reps_no_total", "reps_low_total", "file", "group", "blind"):
            assert out[k], k
        assert "only config.json and inputs" in out["blind"]


class TestRunnerBudgetAndIntelligence:
    def test_ask_inside_budget_and_fallback_flagged(self):
        out = run_py(PRE + r"""
import ask as A
seen = []
async def fake_ask(body, member=None):
    seen.append(ai.BUDGET_RUN.get())
    return {'answer': 'x', 'parser': 'keyword fallback (AI unavailable)' if 'fallback' in body.question else 'advanced model'}
A.ask = fake_ask
async def main():
    rid = 'TEST_run_' + uid()[:6]; u = {'user_id': 'TEST_tr_' + rid, 'name': 'TEST trainer', 'role': 'trainer'}
    await db.users.insert_one(dict(u))
    try:
        cfg = {'ask': [{'id': 'a', 'question': 'ok question'}, {'id': 'b', 'question': 'fallback question'}]}
        r = await it.ask_questions(cfg, '2026-06-12T17:00:00+00:00', rid, tempfile.mkdtemp())
        print(json.dumps({'seen': seen, 'rid': rid, 'fails': [f['id'] for f in r['advanced_failures']], 'flag': [a.get('advanced_intelligence_failure') for a in r['answers']],
                          'after': ai.BUDGET_RUN.get()}))
    finally:
        await db.users.delete_many({'user_id': u['user_id']})
asyncio.run(main())
""")
        assert out["seen"] == [out["rid"], out["rid"]] and out["after"] is None
        assert out["fails"] == ["b"] and out["flag"] == [None, True]

    def test_failed_request_counted_conservatively_and_reservation_uses_output_limit(self):
        out = run_py(PRE + r"""
import emergentintegrations.llm.chat as C
os.environ.setdefault('ANTHROPIC_API_KEY', 'test-placeholder-never-sent')  # the fake provider below is never contacted
class Boom:
    def __init__(self, **k): pass
    def with_model(self, *a): return self
    async def send_message_with_tools(self, m): raise RuntimeError('provider error')
C.LlmChat = Boom
async def main():
    rid = 'TEST_run_' + uid()[:6]
    await db.replay_runs.insert_one({'id': rid, 'approved_cost_usd': 5.0, 'spent_usd': 0.0, 'reserved_usd': 0.0})
    tok = ai.BUDGET_RUN.set(rid)
    try:
        try:
            await ai.llm_json('s' * 400, 'p' * 4000, kind='TEST_extraction', tier='advanced', meta={})
        except RuntimeError:
            pass
        r = await db.replay_runs.find_one({'id': rid}, {'_id': 0})
        u = await db.ai_usage.find_one({'kind': 'TEST_extraction'}, {'_id': 0}, sort=[('at', -1)])
        print(json.dumps({'spent': r['spent_usd'], 'reserved': r['reserved_usd'], 'cost': u['calc_cost_usd'], 'ok': u['ok'], 'limit': ai._output_limit(),
                          'held': ai.reservation_usd('claude-opus-5-5', '', '', 0, {'claude-opus-5-5': [0, 1e6]})}))
    finally:
        ai.BUDGET_RUN.reset(tok)
        await db.replay_runs.delete_many({'id': rid}); await db.ai_usage.delete_many({'kind': 'TEST_extraction'})
asyncio.run(main())
""")
        assert out["ok"] is False and out["cost"] > 0 and abs(out["spent"] - out["cost"]) < 1e-9 and abs(out["reserved"]) < 1e-9
        assert out["limit"] >= 4096 and abs(out["held"] - out["limit"] * 1.2) < 1e-6


class TestRunnerRoles:
    def test_accounts_views_never_use_henry(self):
        out = run_py(PRE + r"""
async def main():
    from motor.motor_asyncio import AsyncIOMotorClient
    scratch = AsyncIOMotorClient(os.environ['MONGO_URL'])[db.name + '_runnerroles']  # own users, so the shared test users are never touched
    u = {'user_id': 'TEST_tr_' + uid()[:6], 'name': 'TEST trainer', 'role': 'trainer'}
    await scratch.users.insert_one(dict(u))
    it.db = scratch
    try:
        d = tempfile.mkdtemp()
        r = await it.ui_views({'period': {'start': '2026-06-12', 'end': '2026-06-12'}}, '2026-06-12T17:00:00+00:00', d)
        files = [os.path.relpath(os.path.join(p, f), d) for p, _, fs in os.walk(d) for f in fs]
        print(json.dumps({'missing': r['missing_roles'], 'acc_files': [f for f in files if 'accounts' in f],
                          'roles': sorted({v['role'] for v in r['views']}), 'perms': bool(r['views'] and r['views'][0]['permissions'])}))
    finally:
        await scratch.client.drop_database(scratch.name)
asyncio.run(main())
""")
        assert out["missing"] == ["accounts"] and out["acc_files"] == []
        assert out["roles"] == ["trainer"] and out["perms"]
