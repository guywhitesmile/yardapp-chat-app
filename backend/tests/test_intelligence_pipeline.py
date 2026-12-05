"""Independent Test 001 corrections: full pipeline from interpretation to final operational records. The AI provider is replaced
by a scripted interpreter (what a correct reading of each message looks like), so every test is deterministic and checks the
records the application writes: operations, per-horse outcomes, specialist records, measurements and potential charges."""
from test_audit_corrections import run_py

HARNESS = r"""
import re
from datetime import datetime, timedelta, timezone
from core import db, uid, TZ
import ai, ledger
T = uid()[:6]
H = {'H1': 'TEST_pl_h1_' + T, 'H2': 'TEST_pl_h2_' + T}
NAMES = {'H1': 'TEST Pipeline Alpha ' + T, 'H2': 'TEST Pipeline Bravo ' + T}
U = {r: {'user_id': f'TEST_pl_{r}_{T}', 'name': f'TEST_{r}_{T}', 'role': r, 'barn_ids': []}
     for r in ('trainer', 'barn_manager', 'yard_staff', 'vet', 'racing_office')}
CH = {}
SCRIPT = {}
PROMPTS = []
BASE = datetime.now(TZ).replace(hour=6, minute=0, second=0, microsecond=0)
TODAY = BASE.date().isoformat()
TOMORROW = (BASE + timedelta(days=1)).date().isoformat()
MONDAY = (BASE + timedelta(days=7 - BASE.weekday())).date().isoformat()
N = [0]

def acts(prompt):
    m = re.search(r'OPEN_ACTIVITIES \(.*?\): (\[.*\])\n', prompt)
    return json.loads(m.group(1)) if m else []

def ref(prompt, needle):
    return next((a['id'] for a in acts(prompt) if needle.lower() in (a['title'] or '').lower()), None)

def reading(prompt):
    m = re.search(r'RECENT_READINGS: (\[.*\])\n', prompt)
    return json.loads(m.group(1))[0]['id'] if m else None

async def fake(system, prompt, images=None, kind='extraction', tier='advanced', meta=None):
    if kind != 'extraction':
        return {'answers': []}
    PROMPTS.append(prompt)
    text = re.search(r'<message>\n(.*)\n</message>', prompt, re.S).group(1)
    items = SCRIPT[text](prompt)
    return {'classification': 'instruction', 'items': [{'confidence': 0.95, 'summary': text, **i} for i in items]}
ai.llm_json = fake

def nm(*k):
    return [NAMES[x] for x in k]

async def setup(*groups):
    await db.horses.insert_many([{'id': H[k], 'name': NAMES[k], 'aliases': [], 'status': 'active', 'barn_id': None} for k in H])
    await db.users.insert_many([{**u, 'id': u['user_id'], 'active': True} for u in U.values()])
    for g in groups:
        cid = 'TEST_pl_ch_' + uid()[:8]
        CH[g] = cid
        await db.channels.insert_one({'id': cid, 'name': g})
        await db.memberships.insert_many([{'id': uid(), 'channel_id': cid, 'user_id': u['user_id']} for u in U.values()])

async def say(group, role, text, items):
    SCRIPT[text] = items
    N[0] += 1
    at = (BASE + timedelta(minutes=10 * N[0])).astimezone(timezone.utc).isoformat()
    m = {'id': 'TEST_pl_m_' + uid()[:10], 'channel_id': CH[group], 'author_id': U[role]['user_id'], 'text': text, 'created_at': at, 'attachment_ids': [], 'client_id': uid()}
    await db.messages.insert_one(dict(m))
    await ai.process_message(U[role], m)
    return m

async def ops():
    return [o async for o in db.operations.find({'horse_ids': {'$in': list(H.values())}, 'merged_into': None}, {'_id': 0})]

async def op_titled(needle):
    return next(o for o in await ops() if needle.lower() in (o.get('title') or '').lower())

async def statuses():
    ps = [p async for p in db.proposals.find({'channel_id': {'$in': list(CH.values())}}, {'_id': 0, 'items': 1})]
    return [i['status'] for p in ps for i in p['items']]

async def charges(code=None):
    q = {'horse_id': {'$in': list(H.values())}, **({'service_code': code} if code else {})}
    return [c async for c in db.charge_candidates.find(q, {'_id': 0})]

async def cleanup():
    hs = list(H.values())
    for c in ('plans', 'service_requests', 'measurements', 'observations', 'charge_candidates', 'events'):
        await db[c].delete_many({'$or': [{'horse_id': {'$in': hs}}, {'horse_ids': {'$in': hs}}]})
    await db.operations.delete_many({'horse_ids': {'$in': hs}})
    await db.proposals.delete_many({'channel_id': {'$in': list(CH.values())}})
    await db.messages.delete_many({'channel_id': {'$in': list(CH.values())}})
    await db.memberships.delete_many({'channel_id': {'$in': list(CH.values())}})
    await db.channels.delete_many({'id': {'$in': list(CH.values())}})
    await db.users.delete_many({'user_id': {'$in': [u['user_id'] for u in U.values()]}})
    await db.horses.delete_many({'id': {'$in': hs}})

async def run(body):
    try:
        out = await body()
    finally:
        await cleanup()
    print(json.dumps(out, default=str))
"""


def pipeline(body: str) -> dict:
    return run_py(HARNESS + body + "\nasyncio.run(run(main))\n")


class TestMultiHorseOutcomes:
    def test_mixed_outcomes_each_horse_keeps_own_status_dates_and_charge(self):
        out = pipeline("""
async def main():
    await setup('TEST Work')
    await say('TEST Work', 'trainer', 'Please get both checked by the vet today.', lambda p: [
        {'type': 'instruction', 'horse_mentions': nm('H1', 'H2'), 'title': 'Vet check both today', 'category': 'vet', 'due_local': TODAY}])
    await say('TEST Work', 'trainer', 'Leave Bravo until tomorrow, Alpha today only.', lambda p: [
        {'type': 'instruction_update', 'horse_mentions': nm('H2'), 'title': 'Vet check moved', 'task_ref': ref(p, 'vet check'), 'new_due_local': TOMORROW}])
    await say('TEST Work', 'vet', 'Alpha examined, small scrape cleaned and dressed.', lambda p: [
        {'type': 'activity_completed', 'horse_mentions': nm('H1'), 'title': 'Vet examined Alpha', 'category': 'vet', 'task_ref': ref(p, 'vet check'),
         'billable': True, 'charge_hint': 'Vet examination'}])
    o = await op_titled('vet check')
    rows = (await ledger.dailies2(TODAY, {**U['trainer'], 'role': 'trainer'}))['groups'].get('vet_treatments', [])
    view = ledger.view_as_of(o, TODAY)
    return {'outcomes': o['horse_outcomes'], 'state': o['state'], 'h2_date': o['horse_details'][H['H2']]['occurred_date'],
            'h1_date': o['horse_details'][H['H1']]['occurred_date'], 'op_date': o['occurred_date'], 'title': o['title'],
            'evidence': len(o['evidence']), 'n_ops': len(await ops()), 'charges': [(c['horse_id'], c['op_id'] == o['id']) for c in await charges()],
            'rows': sorted((r['horses'][0], r['state']) for r in rows if r['op_id'] == o['id']), 'day_view': view['horse_outcomes'],
            'plans': await db.plans.count_documents({'horse_ids': {'$in': list(H.values())}}), 'H': H, 'N': NAMES,
            'needs_verif': [p.get('needs_verification') async for p in db.plans.find({'horse_ids': H['H1']}, {'_id': 0})]}
""")
        H, N = out["H"], out["N"]
        assert out["outcomes"] == {H["H1"]: "reported_completed", H["H2"]: "rescheduled"}
        assert out["state"] == "mixed" and out["n_ops"] == 1 and out["evidence"] == 3 and out["plans"] == 2
        assert out["h1_date"] == out["op_date"] and out["h2_date"] > out["h1_date"]
        assert out["title"] == "Vet check both today"
        assert out["charges"] == [[H["H1"], True]]
        assert out["rows"] == sorted([[N["H1"], "reported_completed"], [N["H2"], "rescheduled"]])
        assert out["day_view"][H["H1"]] == "reported_completed" and out["day_view"][H["H2"]] == "rescheduled"
        assert out["needs_verif"] == [False]  # reported by the vet: no verification card


class TestPartialCancellationAndRescheduling:
    def test_group_context_partial_cancel_and_repeated_confirmation(self):
        out = pipeline("""
async def main():
    await setup('TEST Ted / Chiropractor')
    g = 'TEST Ted / Chiropractor'
    await say(g, 'trainer', 'Can you see Alpha and Bravo on Monday?', lambda p: [
        {'type': 'instruction', 'horse_mentions': nm('H1', 'H2'), 'title': 'Chiropractor for both Monday', 'category': 'chiropractor', 'due_local': MONDAY}])
    await say(g, 'yard_staff', 'Monday at 10 works.', lambda p: [
        {'type': 'confirmation', 'horse_mentions': [], 'title': 'Time fixed', 'task_ref': ref(p, 'chiropractor'), 'new_due_local': MONDAY + 'T10:00'}])
    await say(g, 'trainer', 'Actually Alpha only, Bravo not needed.', lambda p: [
        {'type': 'instruction_cancel', 'horse_mentions': nm('H2'), 'title': 'Bravo dropped', 'task_ref': ref(p, 'chiropractor')}])
    await say(g, 'yard_staff', 'Confirmed Alpha only Monday 10.', lambda p: [
        {'type': 'confirmation', 'horse_mentions': nm('H1'), 'title': 'Confirmed', 'task_ref': ref(p, 'chiropractor')}])
    await say(g, 'yard_staff', 'Grand so.', lambda p: [{'type': 'confirmation', 'horse_mentions': [], 'title': 'x', 'task_ref': 'not-a-real-id'}])
    o = await op_titled('chiropractor')
    pl = {p['horse_ids'][0]: p async for p in db.plans.find({'horse_ids': {'$in': list(H.values())}}, {'_id': 0})}
    return {'outcomes': o['horse_outcomes'], 'group': o['group'], 'category': o['category'], 'evidence': len(o['evidence']), 'n_ops': len(await ops()),
            'h1_time': pl[H['H1']].get('time_specified'), 'h1_date': pl[H['H1']].get('planned_date'), 'statuses': await statuses(),
            'purpose_in_prompt': 'chiropractic' in PROMPTS[0], 'H': H, 'MONDAY': MONDAY}
""")
        H = out["H"]
        assert out["outcomes"] == {H["H1"]: "planned", H["H2"]: "cancelled"}
        assert out["category"] == "chiropractor" and out["group"] == "services" and out["purpose_in_prompt"]
        assert out["n_ops"] == 1 and out["evidence"] == 4
        assert out["h1_time"] is True and out["h1_date"] == out["MONDAY"]
        assert "needs_clarification" not in out["statuses"]


class TestRepeatedAndSeparateServices:
    def test_repeat_confirmation_makes_no_second_charge_separate_visit_does(self):
        out = pipeline("""
async def main():
    await setup('TEST Horses for clipping', 'TEST Work')
    c = 'TEST Horses for clipping'
    await say(c, 'trainer', 'Clip Alpha and Bravo today please.', lambda p: [
        {'type': 'service_request', 'horse_mentions': nm('H1', 'H2'), 'title': 'Clip both', 'service': 'clipping', 'due_local': TODAY}])
    await say(c, 'yard_staff', 'Alpha clipped, full clip.', lambda p: [
        {'type': 'service_completed', 'horse_mentions': nm('H1'), 'title': 'Alpha clipped', 'service': 'clipping', 'task_ref': ref(p, 'clipping')}])
    await say(c, 'yard_staff', 'Alpha full clip finished (same one).', lambda p: [
        {'type': 'service_completed', 'horse_mentions': nm('H1'), 'title': 'Alpha clip finished', 'service': 'clipping', 'task_ref': ref(p, 'clipping'),
         'notes': 'full clip'}])
    await say(c, 'trainer', "Cancel Bravo's clip today.", lambda p: [
        {'type': 'instruction_cancel', 'horse_mentions': nm('H2'), 'title': 'Bravo clip off', 'task_ref': ref(p, 'clipping'), 'new_due_local': None}])
    await say(c, 'yard_staff', 'OK Bravo not clipped.', lambda p: [
        {'type': 'confirmation', 'horse_mentions': nm('H2'), 'title': 'Not clipped', 'task_ref': ref(p, 'clipping')}])
    w = 'TEST Work'
    await say(w, 'barn_manager', 'Farrier did Alpha front shoes this morning.', lambda p: [
        {'type': 'service_completed', 'horse_mentions': nm('H1'), 'title': 'Front shoes', 'service': 'farrier'}])
    await say(w, 'barn_manager', 'Farrier back again this afternoon, Alpha lost a hind shoe, replaced.', lambda p: [
        {'type': 'service_completed', 'horse_mentions': nm('H1'), 'title': 'Hind shoe replaced', 'service': 'farrier', 'separate_occasion': True}])
    o = await op_titled('clipping')
    return {'clip': [(x['horse_id'], x['status']) for x in await charges('CLIP')], 'farr': len(await charges('FARR')),
            'outcomes': o['horse_outcomes'], 'evidence': len(o['evidence']), 'h2_date': o['horse_details'][H['H2']]['occurred_date'], 'TODAY': TODAY,
            'clip_requests': await db.service_requests.count_documents({'horse_id': {'$in': list(H.values())}, 'service': 'clipping'}), 'H': H}
""")
        H = out["H"]
        assert len(out["clip"]) == 1 and out["clip"][0][0] == H["H1"]
        assert out["clip_requests"] == 2
        assert out["outcomes"] == {H["H1"]: "reported_completed", H["H2"]: "cancelled"}
        assert out["evidence"] == 5 and out["h2_date"] == out["TODAY"]  # a cancelled booking keeps its planned day
        assert out["farr"] == 2

    def test_cross_group_completion_and_reschedule_of_one_horse(self):
        out = pipeline("""
async def main():
    await setup('TEST Work', 'TEST Gallops')
    await say('TEST Work', 'barn_manager', 'Farrier booked for Alpha and Bravo this afternoon.', lambda p: [
        {'type': 'service_request', 'horse_mentions': nm('H1', 'H2'), 'title': 'Farrier both', 'service': 'farrier', 'due_local': TODAY}])
    await say('TEST Gallops', 'barn_manager', 'Farrier finished Alpha, Bravo not done yet.', lambda p: [
        {'type': 'service_completed', 'horse_mentions': nm('H1'), 'title': 'Alpha shod', 'service': 'farrier', 'task_ref': ref(p, 'farrier')},
        {'type': 'confirmation', 'horse_mentions': nm('H2'), 'title': 'Bravo still to do', 'task_ref': ref(p, 'farrier')}])
    await say('TEST Work', 'barn_manager', 'Indigo had front shoes replaced and hind shoes checked.'.replace('Indigo', 'Alpha'), lambda p: [
        {'type': 'confirmation', 'horse_mentions': nm('H1'), 'title': 'Detail', 'task_ref': ref(p, 'farrier'), 'notes': 'front shoes replaced, hinds checked'}])
    await say('TEST Work', 'trainer', 'Leave Bravo until Monday instead.', lambda p: [
        {'type': 'instruction_update', 'horse_mentions': nm('H2'), 'title': 'Bravo farrier Monday', 'task_ref': ref(p, 'farrier'), 'new_due_local': MONDAY}])
    o = await op_titled('farrier')
    return {'outcomes': o['horse_outcomes'], 'h2': o['horse_details'][H['H2']]['occurred_date'], 'channels': len(set(e['channel_id'] for e in o['evidence'])),
            'charges': len(await charges('FARR')), 'n_ops': len(await ops()), 'details': [d['text'] for d in o.get('details') or []], 'H': H, 'MONDAY': MONDAY}
""")
        H = out["H"]
        assert out["outcomes"] == {H["H1"]: "reported_completed", H["H2"]: "rescheduled"}
        assert out["h2"] == out["MONDAY"] and out["channels"] == 2 and out["n_ops"] == 1
        assert out["charges"] == 1
        assert "front shoes replaced, hinds checked" in out["details"]


    def test_booking_time_fixed_stays_planned_and_moved_booking_is_rescheduled(self):
        out = pipeline("""
async def main():
    await setup('TEST Ted / Chiropractor')
    g = 'TEST Ted / Chiropractor'
    await say(g, 'trainer', 'Can Ted see Alpha and Bravo on Monday?', lambda p: [
        {'type': 'service_request', 'horse_mentions': nm('H1', 'H2'), 'title': 'Chiro both', 'service': 'chiropractor', 'due_local': MONDAY}])
    await say(g, 'yard_staff', 'Monday at 10 works.', lambda p: [
        {'type': 'instruction_update', 'horse_mentions': [], 'title': 'Time', 'task_ref': ref(p, 'chiropractor'), 'new_due_local': MONDAY + 'T10:00'}])
    await say(g, 'trainer', 'Move Bravo to Tuesday.', lambda p: [
        {'type': 'instruction_update', 'horse_mentions': nm('H2'), 'title': 'Bravo Tuesday', 'task_ref': ref(p, 'chiropractor'), 'new_due_local': TOMORROW}])
    o = await op_titled('chiropractor')
    return {'outcomes': o['horse_outcomes'], 'cat': o['category'], 'H': H, 'h1_at': o['horse_details'][H['H1']]['occurred_at']}
""")
        H = out["H"]
        assert out["outcomes"] == {H["H1"]: "planned", H["H2"]: "rescheduled"} and out["cat"] == "chiropractor"
        from datetime import datetime
        from zoneinfo import ZoneInfo
        assert datetime.fromisoformat(out["h1_at"]).astimezone(ZoneInfo("Europe/Dublin")).strftime("%H:%M") == "10:00"


class TestMeasurements:
    def test_clear_readings_captured_without_questions_and_corrections_applied(self):
        out = pipeline("""
async def main():
    await setup('TEST Work')
    w = 'TEST Work'
    await say(w, 'yard_staff', 'Alpha temp 38.6 C this morning.', lambda p: [
        {'type': 'measurement', 'horse_mentions': nm('H1'), 'measure_type': 'temperature', 'value': '38.6', 'value_unit': 'C', 'part_of_day': 'morning'}])
    await say(w, 'yard_staff', 'Correction 37.8 C, typed wrong.', lambda p: [
        {'type': 'measurement', 'horse_mentions': [], 'measure_type': 'temperature', 'value': '37.8', 'value_unit': 'C', 'corrects_ref': reading(p)}])
    await say(w, 'yard_staff', 'Bravo weighed 486 kg.', lambda p: [
        {'type': 'measurement', 'horse_mentions': nm('H2'), 'measure_type': 'weight', 'value': '486', 'value_unit': 'kg'}])
    await say(w, 'yard_staff', 'Alpha temp 37.6 C this evening.', lambda p: [
        {'type': 'measurement', 'horse_mentions': nm('H1'), 'measure_type': 'temperature', 'value': '37.6', 'value_unit': 'C', 'part_of_day': 'evening'}])
    ms = [m async for m in db.measurements.find({'horse_id': {'$in': list(H.values())}}, {'_id': 0}).sort('occurred_at', 1)]
    os_ = {o['links'][0]['id']: o for o in await ops()}
    first = os_[ms[0]['id']]
    return {'statuses': await statuses(), 'values': [(m['horse_id'], m['type'], m['value']) for m in ms],
            'orig': ms[0].get('original_value'), 'hist': [h.get('before') for h in ms[0].get('history') or []],
            'title': first['title'], 'abnormal': first.get('abnormal'), 'op_at': [o.get('occurred_at') for o in os_.values()],
            'prec': sorted(o['occurred_precision'] for o in os_.values()), 'op_hist': [h['correction']['before'].get('value') for h in first['history'] if h.get('correction')],
            'n_ops': len(os_), 'H': H}
""")
        H = out["H"]
        assert set(out["statuses"]) == {"auto_captured"}
        assert sorted(map(tuple, out["values"])) == sorted([(H["H1"], "temperature", "37.8"), (H["H2"], "weight", "486"), (H["H1"], "temperature", "37.6")])
        assert out["orig"] == "38.6" and out["hist"] == [{"value": "38.6", "unit": "C"}] and out["op_hist"] == ["38.6"]
        assert out["title"] == "Temperature 37.8C (morning)" and out["abnormal"] is False
        assert out["n_ops"] == 3 and all(a is None for a in out["op_at"])
        assert out["prec"] == ["part_of_day", "part_of_day", "reported"]


class TestMovementsAndRacing:
    def test_completed_movements_keep_occurrence_time_and_cancelled_trip_closes(self):
        out = pipeline("""
async def main():
    await setup('TEST Work', 'TEST H de B Travel')
    w, t = 'TEST Work', 'TEST H de B Travel'
    await say(w, 'yard_staff', 'Alpha has gone out to the paddock.', lambda p: [
        {'type': 'movement', 'horse_mentions': nm('H1'), 'title': 'Alpha turned out', 'movement_stage': 'completed', 'occurred_local': TODAY}])
    await say(t, 'racing_office', 'Bravo returned from Site C at 16:15.', lambda p: [
        {'type': 'movement', 'horse_mentions': nm('H2'), 'title': 'Bravo returned from Site C', 'movement_stage': 'completed', 'occurred_local': TODAY + 'T16:15'}])
    await say(t, 'barn_manager', 'Bravo back in his box now.', lambda p: [
        {'type': 'activity_completed', 'horse_mentions': nm('H2'), 'title': 'Back in box', 'task_ref': ref(p, 'returned')}])
    await say(t, 'racing_office', 'Transport requested for Alpha tomorrow to Site B.', lambda p: [
        {'type': 'movement', 'horse_mentions': nm('H1'), 'title': 'Transport Alpha to Site B', 'movement_stage': 'proposed', 'due_local': TOMORROW}])
    await say(t, 'trainer', "Cancel tomorrow's trip for Alpha.", lambda p: [
        {'type': 'instruction_cancel', 'horse_mentions': nm('H1'), 'title': 'Trip off', 'task_ref': ref(p, 'transport')}])
    await say(t, 'racing_office', 'Cancelled, no transport booked.', lambda p: [
        {'type': 'movement', 'horse_mentions': nm('H1'), 'title': 'Trip cancelled', 'movement_stage': 'cancelled'}])
    ret, out_, trip = await op_titled('returned'), await op_titled('turned out'), await op_titled('transport')
    return {'turnout': out_['state'], 'ret': ret['state'], 'ret_at': ret['occurred_at'], 'ret_prec': ret['occurred_precision'], 'ret_ev': len(ret['evidence']),
            'trip': trip['state'], 'n_ops': len(await ops())}
""")
        assert out["turnout"] == "reported_completed" and out["ret"] == "reported_completed" and out["trip"] == "cancelled"
        assert out["ret_prec"] == "time" and out["ret_at"].startswith(("2", "1")) and out["ret_ev"] == 2 and out["n_ops"] == 3
        from datetime import datetime
        from zoneinfo import ZoneInfo
        assert datetime.fromisoformat(out["ret_at"]).astimezone(ZoneInfo("Europe/Dublin")).strftime("%H:%M") == "16:15"

    def test_racing_entry_hold_and_withdrawal_lifecycle(self):
        out = pipeline("""
async def main():
    await setup('TEST Racing')
    r = 'TEST Racing'
    sat = (BASE + timedelta(days=(5 - BASE.weekday()) % 7 or 7)).date().isoformat()
    await say(r, 'racing_office', 'Alpha entered for Saturday at Track A.', lambda p: [
        {'type': 'activity_completed', 'horse_mentions': nm('H1'), 'title': 'Alpha entered at Track A', 'category': 'racing_travel', 'racing_stage': 'entered', 'due_local': sat, 'billable': True, 'charge_hint': 'Race entry fee'}])
    await say(r, 'trainer', 'Do not declare yet.', lambda p: [
        {'type': 'instruction', 'horse_mentions': nm('H1'), 'title': 'Hold Alpha declaration', 'category': 'racing_travel', 'racing_stage': 'declaration_hold'}])
    await say(r, 'racing_office', 'Entry confirmed, declaration still pending.', lambda p: [
        {'type': 'confirmation', 'horse_mentions': nm('H1'), 'title': 'Entry confirmed', 'task_ref': ref(p, 'entered')}])
    await say(r, 'trainer', 'Withdraw Alpha from that entry please.', lambda p: [
        {'type': 'instruction', 'horse_mentions': nm('H1'), 'title': 'Withdraw Alpha from Track A', 'category': 'racing_travel', 'racing_stage': 'withdrawn'}])
    await say(r, 'racing_office', 'Withdrawal confirmed.', lambda p: [
        {'type': 'activity_completed', 'horse_mentions': nm('H1'), 'title': 'Withdrawn', 'task_ref': ref(p, 'withdraw')}])
    e, h, w = await op_titled('entered'), await op_titled('hold'), await op_titled('withdraw')
    hp = await db.plans.find_one({'op_id': h['id']}, {'_id': 0})
    return {'entry': (e['state'], e.get('stage'), len(e['evidence'])), 'hold': h['state'], 'superseded': bool(hp.get('superseded_by')),
            'withdraw': w['state'], 'stages': sorted(o.get('stage') or '' for o in await ops()), 'charges_off': len(await charges())}
""")
        assert out["entry"] == ["reported_completed", "entered", 2]
        assert out["hold"] == "cancelled" and out["superseded"]
        assert out["withdraw"] == "reported_completed" and "declared" not in out["stages"]
        assert out["charges_off"] == 0  # race entry fees: no charge until Accounts enables the billing rule

    def test_race_entry_fee_flagged_only_when_accounts_enables_it_and_never_approved(self):
        out = pipeline("""
async def main():
    from core import get_config, set_config
    before = await get_config('billing_rules', None)
    await setup('TEST Racing')
    try:
        await set_config('billing_rules', {'race_entry_fees': True}, 'TEST')
        await say('TEST Racing', 'racing_office', 'Alpha entered at Track B.', lambda p: [
            {'type': 'activity_completed', 'horse_mentions': nm('H1'), 'title': 'Alpha entered', 'category': 'racing_travel', 'racing_stage': 'entered',
             'billable': True, 'charge_hint': 'Race entry fee'}])
        return {'charges': [(c['service_code'], c['status']) for c in await charges()]}
    finally:
        await set_config('billing_rules', before or {}, 'TEST')
""")
        assert len(out["charges"]) == 1 and out["charges"][0][0] == "RACE"
        assert out["charges"][0][1] not in ("approved", "transferred")


class TestGroupAwareness:
    def test_named_horse_with_nothing_found_gets_one_recheck_only(self):
        out = run_py("""
import ai
calls = []
async def fake(system, prompt, images=None, kind='extraction', tier='advanced', meta=None):
    calls.append(meta.get('escalation')); return {'items': [{'type': 'note'}] if 'RECHECK' in prompt else []}
ai.llm_json = fake
async def main():
    d, t = await ai.extract('p', [], 'Clip Bob today', ['hid'], {}, mode='advanced_only')
    d2, t2 = await ai.extract('p', [], 'thanks all', None, {}, mode='advanced_only')
    print(json.dumps({'calls': calls, 'items': len(d['items']), 'items2': len(d2['items'])}))
asyncio.run(main())
""")
        assert out == {"calls": ["advanced_only", "recheck:no_items_but_horse_named", "advanced_only"], "items": 1, "items2": 0}
    def test_group_purpose_and_categories(self):
        out = run_py("""
import ai, activities
print(json.dumps({'chiro': ai.group_purpose({'name': 'Ted / Chiropractor'}), 'travel': ai.group_purpose({'name': 'H de B Travel'}),
                  'gallops': ai.group_purpose({'name': 'Gallops and Entries'}), 'stated': ai.group_purpose({'name': 'Work', 'purpose': 'TEST_ purpose'}),
                  'none': ai.group_purpose({'name': 'Zzz'}), 'cat': activities.category_for({'service': 'chiropractor'}),
                  'kw': activities.category_for({'title': 'chiro to see him Monday'})}))
""")
        assert "chiropractic" in out["chiro"] and "movements" in out["travel"] and "gallops" in out["gallops"] and "race entries" in out["gallops"]
        assert out["stated"] == "TEST_ purpose" and out["none"] == "not stated"
        assert out["cat"] == "chiropractor" and out["kw"] == "chiropractor"
