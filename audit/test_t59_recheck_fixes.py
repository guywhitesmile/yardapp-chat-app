"""Recheck v2 fixes on fictional horses: withdrawing unclear medication, and the Going Racing trip note."""
from test_journeys import DB, call, structured, today
from test_independent_portal_matrix import new_horse, json_ok, TRAINER
from test_independent_ongoing_courses import post, med_day, shift


def test_unclear_withdrawn_keeps_reason_and_source_with_no_dose_or_charge():
    h = new_horse(); ins = post(h, 'other_medication'); iid = ins['id']
    json_ok(call(TRAINER, 'POST', f'/api/meds/courses/{iid}/cancel', json={'reason': 'Vet withdrew it'}))
    after = DB.treatment_instructions.find_one({'id': iid})
    assert after['course']['status'] == 'cancelled' and after['source'] == ins['source']  # the same instruction, source kept
    last = after['course']['history'][-1]
    assert last['action'] == 'cancelled' and last['reason'] == 'Vet withdrew it' and last['before'] == 'frequency_unclear'
    assert not DB.administrations.count_documents({'instruction_id': iid})
    assert not DB.charge_candidates.count_documents({'$or': [{'source.instruction_id': iid}, {'ref.id': iid}, {'horse_id': h['id']}]})
    for d in (today(), shift(1), shift(3)):
        rows, clar = med_day(h, d)
        assert not rows and not clar
    op = DB.operations.find_one({'links': {'$elemMatch': {'collection': 'treatment_instructions', 'id': iid}}})
    assert op['state'] == 'cancelled' and op['outcomes'][-1]['reason'] == 'Vet withdrew it'  # the horse overview agrees


def test_unclear_stopped_in_chat_is_withdrawn():
    h = new_horse(); ins = post(h, 'other_medication')
    m = json_ok(structured(TRAINER, 'other_medication', [{'horse_id': h['id'], 'values': {'product': 'Fictional audit product', 'start': today(), 'status': 'Stopped'}}]))
    assert m['structured']['entries'][0]['status'] == 'saved'
    assert DB.treatment_instructions.find_one({'id': ins['id']})['course']['status'] == 'cancelled'
    assert not med_day(h, today())[1] and not med_day(h, shift(1))[1]


def test_going_racing_trip_note_reaches_chat_dailies_and_driver():
    a, b = new_horse(), new_horse()
    course = 'Sligo'  # a course no other test uses
    for h in (a, b):
        DB.hri_declarations.insert_one({'key': f"{today()}|{course}|{h['name'].casefold()}", 'date': today(), 'racecourse': course, 'horse_id': h['id'],
                                        'horse_name': h['name'], 'active': True, 'fixture': 'audit', 'race': '1', 'off_time': '1:00PM'})
    note = 'Leave by 9, spare rug'
    m = json_ok(structured('demo_racing', 'going_racing', [{'horse_id': h['id'], 'race_date': today(), 'racecourse': course, 'note': note} for h in (a, b)], channel='Racing'))
    assert all(e['status'] == 'saved' for e in m['structured']['entries'])
    assert {e['values'].get('note') for e in DB.structured_entries.find({'message_id': m['id']})} == {note}
    trip = [t for t in json_ok(call('audit_driver', 'GET', f'/api/portal/transport?date={today()}'))['trips'] if t['racecourse'] == course][0]
    assert trip['notes'] == [note] and {x['id'] for x in trip['horses']} >= {a['id'], b['id']}  # once for the trip, horses kept
    daily = [t for t in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={today()}'))['trips'] if t['racecourse'] == course][0]
    assert daily['notes'] == [note]
