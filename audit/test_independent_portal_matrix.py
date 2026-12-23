"""Independent portal matrix for YardApp 6cc2938. Test-only, use throwaway _audit DB.
Does not execute against preview or production. Separate API identities, not real Clerk sessions.
Run from audit/ with the existing audit environment running, after copying this file there.
"""
import os
import sys
import uuid
from pathlib import Path
from datetime import date, timedelta
import pytest
from test_journeys import DB, call, structured, today, cid, accounts, meds_rows
from test_phase3 import ADMIN
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from structured_forms import FORMS

assert DB.name.endswith('_audit')
assert os.environ['MONGO_URL'].startswith(('mongodb://localhost','mongodb://127.0.0.1'))
TRAINER='demo_trainer'
STAFF='demo_staff_a'
PORTALS={'vet_board':('vet','audit_visiting_vet','veterinary'), 'stomach_scope':('vet','audit_visiting_vet','veterinary'), 'farrier':('farrier','audit_farrier',None), 'clipping':('clipping','audit_clipper','clipping'), 'chiropractor':('chiropractor','audit_chiropractor','chiropractor'), 'physio':('physio','audit_physio','physio')}
REQUIRED={'Stomach scope','Bloods','X-ray','Tracheal wash','Xray back','Xray + treat back','Scope'}

def json_ok(r):
    assert r.status_code == 200, r.text
    return r.json()

def token():
    return 'AUDIT_MATRIX_'+uuid.uuid4().hex[:12]

def new_horse():
    return json_ok(call(ADMIN,'POST','/api/horses',json={'name':token(),'barn_id':'A'}))

def daily(user):
    return json_ok(call(user,'GET',f'/api/dailies2?date={today()}'))

def options(form, key):
    return next(f['options'] for f in FORMS[form]['fields'] if f['k']==key)

def rows(portal,user,hid):
    return [r for r in json_ok(call(user,'GET',f'/api/portal/{portal}?date={today()}'))['rows'] if hid in r['horse_ids']]

def post(form, h, v, note=None):
    r=json_ok(structured(TRAINER,form,[{'horse_id':h['id'],'values':{'date':today(),**v},'note':note}]))
    assert all(e['status']=='saved' for e in r['structured']['entries']),r
    return r

def tick(portal,user,row,**kw):
    return call(user,'POST',f'/api/portal/{portal}/done',json={'date':today(),'row_id':row['row_id'],**kw})

def dailyrow(user,row):
    matches=[r for g in daily(user)['groups'].values() for r in g if r['row_id']==row['row_id']]
    assert len(matches)==1,(user,row['row_id'],matches)
    return matches[0]

def charged(section,row):
    secs,_=accounts()
    if section is None:
        assert 'farrier' not in secs and 'farriery' not in secs
        return []
    return [j for j in secs[section]['jobs'] if j['source']['row_id']==row['row_id']]

def detail(h):
    return json_ok(call(TRAINER,'GET',f'/api/horses/{h["id"]}'))

# All finite primary service options; feet and clip/sedation combinations are included.
MATRIX=[]
for p in options('vet_board','procedure'):
    MATRIX.append(('vet_board',{'procedure':p,**({'xray_of':'AUDIT left fore'} if p=='X-ray' else {})}))
MATRIX.append(('stomach_scope',{'mode':'Request scope'}))
for a in options('farrier','activity'):
    for f in [None]+options('farrier','feet'):
        MATRIX.append(('farrier',{'activity':a,**({'feet':f} if f else {})}))
for c in [None]+options('clipping','clip'):
    for s in [None]+options('clipping','sedation'):
        MATRIX.append(('clipping',{**({'clip':c} if c else {}),**({'sedation':s} if s else {})}))
MATRIX.extend([('chiropractor',{}),('physio',{})])

@pytest.mark.parametrize('form,values',MATRIX,ids=[f'{f}-{i}' for i,(f,_) in enumerate(MATRIX)])
def test_instruction_to_supplier_to_both_dailies_horse_and_accounts(form,values):
    h=new_horse(); note=token(); p,u,a=PORTALS[form]
    message=post(form,h,values,note)
    r,=rows(p,u,h['id'])
    assert r['instructions']==note and not r['done'] and not charged(a,r)
    for viewer in (TRAINER,STAFF):
        assert not dailyrow(viewer,r).get('portal_done')
    # Separate identity enforces both read and write access, not View app as.
    for _,(other,ou,_) in PORTALS.items():
        if other!=p:
            assert call(ou,'GET',f'/api/portal/{p}?date={today()}').status_code==403
            assert tick(p,ou,r).status_code==403
    needed=(form=='stomach_scope' or values.get('procedure') in REQUIRED)
    if p=='vet': assert r['result_required']==needed
    if r['result_required']:
        assert tick(p,u,r).status_code==422
        assert tick(p,u,r,result='Result pending').status_code==422
        json_ok(tick(p,u,r,stage='pending',notes=note))
        for viewer in (TRAINER,STAFF):
            dr=dailyrow(viewer,r); assert dr.get('portal_pending') and not dr.get('portal_done')
        assert not charged(a,r)
    result=token() if p in ('vet','chiropractor','physio') else None
    kwargs={'notes':note,**({'result':result} if result else {})}
    json_ok(tick(p,u,r,**kwargs))
    assert json_ok(tick(p,u,r,**kwargs)).get('repeat')
    r2,=rows(p,u,h['id']); assert r2['done'] and r2['row_id']==r['row_id'] and r2['done']['done_by']==u
    for viewer in (TRAINER,STAFF):
        done=dailyrow(viewer,r)['portal_done']; assert done['by']==DB.users.find_one({'user_id':u})['name'] and done['notes']==note
        if result: assert done['result']==result
    work=[w for w in detail(h)['work'] if w['op_id']==r['op_id']]
    assert len(work)==1 and work[0]['status']=='done' and work[0]['notes']==note
    if result: assert work[0]['result']==result
    if a is not None:
        job,=charged(a,r); assert job['amount'] is None and job['chargeability']=='rule_to_agree'
        if result: assert job['result']==result
    if form in ('chiropractor','physio'):
        assert json_ok(call(TRAINER,'GET',f'/api/visits/last-seen?profession={form}'))[h['id']]['date']==today()
    assert DB.messages.find_one({'id':message['id']})

@pytest.mark.parametrize('proc',['Bloods','X-ray','Stomach scope'])
def test_retrospective_completion_does_not_close_a_different_procedure(proc):
    h=new_horse(); other='X-ray' if proc!='X-ray' else 'Bloods'
    post('vet_board',h,{'procedure':proc,'status':'Requested','date':(date.fromisoformat(today())-timedelta(days=1)).isoformat()})
    post('vet_board',h,{'procedure':other,'status':'Requested'})
    post('vet_board',h,{'procedure':proc,'status':'Completed','details':'AUDIT result'})
    plans=list(DB.plans.find({'horse_id':h['id'],'form':'vet_board'}))
    expected=next(r for r in plans if r['text'].split(' · ')[0]==proc)
    unrelated=next(r for r in plans if r['text'].split(' · ')[0]==other)
    assert expected['status']=='reported_completed' and unrelated['status']=='planned',[(r['text'],r['status']) for r in plans]


def test_scope_result_pending_is_not_completed():
    h=new_horse(); post('stomach_scope',h,{'mode':'Request scope'})
    post('stomach_scope',h,{'mode':'Record result','result':'Result pending'})
    r,=rows('vet','audit_visiting_vet',h['id'])
    assert not r['done'] and r['pending']
    assert not charged('veterinary',r)


@pytest.mark.parametrize('form,first,last', [('peptizole',0,0),('peptizole',-1,1),('antepsin',0,2),('antepsin',-2,0),('antibiotics',0,1),('antibiotics',-1,0)])
def test_course_dailies_vet_horse_and_accounts(form,first,last):
    h=new_horse(); d=date.fromisoformat(today()); start=(d+timedelta(days=first)).isoformat(); end=(d+timedelta(days=last)).isoformat()
    entry={'horse_id':h['id'],'start_date':start,'last_date':end}
    if form=='antibiotics': entry['product']='Doxivet'
    json_ok(structured(TRAINER,form,[entry]))
    course=[r for r in meds_rows(today()) if r['horse']['id']==h['id']]
    assert course
    vet=json_ok(call('audit_visiting_vet','GET',f'/api/portal/vet/treatments?date={today()}'))
    assert vet['read_only'] and any(r['horse']['id']==h['id'] for s in vet['meds']['sections'] for r in s['rows'])
    for r in course:
        payload={'client_id':token(),'instruction_id':r['instruction_id'],'date':today(),'dose':r.get('dose',1),'status':'given'}
        assert call('audit_visiting_vet','POST','/api/meds/confirm',json=payload).status_code==403
        json_ok(call(STAFF,'POST','/api/meds/confirm',json=payload))
        assert json_ok(call(STAFF,'POST','/api/meds/confirm',json=payload)).get('repeat')
    assert detail(h)['administrations']
    assert any(r['horse']['id']==h['id'] for r in accounts()[0]['treatments']['horses'])

# Monitoring: record a fact rather than creating a supplier job. Dates, notes and
# optional fields use boundary values; the separate validation matrix covers all
# finite discrete field combinations with representative values for free text.
MONITOR=[]
for amount in ('1/2','1','2','3'):
    for temp in (None,38.2):
        MONITOR.append(('leavers','leavers',{'amount_left':amount,**({'temperature':temp} if temp is not None else {})}))
for temp in (30,38.2,45): MONITOR.append(('temperatures','temperatures',{'temperature':temp}))
MONITOR.append(('oats_left','oats_left',{}))
for kg in (200,480,800): MONITOR.append(('weights','weights',{'values':{'mode':'Record weight','kg':kg}}))
MONITOR.append(('weights','weights',{'values':{'mode':'Request weights'}}))
for when in options('trot_up','when'):
    MONITOR.append(('trot_up','trot_ups',{'values':{'mode':'Instruction','when':when,**({'time':'07:30'} if when=='Specific time' else {})}}))
for result in options('trot_up','result'):
    MONITOR.append(('trot_up','trot_ups',{'values':{'mode':'Result','result':result}}))
for typ in options('bandages','type'):
    for status in options('bandages','status'):
        MONITOR.append(('bandages','bandages',{'values':{'type':typ,'status':status,'location':'N/F','when':'Riding out','frequency':'Daily'}}))

@pytest.mark.parametrize('form,card,payload',MONITOR,ids=[f'{f}-{i}' for i,(f,_,_) in enumerate(MONITOR)])
def test_monitoring_chat_to_horse_and_dailies(form,card,payload):
    h=new_horse(); e={'horse_id':h['id'],**payload}
    if 'values' in e:
        fields={f['k'] for f in FORMS[form]['fields']}
        e['values']={**e['values'],**({'date':today()} if 'date' in fields else {'start':today(),'last':today()} if 'start' in fields else {})}
    message=json_ok(structured(TRAINER,form,[e])); assert all(x['status']=='saved' for x in message['structured']['entries'])
    saved=DB.structured_entries.find_one({'message_id':message['id'],'horse_id':h['id']}); assert saved and saved['status']=='saved'
    rec=detail(h); assert any(x.get('id')==saved['id'] for x in rec['structured']) or any(x.get('source',{}).get('message_id')==message['id'] for key in ('measurements','observations','timeline') for x in rec[key])
    if form!='bandages' or e['values']['status'] in ('Instruction','Applied','Changed'):
        # Leavers may be surfaced with oats, depending on category naming.
        for viewer in (TRAINER,STAFF):
            d=daily(viewer);cards=d['cards']
            candidates=d.get('leavers',[]) if form=='leavers' else cards.get(card,[])
            assert any(r.get('horse',{}).get('id')==h['id'] for r in candidates),(form,viewer,cards.keys())
    secs,_=accounts()
    assert not any(r.get('horse',{}).get('id')==h['id'] for s in secs.values() for r in s.get('horses',[]))

@pytest.mark.parametrize('kind',list(PORTALS))
def test_multiple_horses_single_chat_independent_completions(kind):
    a,b=new_horse(),new_horse(); p,u,section=PORTALS[kind]
    val={'vet_board':{'procedure':'Vaccination'},'farrier':{'activity':'Front shoes'},'clipping':{'clip':'Trace'},'stomach_scope':{'mode':'Request scope'}}.get(kind,{})
    message=json_ok(structured(TRAINER,kind,[{'horse_id':h['id'],'values':{'date':today(),**val},'note':token()} for h in (a,b)]))
    assert len(message['structured']['entries'])==2 and all(r['status']=='saved' for r in message['structured']['entries'])
    ra,=rows(p,u,a['id']); rb,=rows(p,u,b['id']); assert ra['row_id']!=rb['row_id']
    json_ok(tick(p,u,ra,result='AUDIT findings' if p in ('vet','physio','chiropractor') else None))
    assert dailyrow(TRAINER,ra)['portal_done'] and not dailyrow(TRAINER,rb).get('portal_done')
    assert not charged(section,rb)

@pytest.mark.parametrize('status', options('other_medication','status'))
def test_other_medication_each_status_is_saved_without_invented_administration(status):
    h=new_horse(); product=token()
    msg=post('other_medication',h,{'product':product,'start':today(),'last':today(),'dose':'AUDIT unit','frequency':'once daily','status':status})
    det=detail(h)
    assert all(x['status']=='saved' for x in msg['structured']['entries'])
    assert any(x['product']==product for x in det['treatments'])
    assert not det['administrations']
    assert not any(r['horse']['id']==h['id'] for r in accounts()[0]['treatments']['horses'])
