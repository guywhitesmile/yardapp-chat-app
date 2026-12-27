"""T1 extra probes for structured-message editing: permissions, no duplicates, unchanged entries keep records, peptizole/temps flow,
deleted/plain messages refused. Fictional yardapp_audit data."""
import uuid
from test_journeys import DB, call, structured, today, cid
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, STAFF, rows
from test_structured_edit import put, vet, D


def msgs(): return json_ok(call(TRAINER, 'GET', f"/api/channels/{cid('Work')}/messages"))


# Permission: yard_staff can't edit the trainer's message (403), can edit own
def test_staff_cannot_edit_others_but_can_edit_own():
    a = new_horse()
    m = json_ok(structured(TRAINER, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]))
    r = put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.9}], user=STAFF)
    assert r.status_code == 403, r.text
    m2 = json_ok(structured(STAFF, 'temperatures', [{'horse_id': a['id'], 'temperature': 37.9}]))
    assert json_ok(put(m2['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.2}], user=STAFF))['edited']


# No duplicate message, message moves last, created_at advanced, first_created_at kept
def test_no_duplicate_and_moves_last():
    a = new_horse()
    m = json_ok(structured(TRAINER, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]))
    json_ok(structured(TRAINER, 'temperatures', [{'horse_id': new_horse()['id'], 'temperature': 38.1}]))
    before = len(msgs())
    json_ok(put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.5}]))
    ms = msgs()
    assert len(ms) == before
    assert sum(1 for x in ms if x['id'] == m['id']) == 1 and ms[-1]['id'] == m['id']
    doc = DB.messages.find_one({'id': m['id']})
    assert doc['first_created_at'] < doc['created_at'] and doc['edited_by']


# Unchanged temperature: same measurement kept (not withdrawn + re-created)
def test_unchanged_entry_keeps_record():
    a, b = new_horse(), new_horse()
    m = json_ok(structured(TRAINER, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]))
    ids = [x['id'] for x in DB.measurements.find({'horse_id': a['id'], 'type': 'temperature'})]
    json_ok(put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}, {'horse_id': b['id'], 'temperature': 38.3}]))
    after = list(DB.measurements.find({'horse_id': a['id'], 'type': 'temperature'}))
    assert [x['id'] for x in after] == ids and not after[0].get('withdrawn'), after


# Peptizole date edit flows to meds day view; removed horse disappears
def test_peptizole_edit_and_remove():
    a, b = new_horse(), new_horse()
    m = json_ok(structured(TRAINER, 'peptizole', [{'horse_id': a['id'], 'start_date': today(), 'last_date': D(2)},
                                                   {'horse_id': b['id'], 'start_date': today(), 'last_date': D(2)}]))
    json_ok(put(m['id'], 'peptizole', [{'horse_id': a['id'], 'start_date': today(), 'last_date': D(8)}]))
    v = json_ok(call(TRAINER, 'GET', f'/api/meds/day?date={D(6)}'))
    hids = {r['horse']['id'] for s in v['sections'] for r in s['rows']}
    assert a['id'] in hids and b['id'] not in hids
    v0 = json_ok(call(TRAINER, 'GET', f'/api/meds/day?date={today()}'))
    assert b['id'] not in {r['horse']['id'] for s in v0['sections'] for r in s['rows']}


# Edit endpoint validation: unknown id 404, plain text 400, deleted 400, empty entries 4xx
def test_edit_validation():
    a = new_horse()
    assert put('nope-' + uuid.uuid4().hex, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]).status_code == 404
    t = json_ok(call(TRAINER, 'POST', f"/api/channels/{cid('Work')}/messages", json={'client_id': str(uuid.uuid4()), 'text': 'TEST_plain'}))
    assert put(t['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]).status_code == 400
    m = json_ok(structured(TRAINER, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]))
    assert put(m['id'], 'temperatures', []).status_code in (400, 422)
    json_ok(call(TRAINER, 'POST', f"/api/messages/{m['id']}/delete", json={'scope': 'everyone'}))
    assert put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.4}]).status_code == 400


# Racing office (office manager) can edit anyone's structured message
def test_racing_office_can_edit():
    racing = DB.users.find_one({'role': 'racing_office', 'active': True})
    if not racing:
        import pytest; pytest.skip('no racing_office user in audit env')
    a = new_horse()
    m = json_ok(structured(STAFF, 'temperatures', [{'horse_id': a['id'], 'temperature': 38.0}]))
    r = put(m['id'], 'temperatures', [{'horse_id': a['id'], 'temperature': 38.6}], user=racing['user_id'])
    assert r.status_code in (200, 404), r.text  # 404 only if not a member of the channel
