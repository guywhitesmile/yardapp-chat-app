"""100 and 200 distinct fictional identities, real limiter, local test database."""
import concurrent.futures as cf
import os, time, uuid
from collections import Counter
import requests
from test_journeys import BASE, DB, today

def test_concurrent_distinct_users():
    assert DB.name.endswith('_audit') and BASE.startswith('http://127.0.0.1:')
    n=int(os.environ['AUDIT_CAPACITY'])
    template=DB.users.find_one({'user_id':'demo_staff_a'},{'_id':0})
    cid=DB.channels.find_one({'name':'Work'})['id']
    membership=DB.memberships.find_one({'channel_id':cid,'user_id':'demo_staff_a'},{'_id':0})
    users=['audit_capacity_'+uuid.uuid4().hex for _ in range(n)]
    DB.users.insert_many([{**template,'id':u,'user_id':u,'name':'Audit staff '+str(i),'email':u+'@example.invalid'} for i,u in enumerate(users)])
    DB.memberships.insert_many([{**membership,'id':uuid.uuid4().hex,'user_id':u} for u in users])
    def journey(u):
        s=requests.Session();h={'X-Audit-User':u,'X-Forwarded-For':'10.98.42.1'}; out=[]
        for path in ['/api/channels',f'/api/dailies2?date={today()}','/api/meds/day']:
            t=time.monotonic()
            r=s.get(BASE+path,headers=h,timeout=60)
            out.append((path,r.status_code,time.monotonic()-t))
        data={'text':'AUDIT capacity message','client_id':'audit_capacity_'+u}
        for _ in range(2):
            t=time.monotonic();r=s.post(BASE+f'/api/channels/{cid}/messages',headers=h,json=data,timeout=60)
            out.append(('send',r.status_code,time.monotonic()-t))
        return out
    with cf.ThreadPoolExecutor(max_workers=n) as pool:
        results=[v for batch in pool.map(journey,users) for v in batch]
    stats={}
    for path in sorted({r[0] for r in results}):
        rows=[r for r in results if r[0]==path]; lat=sorted(r[2]*1000 for r in rows)
        stats[path]={'codes':dict(Counter(r[1] for r in rows)),'p50_ms':round(lat[len(lat)//2]),'p95_ms':round(lat[min(len(lat)-1,int(len(lat)*.95))])}
    saved=DB.messages.count_documents({'client_id':{'$in':['audit_capacity_'+u for u in users]}})
    print('CAPACITY',n,'distinct identities',len(set(users)),'stats',stats,'saved',saved,flush=True)
    assert all(r[1]==200 for r in results)
    assert saved==n
