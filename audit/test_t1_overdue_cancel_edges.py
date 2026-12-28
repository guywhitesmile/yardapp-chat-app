"""T1 edge cases for the 'banner only' rule on supplier work (iteration 65). Local fictional _audit DB only."""
import pytest
from test_journeys import DB, call, D, structured
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, PORTALS
from test_independent_post_corrections import outcome, dr, ch
assert DB.name.endswith('_audit')


# Moved away and then moved back to the original day: it is work on that day again (not banner-only)
def test_moved_away_then_back_is_work_again_on_original_day():
    h = new_horse()
    structured(TRAINER, 'vet_board', [{'horse_id': h['id'], 'values': {'procedure': 'Bloods', 'status': 'Requested', 'date': D(1)}}])
    r, = dr(h, D(1))
    json_ok(outcome(r['op_id'], user='audit_visiting_vet', action='reschedule', new_date=D(3), reason='AUDIT away'))
    assert not dr(h, D(1)) and dr(h, D(3))
    json_ok(outcome(r['op_id'], user='audit_visiting_vet', action='reschedule', new_date=D(1), reason='AUDIT back again'))
    assert dr(h, D(1)), 'moved back to its original day: it should be a work card on that day again'
    assert not dr(h, D(3))


# Overdue cancel then reopened by Henry: the historical day shows the card again
def test_overdue_cancel_then_reopen_restores_card():
    h = new_horse(); p, u, _ = PORTALS['farrier']
    structured(TRAINER, 'farrier', [{'horse_id': h['id'], 'values': {'activity': 'Full set', 'status': 'Requested', 'date': D(-2)}}])
    op = DB.operations.find_one({'horse_ids': h['id'], 'withdrawn': {'$ne': True}}, {'_id': 0})
    json_ok(outcome(op['id'], user=u, action='cancel', reason='AUDIT no'))
    assert not dr(h, D(-2))
    json_ok(outcome(op['id'], user=TRAINER, action='reopen', reason='AUDIT taken back'))
    assert dr(h, D(-2)), 'cancellation taken back: work card back on the day it was due'


# Multi-horse overdue work, only one horse cancelled: the other horse keeps its card on the historical day
def test_partial_overdue_cancel_keeps_other_horse():
    a, b = new_horse(), new_horse()
    structured(TRAINER, 'vet_board', [{'horse_id': x['id'], 'values': {'procedure': 'Bloods', 'status': 'Requested', 'date': D(-2)}} for x in (a, b)])
    ra, = dr(a, D(-2))
    json_ok(outcome(ra['op_id'], user='audit_visiting_vet', action='cancel', reason='AUDIT one only', horse_ids=[a['id']]))
    assert not dr(a, D(-2)), 'cancelled horse gone'
    assert dr(b, D(-2)), 'other horse still has its card'
    assert ch(a, D(-2)) and not [c for c in ch(b, D(-2)) if b['name'] in c['horses'] and a['name'] not in c['horses']]


# Overdue supplier work cancelled by Henry himself (not the supplier): banner-only too, by_as None
def test_overdue_cancelled_by_henry_banner_only():
    h = new_horse()
    structured(TRAINER, 'physio', [{'horse_id': h['id'], 'values': {'status': 'Requested', 'date': D(-2)}}])
    op = DB.operations.find_one({'horse_ids': h['id'], 'withdrawn': {'$ne': True}}, {'_id': 0})
    json_ok(outcome(op['id'], user=TRAINER, action='cancel', reason='AUDIT Henry no'))
    assert not dr(h, D(-2)) and not dr(h, D(0))
    c, = ch(h, D(-2))
    assert c['by_as'] is None and c['by_name'] and c['reason'] == 'AUDIT Henry no'


# Overdue work rescheduled by supplier to the future: gone from historical day, on the new day
def test_overdue_rescheduled_by_supplier():
    h = new_horse(); p, u, _ = PORTALS['clipping']
    structured(TRAINER, 'clipping', [{'horse_id': h['id'], 'values': {'clip': 'Trace', 'status': 'Needs clipping', 'date': D(-2)}}])
    op = DB.operations.find_one({'horse_ids': h['id'], 'withdrawn': {'$ne': True}}, {'_id': 0})
    json_ok(outcome(op['id'], user=u, action='reschedule', new_date=D(2), reason='AUDIT later'))
    assert not dr(h, D(-2)) and not dr(h, D(0)) and dr(h, D(2))
    c, = ch(h, D(-2))
    assert c['action'] == 'reschedule' and c['to_date'] == D(2) and c['by_as'] == 'clipper'


# Portals unaffected: vet portal on the historical day still lists the cancelled row (greyed) — record what it does
def test_vet_portal_on_historical_day_after_cancel():
    h = new_horse()
    structured(TRAINER, 'vet_board', [{'horse_id': h['id'], 'values': {'procedure': 'Bloods', 'status': 'Requested', 'date': D(-2)}}])
    op = DB.operations.find_one({'horse_ids': h['id'], 'withdrawn': {'$ne': True}}, {'_id': 0})
    before = [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(-2)}'))['rows'] if h['id'] in x['horse_ids']]
    json_ok(outcome(op['id'], user='audit_visiting_vet', action='cancel', reason='AUDIT x'))
    after = [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(-2)}'))['rows'] if h['id'] in x['horse_ids']]
    print('PORTAL before', [x.get('state') for x in before], 'after', [x.get('state') for x in after])
    assert len(after) <= len(before)
