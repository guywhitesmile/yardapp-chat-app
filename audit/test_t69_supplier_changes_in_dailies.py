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
    orig, = dr(h, D(0)); new, = dr(h, D(2))
    assert orig['moved_to']['by_as'] == WHO[p] and orig['moved_to']['to_date'] == D(2), 'stays on the original day, saying who moved it'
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
    new, = dr(h, D(2))
    assert new['state'] == 'cancelled' and new['last_outcome']['by_as'] == WHO[p], 'cancelled work stays, saying who cancelled it'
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
    assert dr(h, D(0))[0]['moved_to'].get('by_as') is None
