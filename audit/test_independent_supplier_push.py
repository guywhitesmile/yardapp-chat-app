"""Supplier notification dispatch and push payload acceptance. Local fictional DB only.
Provider is mocked; no real endpoints or credentials, no physical delivery claim."""
import os, json, uuid
from datetime import datetime, timezone
import pytest
from test_journeys import DB, call, structured, today, D
from test_audit_findings import LOOP
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, PORTALS, rows
assert DB.name.endswith('_audit') and os.environ['MONGO_URL'].startswith(('mongodb://localhost','mongodb://127.0.0.1'))

@pytest.fixture
def push(monkeypatch):
    import notify, pywebpush
    monkeypatch.setenv('NOTIFICATIONS_OFF','0')
    monkeypatch.setenv('VAPID_PRIVATE_KEY','fake-audit-key')
    monkeypatch.setenv('VAPID_CLAIM_EMAIL','mailto:audit@example.invalid')
    sent=[]
    def capture(**kw):
        assert kw['subscription_info']['endpoint'].startswith('https://example.invalid/')
        sent.append(json.loads(kw['data']))
    monkeypatch.setattr(pywebpush,'webpush',capture)
    return sent

def subscribe(u):
    sid='audit_push_'+uuid.uuid4().hex
    ep='https://example.invalid/'+sid
    DB.push_subscriptions.insert_one({'id':sid,'user_id':u,'endpoint':ep,'subscription':{'endpoint':ep},'status':'active'})
    return sid

@pytest.mark.parametrize('form,values',[('vet_board',{'procedure':'Bloods'}),('stomach_scope',{'mode':'Request scope'}),('farrier',{'activity':'Full set'}),('clipping',{'clip':'Trace'}),('chiropractor',{}),('physio',{})])
def test_each_supplier_request_grouped_routed_and_push_payload(form,values,push):
    import notify,notify_ops
    portal,u,_=PORTALS[form]
    sid=subscribe(u)
    hs=[new_horse(),new_horse()]
    msg=json_ok(structured(TRAINER,form,[{'horse_id':h['id'],'values':{'date':today(),**values}} for h in hs]))
    assert all(e['status']=='saved' for e in msg['structured']['entries'])
    # HTTP server deliberately has notifications disabled; exercise the real dispatch handler in-process.
    for _ in range(2): LOOP.run_until_complete(notify_ops.work_requested(msg['id'],{'user_id':TRAINER}))
    ns=list(DB.notifications.find({'dedupe_key':{'$regex':'^req:'+msg['id']+':'}}))
    assert {n['user_id'] for n in ns}==set(LOOP.run_until_complete(notify_ops.team('farriery' if portal=='farrier' else portal)))
    n,=[n for n in ns if n['user_id']==u]
    assert all(h['name'] in n['body'] for h in hs)
    assert n['link']==f'/portal/{portal}?date={today()}'
    att,=list(DB.notification_attempts.find({'notification_id':n['id'],'subscription_id':sid}))
    assert DB.jobs.count_documents({'type':'push_send','payload.attempt_id':att['id']})==1
    LOOP.run_until_complete(notify._push_send({'attempt_id':att['id']}))
    assert len(push)==1 and push[0]['url']==n['link'] and push[0]['kind']=='work'
    assert all(h['name'] not in push[0]['body'] for h in hs), 'Default lockscreen must not expose horse details'
    assert DB.notification_attempts.find_one({'id':att['id']})['status']=='provider_accepted'
    inbox=json_ok(call(u,'GET','/api/notifications'))
    assert any(i['id']==n['id'] for i in inbox['items'])
    assert not any(i['id']==n['id'] for i in json_ok(call(TRAINER,'GET','/api/notifications'))['items'])
    DB.push_subscriptions.delete_one({'id':sid})

def test_custom_transport_dispatch(push):
    import notify_ops,notify
    h=new_horse(); sid=subscribe('audit_driver')
    trip={'id':uuid.uuid4().hex,'date':today(),'destination':'Fictional hospital','horse_ids':[h['id']]}
    DB.transport_trips.insert_one({**trip,'kind':'custom'})  # harness: the trip must exist, as a real one does (send-time check refuses alerts for deleted trips)
    for _ in range(2): LOOP.run_until_complete(notify_ops.trip_requested(trip,{'user_id':TRAINER}))
    n,=list(DB.notifications.find({'dedupe_key':f"trip:{trip['id']}:audit_driver"}))
    assert h['name'] in n['body'] and n['link']==f'/portal/transport?date={today()}'
    a,=list(DB.notification_attempts.find({'notification_id':n['id'],'subscription_id':sid}))
    LOOP.run_until_complete(notify._push_send({'attempt_id':a['id']}))
    assert len(push)==1 and push[0]['url']==n['link']
    DB.push_subscriptions.delete_one({'id':sid})

def test_held_work_alert_not_sent_after_supplier_role_removed(push):
    import notify
    u='audit_farrier'; sid=subscribe(u)
    n=LOOP.run_until_complete(notify.notify(u,'Farrier work','Fictional horse',f'/portal/farrier?date={today()}',kind='work'))
    a,=list(DB.notification_attempts.find({'notification_id':n['id'],'subscription_id':sid}))
    old=DB.users.find_one({'user_id':u})
    try:
        DB.users.update_one({'user_id':u},{'$set':{'role':'yard_staff','extra_roles':[]}})
        LOOP.run_until_complete(notify._push_send({'attempt_id':a['id']}))
        assert not push, 'Queued work notification sent after supplier access removed'
    finally:
        DB.users.replace_one({'user_id':u},old)
        DB.push_subscriptions.delete_one({'id':sid})

def test_queued_push_not_sent_to_device_reassigned_to_another_user(push):
    import notify
    u='audit_visiting_vet';sid=subscribe(u)
    n=LOOP.run_until_complete(notify.notify(u,'Vet work','Fictional horse',f'/portal/vet?date={today()}',kind='work'))
    a,=list(DB.notification_attempts.find({'notification_id':n['id'],'subscription_id':sid}))
    try:
        DB.push_subscriptions.update_one({'id':sid},{'$set':{'user_id':'audit_farrier'}})
        LOOP.run_until_complete(notify._push_send({'attempt_id':a['id']}))
        assert not push, 'Queued notification delivered to a device now registered to another identity'
    finally: DB.push_subscriptions.delete_one({'id':sid})
