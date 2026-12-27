"""Independent follow-up: real isolated API plus deterministic notification unit cases. No provider or production calls."""
import os, copy, uuid, time
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_journeys import DB,call,structured,today,accounts
from test_audit_findings import LOOP
from test_independent_portal_matrix import new_horse,post,rows,tick,json_ok,charged,detail,TRAINER,STAFF,PORTALS
from test_phase3 import intel,_sim,_run,_item,_native,_sugs
assert DB.name.endswith('_audit') and os.environ['MONGO_URL'].startswith(('mongodb://localhost','mongodb://127.0.0.1'))
def D(n):return (date.fromisoformat(today())+timedelta(days=n)).isoformat()
def outcome(op,user=TRAINER,**kw): return call(user,'POST',f'/api/portal/outcome/{op}',json=kw)
def dr(h,d): return [r for g in json_ok(call(TRAINER,'GET',f'/api/dailies2?date={d}'))['groups'].values() for r in g if h['id'] in r['horse_ids']]
# moved or cancelled professional work is told in Henry's "Changes to arrangements" banner, not as work for that day
def ch(h,d): return [c for g in json_ok(call(TRAINER,'GET',f'/api/dailies2?date={d}'))['changes'].values() for c in g if h['name'] in c['horses']]
def future_rows(p,u,h,d): return [r for r in json_ok(call(u,'GET',f'/api/portal/{p}?date={d}'))['rows'] if h['id'] in r['horse_ids']]

@pytest.mark.parametrize('form,values',[('vet_board',{'procedure':'Bloods'}),('farrier',{'activity':'Full set'}),('clipping',{'clip':'Trace'}),('chiropractor',{}),('physio',{})])
def test_each_professional_reschedule_twice_cancel_and_reopen(form,values):
    h=new_horse();p,u,a=PORTALS[form];post(form,h,values)
    r,=rows(p,u,h['id']);op=r['op_id']
    json_ok(outcome(op,user=u,action='reschedule',new_date=D(2),reason='AUDIT first move'))
    assert ch(h,today())[-1]['to_date']==D(2) and not dr(h,today())
    assert tick(p,u,r).status_code==409
    nr,=future_rows(p,u,h,D(2));assert nr['op_id']==op
    json_ok(outcome(op,action='reschedule',new_date=D(3),reason='AUDIT second move'))
    assert ch(h,D(2))[-1]['to_date']==D(3) and not dr(h,D(2))
    nr,=future_rows(p,u,h,D(3));assert nr['op_id']==op
    json_ok(outcome(op,user=u,action='cancel',reason='AUDIT unable to attend'))
    assert ch(h,D(3))[-1]['action']=='cancel' and not dr(h,D(3))
    assert not charged(a,r)
    json_ok(outcome(op,action='reopen',reason='AUDIT cancellation mistaken'))
    assert dr(h,D(3))[0]['state'] in ('planned','rescheduled')
    assert len(future_rows(p,u,h,D(3)))==1
    assert DB.plans.count_documents({'horse_ids':h['id'],'withdrawn':{'$ne':True}})==1

@pytest.mark.parametrize('form,values',[('vet_board',{'procedure':'Bloods'}),('clipping',{'clip':'Full'}),('chiropractor',{}),('physio',{})])
def test_correct_completed_service_removes_charge_and_allows_one_recompletion(form,values):
    h=new_horse();p,u,a=PORTALS[form];post(form,h,values)
    r,=rows(p,u,h['id']);json_ok(tick(p,u,r,result='AUDIT original',notes='AUDIT original note'))
    assert charged(a,r)
    json_ok(outcome(r['op_id'],action='reopen',reason='AUDIT ticked wrong job'))
    assert not charged(a,r)
    assert not rows(p,u,h['id'])[0]['done']
    json_ok(tick(p,u,rows(p,u,h['id'])[0],result='AUDIT corrected',notes='AUDIT revised'))
    assert len(charged(a,r))==1
    assert len([w for w in detail(h)['work'] if w['op_id']==r['op_id'] and w['status']=='done'])==1

def test_concurrent_cancel_and_complete():
    for _ in range(4):
        h=new_horse();post('clipping',h,{'clip':'Full'})
        r,=rows('clipping','audit_clipper',h['id'])
        with ThreadPoolExecutor(2) as ex:
            a=ex.submit(outcome,r['op_id'],action='cancel',reason='AUDIT concurrent cancellation')
            b=ex.submit(tick,'clipping','audit_clipper',r)
            ar,br=a.result(),b.result()
        assert (ar.status_code==200 and br.status_code in (404,409)) or (br.status_code==200 and ar.status_code==409), (ar.text,br.text)
        if ar.status_code==200: assert not charged('clipping',r)
        else: assert len(charged('clipping',r))==1

def test_held_reminder_does_not_send_to_farrier_after_farrier_work_resolved(monkeypatch):
    import notify_ops
    # Another team still has work; the farrier's own work is no longer outstanding.
    async def current(*a,**k):
        return {'work':{'vet':[{'horse_ids':['audit-other'],'horses':['Other fictional horse']}]},'pending':{},'meds':[],'transport':[]}
    monkeypatch.setattr(notify_ops,'outstanding',current)
    n={'kind':'reminder','user_id':'audit_farrier','dedupe_key':f'remind:{today()}:audit_farrier','body':'1 farrier job open'}
    assert not LOOP.run_until_complete(notify_ops.still_relevant(n))

def test_pending_only_results_in_henrys_summary(monkeypatch):
    import notify_ops
    async def current(*a,**k):
        return {'work':{},'pending':{'vet':[{'horse_ids':['audit-other'],'horses':['Fictional horse']}]},'meds':[],'transport':[]}
    sent=[]
    async def capture(*a,**kw):
        sent.append((a,kw));return True
    monkeypatch.setattr(notify_ops,'outstanding',current)
    monkeypatch.setattr(notify_ops.notify,'notify',capture)
    result=LOOP.run_until_complete(notify_ops.send_summary(D(-77)))
    assert result['sent']>0 and sent and any('result' in str(x).lower() for x in sent),result

def test_supplier_notification_for_two_dates_is_not_silently_discarded(monkeypatch):
    import notify_ops
    monkeypatch.setenv('NOTIFICATIONS_OFF','0')
    hs=[new_horse(),new_horse()]
    msg=json_ok(structured(TRAINER,'clipping',[{'horse_id':h['id'],'values':{'date':D(i+1),'clip':'Full'}} for i,h in enumerate(hs)]))
    DB.notifications.delete_many({'dedupe_key':{'$regex':f"^req:{msg['id']}"}})
    LOOP.run_until_complete(notify_ops.work_requested(msg['id'],{'user_id':TRAINER}))
    ns=list(DB.notifications.find({'dedupe_key':{'$regex':f"^req:{msg['id']}"},'user_id':'audit_clipper'}))
    assert all(any(h['name'] in n.get('body','') for n in ns) for h in hs),ns

def test_attention_does_not_hide_unrecorded_xray_behind_bloods(intel):
    h=new_horse();post('vet_board',h,{'procedure':'Bloods'})
    mid=_native(f"{h['name']} needs an x-ray of the left fore today")
    _sim(mid,[_item(h,'veterinary','x-ray left fore','planned')]);_run()
    sg,=[s for s in _sugs([mid]) if s['status']=='open']
    a=json_ok(call(TRAINER,'GET',f'/api/dailies/attention?date={today()}'))
    assert sg['fp'] in [i['id'] for c in a['categories'] if c['key']=='ai' for i in c['items']],a

def seed_history(h,count=365,same_day=False):
    post('farrier',h,{'activity':'Full set'})
    r,=rows('farrier','audit_farrier',h['id']);json_ok(tick('farrier','audit_farrier',r,notes='AUDIT source'))
    template=DB.operations.find_one({'id':r['op_id']});assert template
    docs=[]
    for i in range(count):
        d=D(-1 if same_day else -(3*i+1));x=copy.deepcopy(template);x.pop('_id',None)
        x.update(id='history_'+uuid.uuid4().hex,title=f'AUDIT history {i:03d}',occurred_date=d,day_keys=[d],updated_at=d+'T12:00:00+00:00',reported_at=d+'T12:00:00+00:00')
        docs.append(x)
    DB.operations.insert_many(docs)
    return docs

def test_three_year_history_paginates_without_losing_records():
    h=new_horse();docs=seed_history(h)
    found={};before=None
    for _ in range(5):
        path=f"/api/operations?horse_id={h['id']}"+(f'&before={before}&inclusive=1' if before else '')
        t=time.monotonic();rs=json_ok(call(TRAINER,'GET',path));elapsed=round(time.monotonic()-t,3)
        fresh=[x for x in rs if x['id'] not in found];found.update({x['id']:x for x in fresh})
        print('HISTORY PAGE',len(rs),'fresh',len(fresh),'elapsed',elapsed)
        if len(rs)<200 or not fresh:break
        before=min(x['occurred_date'] for x in found.values())
    assert {x['id'] for x in docs}<=set(found)

def test_history_page_boundary_more_than_200_same_day():
    h=new_horse();docs=seed_history(h,205,True)
    p=f"/api/operations?horse_id={h['id']}"
    a=json_ok(call(TRAINER,'GET',p));d=min(x['occurred_date'] for x in a)
    b=json_ok(call(TRAINER,'GET',p+f'&before={d}&inclusive=1'))
    c=json_ok(call(TRAINER,'GET',p+f'&before={d}&inclusive=1'))
    assert {x['id'] for x in docs}<={x['id'] for x in a+b+c}, 'Date-only cursor repeats the same page; older same-day records are unreachable'
