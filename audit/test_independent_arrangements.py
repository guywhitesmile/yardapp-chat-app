
import pytest
from test_independent_post_corrections import D,outcome,dr,ch,future_rows
from test_independent_portal_matrix import new_horse,json_ok,TRAINER,STAFF,PORTALS,tick,charged
from test_journeys import structured,call,DB
CASES=[('vet_board',{'procedure':'Bloods'}),('farrier',{'activity':'Full set'}),('clipping',{'clip':'Trace'}),('chiropractor',{}),('physio',{})]
@pytest.mark.parametrize('form,values',CASES)
def test_overdue_move_then_cancel_reopen(form,values):
    h=new_horse();p,u,a=PORTALS[form]
    json_ok(structured(TRAINER,form,[{'horse_id':h['id'],'values':{**values,'date':D(-1)}}]))
    r,=future_rows(p,u,h,D(0));op=r['op_id']
    json_ok(outcome(op,user=u,action='reschedule',new_date=D(4),reason='AUDIT moved overdue'))
    for d in (D(-1),D(0)):
        assert not dr(h,d)
        assert any(c['to_date']==D(4) for c in ch(h,d))
    assert not dr(h,D(1))
    assert len(dr(h,D(4)))==1
    assert not charged(a,r)
    json_ok(outcome(op,user=u,action='reschedule',new_date=D(0),reason='AUDIT back today'))
    assert len(dr(h,D(0)))==1
    assert not dr(h,D(4))
    json_ok(outcome(op,user=u,action='cancel',reason='AUDIT cancel today'))
    assert not dr(h,D(0))
    assert not charged(a,r)
    json_ok(outcome(op,action='reopen',reason='AUDIT reopen'))
    assert len(dr(h,D(0)))==1
    assert not any(c['action']=='cancel' for c in ch(h,D(0)))
    assert DB.plans.count_documents({'horse_ids':h['id'],'withdrawn':{'$ne':True}})==1
@pytest.mark.parametrize('form,values',CASES)
def test_cancel_overdue_date_and_actor(form,values):
    h=new_horse();p,u,a=PORTALS[form]
    json_ok(structured(TRAINER,form,[{'horse_id':h['id'],'values':{**values,'date':D(-2)}}]))
    r,=future_rows(p,u,h,D(0));op=r['op_id']
    json_ok(outcome(op,user=u,action='cancel',reason='AUDIT overdue cancellation'))
    for d in (D(-2),D(0)):
        assert not dr(h,d)
        cs=ch(h,d)
        assert len(cs)==1 and cs[0]['action']=='cancel' and cs[0]['from_date']==D(-2)
    assert not ch(h,D(-1))
    assert not charged(a,r)
