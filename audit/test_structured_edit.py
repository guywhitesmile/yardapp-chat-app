"""Editing a structured chat message: unchanged horses keep everything, changed ones are re-recorded, acted-on ones are locked,
and the edit reaches portals, Henry's Dailies, horse records and Accounts. Fictional yardapp_audit data."""
import uuid
from datetime import date, timedelta
from test_journeys import DB, call, structured, today, cid
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, STAFF, rows, tick


def D(n): return (date.fromisoformat(today()) + timedelta(days=n)).isoformat()
def put(mid, t, entries, user=TRAINER): return call(user, 'PUT', f'/api/messages/{mid}/structured', json={'client_id': str(uuid.uuid4()), 'type': t, 'entries': entries})
def vet(h, proc, **v): return {'horse_id': h['id'], 'values': {'procedure': proc, 'status': 'Requested', 'date': today(), **v}}
def dv(h): return [r for r in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={today()}'))['groups'].get('veterinary', []) if h['id'] in r['horse_ids']]
def last_msg(): return json_ok(call(TRAINER, 'GET', f"/api/channels/{cid('Work')}/messages"))[-1]


def test_vet_edit_keeps_changes_and_adds():
    a, b, c = new_horse(), new_horse(), new_horse()
    m = json_ok(structured(TRAINER, 'vet_board', [vet(a, 'Bloods'), vet(b, 'Bloods')]))
    ra, = rows('vet', 'audit_visiting_vet', a['id'])
    json_ok(structured(TRAINER, 'temperatures', [{'horse_id': c['id'], 'temperature': 38.1}]))  # a later message
    r = json_ok(put(m['id'], 'vet_board', [vet(a, 'Bloods'), vet(b, 'X-ray'), vet(c, 'Bloods')]))
    assert r['edited'] and 'X-ray' in r['text']
    lm = last_msg()
    assert lm['id'] == m['id'] and lm['edited'] and [e['horse_id'] for e in lm['structured']['entries']] == [a['id'], b['id'], c['id']]
    (ra2,) = rows('vet', 'audit_visiting_vet', a['id'])
    assert ra2['op_id'] == ra['op_id']  # unchanged horse: same request
    rb = rows('vet', 'audit_visiting_vet', b['id'])
    assert len(rb) == 1 and 'X-ray' in rb[0]['title'], rb
    assert len(rows('vet', 'audit_visiting_vet', c['id'])) == 1
    assert len(dv(b)) == 1 and 'X-ray' in dv(b)[0]['title']
    hb = json_ok(call(TRAINER, 'GET', f"/api/horses/{b['id']}"))
    assert [e['values']['procedure'] for e in hb['structured']] == ['X-ray']


def test_ticked_horse_is_locked_others_editable():
    a, b = new_horse(), new_horse()
    m = json_ok(structured(TRAINER, 'vet_board', [vet(a, 'Bloods'), vet(b, 'Bloods')]))
    (ra,) = rows('vet', 'audit_visiting_vet', a['id'])
    json_ok(tick('vet', 'audit_visiting_vet', ra, stage='done', result='Fictional normal'))
    r = put(m['id'], 'vet_board', [vet(b, 'Bloods')])
    assert r.status_code == 409 and a['name'] in r.json()['detail'], r.text
    r = put(m['id'], 'vet_board', [vet(a, 'X-ray'), vet(b, 'Bloods')])
    assert r.status_code == 409
    assert json_ok(put(m['id'], 'vet_board', [vet(a, 'Bloods'), vet(b, 'X-ray')]))['edited']
    (ra2,) = rows('vet', 'audit_visiting_vet', a['id'])
    assert ra2['done']  # the tick is kept
    acc = json_ok(call('demo_trainer', 'GET', f'/api/accounts/day?date={today()}'))
    vrows = [r for s in acc['sections'] if s['key'] == 'veterinary' for r in s['jobs'] if a['id'] in r['horse_ids']]
    assert len(vrows) == 1 and not vrows[0]['review'], vrows


def test_done_in_chat_edit_flows_to_accounts():
    a = new_horse()
    m = json_ok(structured(TRAINER, 'vet_board', [vet(a, 'Bloods', status='Completed', details='Fictional result A')]))
    acc = lambda: [r for s in json_ok(call(TRAINER, 'GET', f'/api/accounts/day?date={today()}'))['sections'] if s['key'] == 'veterinary' for r in s['jobs'] if a['id'] in r['horse_ids']]
    assert len(acc()) == 1 and 'result A' in acc()[0]['title'], acc()
    json_ok(put(m['id'], 'vet_board', [vet(a, 'Bloods', status='Completed', details='Fictional result B')]))
    assert len(acc()) == 1 and 'result B' in acc()[0]['title'], acc()
    (rv,) = rows('vet', 'audit_visiting_vet', a['id'])
    assert rv['done']


def test_permissions():
    a = new_horse()
    m = json_ok(structured(STAFF, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]))
    assert put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.4}], user='audit_driver').status_code in (403, 404)
    assert json_ok(put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.4}]))['edited']  # Henry edits a staff member's entry
    ms = [x for x in DB.measurements.find({'horse_id': a['id'], 'type': 'temperature'})]
    assert sorted((x['value'], bool(x.get('withdrawn'))) for x in ms) == [('38.0', True), ('38.4', False)]
    assert put(m['id'], 'leavers', [{'horse_id': a['id'], 'amount_left': '1'}]).status_code == 422  # category stays


def test_medication_edit_and_lock():
    a = new_horse()
    m = json_ok(structured(TRAINER, 'antepsin', [{'horse_id': a['id'], 'start_date': today(), 'last_date': D(3)}]))
    json_ok(put(m['id'], 'antepsin', [{'horse_id': a['id'], 'start_date': today(), 'last_date': D(6)}]))
    live = list(DB.treatment_instructions.find({'horse_id': a['id'], 'withdrawn': {'$ne': True}}))
    assert len(live) == 1 and live[0]['end_date'] == D(6)
    v = json_ok(call(TRAINER, 'GET', f'/api/meds/day?date={D(5)}'))
    assert any(r['horse']['id'] == a['id'] for s in v['sections'] for r in s['rows'])
    json_ok(call(STAFF, 'POST', '/api/meds/confirm', json={'client_id': str(uuid.uuid4()), 'instruction_id': live[0]['id'], 'date': today(), 'status': 'given', 'dose': 1}))
    r = put(m['id'], 'antepsin', [{'horse_id': a['id'], 'start_date': today(), 'last_date': D(2)}])
    assert r.status_code == 409 and 'doses' in r.json()['detail']


def declare(h, course, day):
    DB.hri_declarations.update_one({'key': f"{day}|{course}|{h['name'].casefold()}"}, {'$set': {'date': day, 'racecourse': course, 'race': '1', 'off_time': '1:00PM',
                                    'race_name': 'Fictional Race', 'horse_name': h['name'], 'horse_id': h['id'], 'active': True, 'fixture': 'audit'}}, upsert=True)


def test_going_racing_edit_staff_and_horses():
    a, b = new_horse(), new_horse()
    for h in (a, b):
        declare(h, 'Navan', today())
    staff = json_ok(call(TRAINER, 'GET', '/api/portal/staff'))[:2]
    g = lambda h, s: {'horse_id': h['id'], 'race_date': today(), 'racecourse': 'Navan', 'staff_ids': [x['user_id'] for x in s]}
    m = json_ok(structured(TRAINER, 'going_racing', [g(a, staff[:1]), g(b, staff[:1])]))
    json_ok(call('audit_driver', 'POST', '/api/portal/transport/tick', json={'date': today(), 'racecourse': 'Navan', 'kind': 'horse', 'id': a['id'], 'went': True}))
    r = put(m['id'], 'going_racing', [g(b, staff[:1])])
    assert r.status_code == 409 and a['name'] in r.json()['detail']
    json_ok(put(m['id'], 'going_racing', [g(a, staff), g(b, staff)]))  # staff change: every horse kept, ticks kept
    t = [t for t in json_ok(call(TRAINER, 'GET', f'/api/portal/transport?date={today()}'))['trips'] if t['racecourse'] == 'Navan' and any(h['id'] == a['id'] for h in t['horses'])][0]
    assert {s['id'] for s in t['staff']} >= {x['user_id'] for x in staff}
    assert next(h for h in t['horses'] if h['id'] == a['id']).get('went') is True



def test_edit_history_versions():
    a, b = new_horse(), new_horse()
    m = json_ok(structured(STAFF, 'vet_board', [vet(a, 'Bloods')]))
    json_ok(put(m['id'], 'vet_board', [vet(a, 'X-ray')]))
    json_ok(put(m['id'], 'vet_board', [vet(a, 'X-ray'), vet(b, 'Bloods')]))
    v = json_ok(call(STAFF, 'GET', f"/api/messages/{m['id']}/edits"))
    assert [x['n'] for x in v] == [2, 1, 0] and v[0]['current'] and v[-1]['original']
    assert [len(x['structured']['entries']) for x in v] == [2, 1, 1]
    assert 'Bloods' in v[-1]['text'] and 'X-ray' in v[1]['text']
    assert v[-1]['by_name'] != v[0]['by_name'] and v[0]['by_name'] == v[1]['by_name']
    assert v[-1]['at'] < v[1]['at'] <= v[0]['at']
    assert call('audit_driver', 'GET', f"/api/messages/{m['id']}/edits").status_code in (403, 404)  # not in this chat
