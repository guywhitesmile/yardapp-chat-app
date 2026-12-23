"""Independent final acceptance: deterministic simulated provider, fictional audit DB only."""
from datetime import date, timedelta
import os, uuid
import pytest
from test_journeys import DB, call, today, structured
from test_phase3 import LOOP, _on, _native, _sim, _item, _sugs, _run, intel
from test_independent_portal_matrix import new_horse, post, rows, tick, json_ok, TRAINER, ADMIN

assert DB.name.endswith('_audit')
assert not os.environ.get('ANTHROPIC_API_KEY')
def D(n): return (date.fromisoformat(today()) + timedelta(days=n)).isoformat()

def test_real_structured_record_resolves_ai_finding(intel):
    h = new_horse()
    m = _native(f"{h['name']} needs bloods today")
    _sim(m, [_item(h, 'veterinary', 'bloods', 'planned')])
    _run()
    s, = _sugs([m])
    post('vet_board', h, {'procedure':'Bloods'})
    _run()
    assert DB.intelligence_suggestions.find_one({'fp':s['fp']})['status']=='covered_by_record'

def test_completion_requires_actual_portal_completion(intel):
    h = new_horse()
    post('vet_board', h, {'procedure':'Bloods'})
    m = _native(f"{h['name']} bloods done today, report to follow")
    _sim(m, [_item(h, 'veterinary', 'bloods', 'completed', concern='missing_result')])
    _run()
    s, = _sugs([m])
    r, = rows('vet','audit_visiting_vet',h['id'])
    json_ok(tick('vet','audit_visiting_vet',r,stage='pending'))
    _run()
    assert DB.intelligence_suggestions.find_one({'fp':s['fp']})['status']=='open'
    json_ok(tick('vet','audit_visiting_vet',r,result='AUDIT results'))
    _run()
    assert DB.intelligence_suggestions.find_one({'fp':s['fp']})['status']=='covered_by_record'

def test_yesterday_medication_does_not_cover_todays_distinct_dose():
    import intelligence as i
    h = new_horse()
    f = {'horse_id':h['id'],'category':'medication','subject':'Peptizole','status':'completed','day':today()}
    r = {'horse_id':h['id'],'category':'medication','subject':'Peptizole','status':'completed','from':D(-1),'to':D(-1),'ref':('administrations','yesterday')}
    assert i.covering(f,[r]) is None

def test_full_clip_does_not_cover_trace_clip():
    import intelligence as i
    f = {'horse_id':'audit-h','category':'clipping','subject':'trace clip','status':'completed','day':today()}
    r = {'horse_id':'audit-h','category':'clipping','subject':'full clip','status':'completed','from':today(),'to':today(),'ref':('plans','full')}
    assert i.covering(f,[r]) is None

def test_distinct_anatomical_xrays_do_not_cover_each_other():
    import intelligence as i
    f = {'horse_id':'audit-h','category':'veterinary','subject':'x-ray left fore','status':'completed','day':today()}
    r = {'horse_id':'audit-h','category':'veterinary','subject':'x-ray back','status':'completed','from':today(),'to':today(),'ref':('plans','back')}
    assert i.covering(f,[r]) is None

def test_already_recorded_button_requires_record(intel):
    h = new_horse()
    m = _native(f"{h['name']} needs a chiropractor visit")
    _sim(m, [_item(h,'chiropractor','chiropractor','planned')])
    _run()
    s, = _sugs([m])
    r = call(TRAINER,'POST',f"/api/intelligence/suggestions/{s['fp']}/review",json={'action':'recorded_via_form'})
    assert r.status_code in (409,422) or DB.intelligence_suggestions.find_one({'fp':s['fp']})['status']=='open', 'Acknowledged as recorded without any actual record'

def test_same_status_amendment_retains_new_dates(intel):
    h = new_horse()
    m = _native(f"{h['name']} Peptizole start today, last day {D(10)}")
    _sim(m, [_item(h,'medication','Peptizole','planned',dates={'start':today(),'end':D(10)})])
    _run()
    s, = _sugs([m])
    n = _native(f"{h['name']} Peptizole last day now {D(12)}")
    _sim(n, [_item(h,'medication','Peptizole','planned',dates={'start':today(),'end':D(12)}, prior_id=s['fp'])])
    _run()
    assert DB.intelligence_suggestions.find_one({'fp':s['fp']})['dates']['end']==D(12)

def test_day_scoped_suggestions_are_not_tomorrows_alerts(intel):
    h = new_horse()
    m = _native(f"{h['name']} needs a physio visit today")
    _sim(m, [_item(h,'physio','physio','planned')])
    _run()
    s, = _sugs([m])
    assert any(v['fp']==s['fp'] for v in call(TRAINER,'GET',f'/api/intelligence/suggestions?date={today()}').json())
    assert not any(v['fp']==s['fp'] for v in call(TRAINER,'GET',f'/api/intelligence/suggestions?date={D(1)}').json())

def test_400_message_cursor_does_not_drop_same_timestamp():
    import intelligence_context as c
    ch = DB.channels.find_one({'name':'Work'})['id']
    prefix='auditcursor_'+uuid.uuid4().hex
    ts='2026-01-01T10:00:00+00:00'
    DB.messages.insert_many([{'id':f'{prefix}_{i:04d}','channel_id':ch,'kind':'text','created_at':ts,'text':'AUDIT fixture','author_id':'demo_trainer','client_id':f'{prefix}_{i:04d}'} for i in range(421)])
    try:
        scope=LOOP.run_until_complete(c.restricted_scope())
        a,cut=LOOP.run_until_complete(c.eligible_messages('2026-01-01T09:59:59+00:00','2026-01-01T10:00:01+00:00',400,scope))
        b,cut2=LOOP.run_until_complete(c.eligible_messages(cut,'2026-01-01T10:00:01+00:00',400,scope))
        ids=[r['id'] for r in a+b if r['id'].startswith(prefix)]
        assert len(ids)==len(set(ids))==421
    finally:
        DB.messages.delete_many({'id':{'$regex':'^'+prefix}})
