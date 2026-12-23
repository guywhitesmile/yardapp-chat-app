"""Additional isolated tests of advanced chat states; never use live database."""
from datetime import date,timedelta
import pytest
from test_independent_portal_matrix import (DB, TRAINER, ADMIN, new_horse, rows, post, charged, dailyrow, today, call, json_ok, PORTALS)

def plans(h,form):return list(DB.plans.find({'horse_id':h['id'],'form':form}))

@pytest.mark.parametrize('form,a,b,status',[
    ('farrier',{'activity':'Front shoes'},{'activity':'Replace shoe'},'Cancelled'),
    ('farrier',{'activity':'Front shoes'},{'activity':'Replace shoe'},'Postponed'),
    ('farrier',{'activity':'Front shoes'},{'activity':'Replace shoe'},'Completed'),
    ('clipping',{'clip':'Full'},{'clip':'Trace'},'Cancelled'),
    ('clipping',{'clip':'Full'},{'clip':'Trace'},'Postponed'),
    ('clipping',{'clip':'Full'},{'clip':'Trace'},'Clipped'),
])
def test_advanced_status_must_target_correct_work(form,a,b,status):
    h=new_horse(); past=(date.fromisoformat(today())-timedelta(days=1)).isoformat()
    post(form,h,{**a,'date':past});post(form,h,b)
    before={r['id']:r for r in plans(h,form)}; first=next(r for r in before.values() if r['planned_date']==past); other=next(r for r in before.values() if r['planned_date']==today())
    post(form,h,{**a,'status':status})
    after={r['id']:r for r in plans(h,form)}
    assert after[first['id']]['status']!='planned' and after[other['id']]['status']=='planned',[(r['text'],r['status']) for r in after.values()]

@pytest.mark.parametrize('procedure',['Stomach scope','Bloods','X-ray','Tracheal wash','Xray back','Xray + treat back','Scope'])
def test_result_required_cannot_be_bypassed_by_chat_completed(procedure):
    h=new_horse();post('vet_board',h,{'procedure':procedure})
    r=call(TRAINER,'POST',f'/api/channels/{DB.channels.find_one({"name":"Work"})["id"]}/structured',json={'client_id':'edge_'+h['id'],'type':'vet_board','entries':[{'horse_id':h['id'],'values':{'procedure':procedure,'status':'Completed','date':today()}}]})
    if r.status_code==422:return
    json_ok(r)
    p,=rows('vet','audit_visiting_vet',h['id']);assert not p['done'],'Result-required job marked complete from Chat without any findings'

@pytest.mark.parametrize('status',['departed','archived'])
def test_new_current_instruction_cannot_be_assigned_to_horse_no_longer_in_care(status):
    h=new_horse();json_ok(call(ADMIN,'POST',f'/api/horses/{h["id"]}/status',json={'status':status}))
    m=call(TRAINER,'POST',f'/api/channels/{DB.channels.find_one({"name":"Work"})["id"]}/structured',json={'client_id':'edge_'+h['id'],'type':'vet_board','entries':[{'horse_id':h['id'],'values':{'procedure':'Bloods','date':today()}}]})
    if m.status_code in (403,404,409,422):return
    json_ok(m);assert not rows('vet','audit_visiting_vet',h['id']),'Inactive horse accepted into todays live vet jobs'
