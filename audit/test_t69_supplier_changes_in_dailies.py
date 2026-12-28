"""A supplier reschedules or cancels: the work stays in Henry's Dailies saying who did it (and appears on the new day), and Henry + the office
get a notification that opens that day's Dailies section. Local fictional DB only; push provider mocked."""
import os
import pytest
from test_journeys import DB, call, D
from test_audit_findings import LOOP
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, PORTALS, rows
from test_independent_post_corrections import post, outcome, dr
from test_independent_supplier_push import push, subscribe  # noqa: F401
assert DB.name.endswith('_audit')

WHO = {"vet": "vet", "farrier": "farrier", "clipping": "clipper", "chiropractor": "chiropractor", "physio": "physio"}
SECTION = {"vet": "veterinary"}


def office():
    import core
    return {u["user_id"] for u in DB.users.find({"active": True, "role": {"$in": ["trainer", "barn_manager", "racing_office"]}}, {"_id": 0, "user_id": 1})}


@pytest.mark.parametrize('form,values', [('vet_board', {'procedure': 'Bloods'}), ('farrier', {'activity': 'Full set'}), ('clipping', {'clip': 'Trace'}), ('chiropractor', {}), ('physio', {})])
def test_supplier_reschedule_then_cancel_shows_in_dailies_and_tells_the_office(form, values, push):  # noqa: F811
    import notify, notify_ops
    h = new_horse(); p, u, _ = PORTALS[form]; post(form, h, values)
    r, = rows(p, u, h['id']); op = r['op_id']
    sup = DB.users.find_one({"user_id": u}, {"_id": 0})
    sid = subscribe(TRAINER)
    json_ok(outcome(op, user=u, action='reschedule', new_date=D(2), reason='AUDIT horse away'))
    LOOP.run_until_complete(notify_ops.work_changed(op, 'reschedule', [h['id']], sup, D(2)))
    new, = dr(h, D(2))
    assert not dr(h, D(0)), 'no longer shown as work on the original day'
    c0, = [c for g in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={D(0)}'))['changes'].values() for c in g if h['name'] in c['horses']]
    assert c0['action'] == 'reschedule' and c0['by_as'] == WHO[p] and c0['to_date'] == D(2), 'told in Changes to arrangements, saying who moved it and where to'
    assert new['moved_from']['by_as'] == WHO[p] and new['moved_from']['from_date'] == D(0), 'and appears on the new day'
    ns = list(DB.notifications.find({"dedupe_key": {"$regex": f"^sup:{op}:"}}, {"_id": 0}))
    assert {n['user_id'] for n in ns} == office(), 'Henry and the office managers only — not yard staff or suppliers'
    n = next(n for n in ns if n['user_id'] == TRAINER)
    assert n['title'] == f"{p.capitalize()} rescheduled {h['name']}" and 'AUDIT horse away' in n['body']
    assert n['link'] == f"/dailies/c/{SECTION.get(p, 'services')}?date={D(0)}"
    a, = list(DB.notification_attempts.find({"notification_id": n['id'], "subscription_id": sid}))
    LOOP.run_until_complete(notify._push_send({"attempt_id": a['id']}))
    assert push[-1]['title'] == n['title'] and push[-1]['url'] == n['link'], 'the push names the horse and opens Dailies'
    json_ok(outcome(op, user=u, action='cancel', reason='AUDIT owner said no'))
    LOOP.run_until_complete(notify_ops.work_changed(op, 'cancel', [h['id']], sup, None))
    assert not dr(h, D(2)), 'cancelled work leaves the cards'
    c2 = [c for g in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={D(2)}'))['changes'].values() for c in g if h['name'] in c['horses']]
    assert c2[-1]['action'] == 'cancel' and c2[-1]['by_as'] == WHO[p], 'and is told in Changes to arrangements, saying who cancelled it'
    c = [n for n in DB.notifications.find({"dedupe_key": {"$regex": f"^sup:{op}:"}, "user_id": TRAINER}, {"_id": 0}) if 'cancelled' in n['title']]
    assert len(c) == 1 and c[0]['link'] == f"/dailies/c/{SECTION.get(p, 'services')}?date={D(2)}"
    DB.push_subscriptions.delete_one({"id": sid})


def test_office_moving_work_does_not_send_the_supplier_change_alert():
    import notify_ops
    h = new_horse(); p, u, _ = PORTALS['farrier']; post('farrier', h, {'activity': 'Trim'})
    r, = rows(p, u, h['id']); op = r['op_id']
    json_ok(outcome(op, user=TRAINER, action='reschedule', new_date=D(1), reason='AUDIT office move'))
    LOOP.run_until_complete(notify_ops.work_changed(op, 'reschedule', [h['id']], DB.users.find_one({"user_id": TRAINER}, {"_id": 0}), D(1)))
    assert DB.notifications.count_documents({"dedupe_key": {"$regex": f"^sup:{op}:"}}) == 0
    c0, = [c for g in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={D(0)}'))['changes'].values() for c in g if h['name'] in c['horses']]
    assert c0['by_as'] is None and c0['by_name']


def test_past_due_work_moved_today_is_not_todays_work_anywhere():
    from test_journeys import structured
    h = new_horse()
    structured(TRAINER, 'vet_board', [{'horse_id': h['id'], 'values': {'procedure': 'Bloods', 'status': 'Requested', 'date': D(-1)}}])
    r, = [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(0)}'))['rows'] if h['id'] in x['horse_ids']]
    json_ok(outcome(r['op_id'], user='audit_visiting_vet', action='reschedule', new_date=D(4), reason='AUDIT vet away'))
    assert not [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(0)}'))['rows'] if h['id'] in x['horse_ids']], 'not on the vet portal today'
    assert not dr(h, D(0)) and not dr(h, D(-1)), "not a card in Henry's Dailies today or on the day it was due"
    assert [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(4)}'))['rows'] if h['id'] in x['horse_ids']], 'on the new day'
    orla = DB.users.find_one({'role': 'vet', 'active': True}, {'_id': 0, 'user_id': 1})
    if orla:
        rs = [x for g in json_ok(call(orla['user_id'], 'GET', f'/api/dailies2?date={D(0)}'))['groups'].values() for x in g if h['id'] in x['horse_ids']]
        assert not rs, 'an in-house vet user sees the banner, not a card'



STATUS = {'clipping': 'Needs clipping'}


@pytest.mark.parametrize('form,values', [('vet_board', {'procedure': 'Bloods'}), ('farrier', {'activity': 'Full set'}), ('clipping', {'clip': 'Trace'}), ('chiropractor', {}), ('physio', {})])
def test_overdue_work_cancelled_is_banner_only_on_its_historical_day(form, values):
    from test_journeys import structured
    h = new_horse(); p, u, _ = PORTALS[form]
    m = json_ok(structured(TRAINER, form, [{'horse_id': h['id'], 'values': {**values, 'status': STATUS.get(form, 'Requested'), 'date': D(-2)}}]))
    op = DB.operations.find_one({'horse_ids': h['id'], 'withdrawn': {'$ne': True}}, {'_id': 0})
    assert dr(h, D(-2)), 'before: work card on the day it was due'
    json_ok(outcome(op['id'], user=u, action='cancel', reason='AUDIT owner said no'))
    assert not dr(h, D(-2)), 'the historical day no longer shows it as work'
    assert not dr(h, D(0)), 'nor today'
    c = [c for g in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={D(-2)}'))['changes'].values() for c in g if h['name'] in c['horses']]
    assert len(c) == 1 and c[0]['action'] == 'cancel' and c[0]['reason'] == 'AUDIT owner said no' and c[0]['by_as'] == WHO[p] and c[0]['by_name'] and c[0]['at'] and c[0]['from_date'] == D(-2)
    c0 = [c for g in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={D(0)}'))['changes'].values() for c in g if h['name'] in c['horses']]
    assert c0 and c0[0]['action'] == 'cancel', 'and in today\'s banner, the day it was cancelled'
    o = DB.operations.find_one({'id': op['id']}, {'_id': 0})
    assert o['evidence'][0]['message_id'] == m['id'] and o['outcomes'][-1]['action'] == 'cancel', 'original instruction and the cancellation both kept'
    hp = json_ok(call(TRAINER, 'GET', f"/api/horses/{h['id']}"))
    assert hp['structured'] and hp['structured'][0]['message_id'] == m['id'], 'the horse record still has the original entry'


def test_henry_can_reschedule_and_cancel_vet_work_from_his_dailies():
    from test_journeys import structured
    h, g = new_horse(), new_horse()
    structured(TRAINER, 'vet_board', [{'horse_id': x['id'], 'values': {'procedure': 'Bloods', 'status': 'Requested', 'date': D(0)}} for x in (h, g)])
    rh, = dr(h, D(0)); rg, = dr(g, D(0))
    json_ok(outcome(rh['op_id'], user=TRAINER, action='reschedule', new_date=D(3), reason='AUDIT Henry moved it', horse_ids=[h['id']]))
    json_ok(outcome(rg['op_id'], user=TRAINER, action='cancel', reason='AUDIT Henry cancelled', horse_ids=[g['id']]))
    assert not dr(h, D(0)) and not dr(g, D(0)), 'both leave the day as work'
    assert dr(h, D(3)) and not dr(g, D(3)), 'the moved one is on its new day'
    cs = {c['action']: c for gg in json_ok(call(TRAINER, 'GET', f'/api/dailies2?date={D(0)}'))['changes'].values() for c in gg if {h['name'], g['name']} & set(c['horses'])}
    assert cs['reschedule']['to_date'] == D(3) and cs['reschedule']['by_as'] is None and cs['cancel']['reason'] == 'AUDIT Henry cancelled'
    assert [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(3)}'))['rows'] if h['id'] in x['horse_ids']], 'the vet sees the new day'
