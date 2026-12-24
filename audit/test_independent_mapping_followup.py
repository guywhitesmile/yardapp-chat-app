"""Targeted additional checks for routing and medication scheduling. Isolated DB, no live providers."""
import os
from test_journeys import DB,call,structured,today
from test_audit_findings import LOOP
from test_independent_portal_matrix import new_horse,json_ok,TRAINER
import pytest
assert DB.name.endswith('_audit') and os.environ['MONGO_URL'].startswith(('mongodb://localhost','mongodb://127.0.0.1'))
@pytest.mark.parametrize('frequency,expected',[(None,0),('once daily',1),('twice daily',2),('every 8 hours',3)])
def test_other_medication_explicit_frequency(frequency,expected):
    h=new_horse()
    v={'product':'Fictional product','start':today(),'last':today(),'status':'Instructed'}
    if frequency: v['frequency']=frequency
    m=json_ok(structured(TRAINER,'other_medication',[{'horse_id':h['id'],'values':v}]))
    assert m['structured']['entries'][0]['status']=='saved'
    d=json_ok(call(TRAINER,'GET','/api/meds/day'))
    rs=[r for s in d['sections'] for r in s['rows'] if r['horse']['id']==h['id']]
    assert len(rs)==expected
    hp=json_ok(call(TRAINER,'GET','/api/horses/'+h['id']))
    t,=[t for t in hp['treatments'] if t['product']=='Fictional product']
    if not expected: assert t['course']['status']=='frequency_unclear'
    else: assert t['course']['status']=='scheduled'
def test_going_racing_chat_notifies_drivers(monkeypatch):
    import notify_ops
    monkeypatch.setenv('NOTIFICATIONS_OFF','0')
    h=new_horse()
    DB.hri_declarations.insert_one({'key':f"{today()}|Thurles|{h['name'].casefold()}",'date':today(),'racecourse':'Thurles','horse_id':h['id'],'horse_name':h['name'],'active':True,'fixture':'audit','race':'1','off_time':'1:00PM'})
    m=json_ok(structured('demo_racing','going_racing',[{'horse_id':h['id'],'race_date':today(),'racecourse':'Thurles'}],channel='Racing'))
    assert m['structured']['entries'][0]['status']=='saved'
    LOOP.run_until_complete(notify_ops.work_requested(m['id'],{'user_id':'demo_racing'}))
    n=list(DB.notifications.find({'dedupe_key':{'$regex':'^req:'+m['id']+':transport:'}}))
    assert any(x['user_id']=='audit_driver' and h['name'] in x['body'] for x in n),n
