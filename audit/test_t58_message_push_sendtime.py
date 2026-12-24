"""Iteration 58: send-time check for chat message / mention pushes (notify_ops.still_relevant). Local fictional _audit DB only;
pywebpush is mocked (example.invalid endpoints), nothing reaches a real device."""
import os, json, uuid
import pytest
from test_journeys import DB, call
from test_audit_findings import LOOP
assert DB.name.endswith('_audit') and os.environ['MONGO_URL'].startswith(('mongodb://localhost', 'mongodb://127.0.0.1'))

AUTHOR, RCPT, ADMIN = 'demo_trainer', 'demo_staff_a', 'demo_admin_demo'


@pytest.fixture
def push(monkeypatch):
    import pywebpush
    monkeypatch.setenv('NOTIFICATIONS_OFF', '0')
    monkeypatch.setenv('VAPID_PRIVATE_KEY', 'fake-audit-key')
    monkeypatch.setenv('VAPID_CLAIM_EMAIL', 'mailto:audit@example.invalid')
    sent = []
    def capture(**kw):
        assert kw['subscription_info']['endpoint'].startswith('https://example.invalid/')
        sent.append(json.loads(kw['data']))
    monkeypatch.setattr(pywebpush, 'webpush', capture)
    return sent


@pytest.fixture
def setup():
    sid = 'audit_push_' + uuid.uuid4().hex
    ep = 'https://example.invalid/' + sid
    DB.push_subscriptions.insert_one({'id': sid, 'user_id': RCPT, 'endpoint': ep, 'subscription': {'endpoint': ep}, 'status': 'active'})
    r = call(AUTHOR, 'POST', '/api/channels', json={'type': 'group', 'name': 'TEST_t58 push ' + sid[-6:], 'member_ids': [RCPT]})
    assert r.status_code == 200, r.text
    cid = r.json()['id']
    DB.presence.delete_many({'user_id': RCPT})
    yield cid, sid
    DB.push_subscriptions.delete_one({'id': sid})


def queue(cid, text='TEST_t58 hello', mention=False):
    """Post a real message and run the real message push handler in-process; return (msg, notification, attempt)."""
    import notify
    body = {'client_id': 'AUDIT_' + uuid.uuid4().hex, 'text': text}
    if mention:
        body['mentions'] = [RCPT]
    r = call(AUTHOR, 'POST', f'/api/channels/{cid}/messages', json=body)
    assert r.status_code == 200, r.text
    msg = r.json()
    msg = DB.messages.find_one({'id': msg['id']}, {'_id': 0})
    if mention and RCPT not in (msg.get('mentions') or []):
        DB.messages.update_one({'id': msg['id']}, {'$set': {'mentions': [RCPT]}}); msg['mentions'] = [RCPT]
    author = DB.users.find_one({'user_id': AUTHOR}, {'_id': 0})
    LOOP.run_until_complete(notify.message_push(msg, author, cid))
    n = DB.notifications.find_one({'dedupe_key': f"msg:{msg['id']}:{RCPT}"}, {'_id': 0})
    assert n, 'message notification not created'
    att = DB.notification_attempts.find_one({'notification_id': n['id']}, {'_id': 0})
    assert att and att['status'] == 'queued'
    return msg, n, att


def send(att):
    import notify
    LOOP.run_until_complete(notify._push_send({'attempt_id': att['id']}))
    return DB.notification_attempts.find_one({'id': att['id']})['status']


# baseline: a still-valid message and mention push is sent
@pytest.mark.parametrize('mention', [False, True])
def test_valid_message_push_is_sent(push, setup, mention):
    cid, _ = setup
    msg, n, att = queue(cid, mention=mention)
    assert n['kind'] == ('mention' if mention else 'message')
    assert send(att) == 'provider_accepted'
    assert len(push) == 1 and push[0]['url'] == f'/chat/{cid}'


# recipient removed from the chat (membership deleted via admin route) before send
@pytest.mark.parametrize('mention', [False, True])
def test_not_sent_after_recipient_removed(push, setup, mention):
    cid, _ = setup
    _, n, att = queue(cid, mention=mention)
    r = call(ADMIN, 'POST', f'/api/channels/{cid}/members', json={'remove': [RCPT]})
    assert r.status_code == 200, r.text
    assert not DB.memberships.find_one({'channel_id': cid, 'user_id': RCPT})
    assert send(att) == 'cancelled_resolved'
    assert not push
    assert DB.notifications.find_one({'id': n['id']})['push_status'] == 'cancelled_resolved'


# recipient muted the chat after the message was queued
@pytest.mark.parametrize('mention', [False, True])
def test_not_sent_after_recipient_muted(push, setup, mention):
    cid, _ = setup
    _, _, att = queue(cid, mention=mention)
    r = call(RCPT, 'POST', f'/api/channels/{cid}/flags', json={'muted': True})
    assert r.status_code == 200 and r.json().get('muted') is True
    assert send(att) == 'cancelled_resolved'
    assert not push


# message deleted for everyone by its author before send
@pytest.mark.parametrize('mention', [False, True])
def test_not_sent_after_message_deleted(push, setup, mention):
    cid, _ = setup
    msg, _, att = queue(cid, mention=mention)
    r = call(AUTHOR, 'POST', f"/api/messages/{msg['id']}/delete", json={'scope': 'everyone'})
    assert r.status_code == 200, r.text
    assert send(att) == 'cancelled_resolved'
    assert not push


# message hard-removed from the DB (defensive) before send
def test_not_sent_if_message_missing(push, setup):
    cid, _ = setup
    msg, _, att = queue(cid)
    DB.messages.delete_one({'id': msg['id']})
    assert send(att) == 'cancelled_resolved'
    assert not push


# 'delete for me' by the author only hides it for the author: recipient's push still goes
def test_delete_for_me_still_sent(push, setup):
    cid, _ = setup
    msg, _, att = queue(cid)
    r = call(AUTHOR, 'POST', f"/api/messages/{msg['id']}/delete", json={'scope': 'me'})
    assert r.status_code == 200
    assert send(att) == 'provider_accepted' and len(push) == 1


# muting then unmuting before send: push goes
def test_unmuted_again_is_sent(push, setup):
    cid, _ = setup
    _, _, att = queue(cid)
    call(RCPT, 'POST', f'/api/channels/{cid}/flags', json={'muted': True})
    call(RCPT, 'POST', f'/api/channels/{cid}/flags', json={'muted': False})
    assert send(att) == 'provider_accepted' and len(push) == 1
