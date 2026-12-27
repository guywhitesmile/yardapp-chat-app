"""Repro: Bloods requested for yesterday, vet reschedules it today to 31 Dec. What do Henry's Dailies show today, yesterday and on the 31st?"""
import json
from test_journeys import DB, call, D
from test_independent_portal_matrix import new_horse, json_ok, TRAINER
from test_independent_post_corrections import outcome, dr
from test_journeys import structured
assert DB.name.endswith('_audit')

h = new_horse()
structured(TRAINER, "vet_board", [{"horse_id": h['id'], "values": {"procedure": "Bloods", "status": "Requested", "date": D(-1)}}])
rows = [r for r in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(0)}'))['rows'] if h['id'] in r['horse_ids']]
print("vet portal today:", [(r['title'], r.get('date'), r.get('carried')) for r in rows])
op = rows[0]['op_id']
print(json_ok(outcome(op, user='audit_visiting_vet', action='reschedule', new_date='2026-12-31', reason='Vet away')))
for d in (D(-1), D(0), '2026-12-31'):
    print(d, json.dumps([{k: r.get(k) for k in ('title', 'state', 'moved_to', 'moved_from', 'category')} for r in dr(h, d)])[:600])
