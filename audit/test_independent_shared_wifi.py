"""59 separate fictional staff accounts sharing one source IP. Local _audit only.
One GET /channels per four seconds, exactly as the app's foreground polling code.
No external endpoints or traffic generation against preview or production.
"""
import os,time,uuid,concurrent.futures as cf
from collections import Counter
from pymongo import MongoClient
import requests
import pytest
from test_journeys import DB,BASE
assert DB.name.endswith('_audit')
assert BASE.startswith('http://127.0.0.1:')

def test_59_staff_at_one_address_can_poll_and_post():
    template=DB.users.find_one({'user_id':'demo_staff_a'},{'_id':0})
    users=[]; ip='10.98.42.1'
    for i in range(59):
        u='audit_wifi_'+uuid.uuid4().hex;users.append(u)
        DB.users.insert_one({**template,'id':u,'user_id':u,'name':'Audit staff '+str(i),'email':u+'@example.invalid'})
    work=DB.channels.find_one({'name':'Work'}); cid=work['id']
    membership=DB.memberships.find_one({'channel_id':cid,'user_id':'demo_staff_a'},{'_id':0})
    assert membership
    for u in users:
        DB.memberships.insert_one({**membership,'id':uuid.uuid4().hex,'user_id':u})
    def get(u):
        return requests.get(BASE+'/api/channels',headers={'X-Audit-User':u,'X-Forwarded-For':ip},timeout=30).status_code
    start=time.monotonic(); counts=Counter(); rounds=[]
    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        for i in range(15):
            target=start+4*i
            time.sleep(max(0,target-time.monotonic()))
            c=Counter(ex.map(get,users));counts.update(c);rounds.append(dict(c))
    # Real message attempt immediately after the chat polling load.
    responses=[]
    for u in users[:3]:
        r=requests.post(BASE+f'/api/channels/{cid}/messages',headers={'X-Audit-User':u,'X-Forwarded-For':ip},json={'client_id':'AUDIT_wifi_'+uuid.uuid4().hex,'text':'AUDIT shared-Wi-Fi check'},timeout=30)
        responses.append(r.status_code)
    print('SHARED_WIFI rounds',rounds,'poll totals',dict(counts),'message statuses',responses,flush=True)
    assert counts=={200:885} and responses==[200,200,200], (dict(counts),responses)
