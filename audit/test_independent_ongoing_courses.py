"""New ongoing-course lifecycle tests on fictional horses only."""
import os,uuid
from datetime import date,timedelta
from test_journeys import DB,call,structured,today
from test_independent_portal_matrix import new_horse,json_ok,TRAINER,STAFF
import pytest
assert DB.name.endswith('_audit') and os.environ['MONGO_URL'].startswith(('mongodb://localhost','mongodb://127.0.0.1'))
def shift(n): return (date.fromisoformat(today())+timedelta(days=n)).isoformat()
def med_day(h,d):
    v=json_ok(call(TRAINER,'GET','/api/meds/day?date='+d))
    return [r for s in v['sections'] for r in s['rows'] if r['horse']['id']==h['id']],[r for r in v.get('clarify',[]) if r['horse']['id']==h['id']]
def post(h,k,**v):
    if k=='other_medication': e={'horse_id':h['id'],'values':{'product':'Fictional audit product','start':shift(-1),'status':'Instructed',**v}}
    else: e={'horse_id':h['id'],'start_date':shift(-1),**v}
    m=json_ok(structured(TRAINER,k,[e]));assert m['structured']['entries'][0]['status']=='saved'
    return DB.treatment_instructions.find_one({'horse_id':h['id'],'source.message_id':m['id']})
def test_ongoing_other_clarify_and_end():
    h=new_horse(); ins=post(h,'other_medication'); iid=ins['id']
    assert ins.get('end_date') is None
    assert len(med_day(h,today())[1])==1 and not med_day(h,today())[0]
    assert call('audit_visiting_vet','POST',f'/api/meds/courses/{iid}/clarify',json={'frequency':'twice daily','dose':'Fictional dose'}).status_code==403
    assert call(TRAINER,'POST',f'/api/meds/courses/{iid}/clarify',json={'frequency':'unclear'}).status_code==422
    json_ok(call(TRAINER,'POST',f'/api/meds/courses/{iid}/clarify',json={'frequency':'twice daily','dose':'Fictional dose'}))
    assert not med_day(h,shift(-1))[0]
    assert len(med_day(h,today())[0])==2 and not med_day(h,today())[1]
    assert len(med_day(h,shift(1))[0])==2
    payload={'client_id':str(uuid.uuid4()),'instruction_id':iid,'date':today(),'status':'given','dose':1}
    json_ok(call(STAFF,'POST','/api/meds/confirm',json=payload))
    assert json_ok(call(STAFF,'POST','/api/meds/confirm',json=payload)).get('repeat')
    json_ok(call(TRAINER,'POST',f'/api/meds/courses/{iid}/amend',json={'start_date':shift(-1),'last_date':today(),'reason':'Audit complete'}))
    assert not med_day(h,shift(1))[0]
    assert DB.administrations.count_documents({'instruction_id':iid,'status':'given'})==1
@pytest.mark.parametrize('product',['Doxivet','Wondercef','Baytril'])
def test_ongoing_antibiotics_schedule_and_stop(product):
    h=new_horse(); ins=post(h,'antibiotics',product=product); iid=ins['id']
    assert ins.get('end_date') is None
    assert med_day(h,today())[0] and med_day(h,shift(1))[0]
    json_ok(call(TRAINER,'POST',f'/api/meds/courses/{iid}/cancel',json={'reason':'Audit stop'}))
    assert not med_day(h,shift(1))[0]
def test_unclear_ongoing_course_can_be_withdrawn_without_fake_dose():
    h=new_horse(); ins=post(h,'other_medication'); iid=ins['id']
    assert med_day(h,today())[1]
    r=call(TRAINER,'POST',f'/api/meds/courses/{iid}/cancel',json={'reason':'Instruction withdrawn before clarification'})
    assert r.status_code==200,r.text
    assert not med_day(h,today())[1] and not med_day(h,shift(1))[0]
