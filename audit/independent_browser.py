"""Phone-sized UI audit, real app UI and API, test-only auth adapter.
Never point at the Emergent preview or production. Starts with seeded _audit database.
"""
import asyncio, json, os, re, sys, time, traceback, uuid
from datetime import date
from pathlib import Path
from playwright.async_api import async_playwright
from pymongo import MongoClient
import requests
BE='http://localhost:8030'; FE='http://localhost:3010'
DB=MongoClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]
assert DB.name.endswith('_audit') and os.environ['MONGO_URL'].startswith(('mongodb://localhost','mongodb://127.0.0.1'))
OUT=Path('audit-browser-evidence'); OUT.mkdir(exist_ok=True)
RESULT=[]
TR='demo_trainer'; STAFF='demo_staff_a'; DR='audit_driver'
PORTALS={'vet_board':('vet','audit_visiting_vet','veterinary'), 'stomach_scope':('vet','audit_visiting_vet','veterinary'), 'farrier':('farrier','audit_farrier',None), 'clipping':('clipping','audit_clipper','clipping'), 'chiropractor':('chiropractor','audit_chiropractor','chiropractor'), 'physio':('physio','audit_physio','physio')}

def req(u,path,method='get',**kw):
    r=requests.request(method,BE+path,headers={'X-Audit-User':u},timeout=30,**kw); r.raise_for_status(); return r.json()

def day():return req(TR,'/api/meds/day')['date']

def horse():
    # test-only fixture setup, no UI shortcuts used for posting or completion
    admin=DB.users.find_one({'role':'admin','active':True})['user_id']
    return req(admin,'/api/horses',method='post',json={'name':'Audit UI '+uuid.uuid4().hex[:8],'barn_id':'A'})

def note():return 'AUDIT '+uuid.uuid4().hex[:8]

def record(label,ok,details=''):
    RESULT.append({'case':label,'pass':ok,'details':details}); print(('PASS' if ok else 'FAIL')+' '+label+' '+details,flush=True)
    (OUT/'results.json').write_text(json.dumps(RESULT,indent=2))

async def context(browser,user):
    c=await browser.new_context(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True,locale='en-IE',timezone_id='Europe/Dublin',service_workers='block')
    async def route(r): await r.continue_(headers={**r.request.headers,'X-Audit-User':user})
    await c.route('http://localhost:8030/**',route)
    p=await c.new_page()
    p.on('pageerror',lambda e: print(f'PAGEERROR {user}: {e}',flush=True))
    return c,p

async def go(p,path):
    await p.goto(FE+path,wait_until='domcontentloaded'); await p.wait_for_timeout(300)

async def open_all(p):
    """Driver Portal: with several journeys each is a closed card; open every one (their open state then survives saves)."""
    await p.get_by_test_id('transport-portal').locator('[data-ya-loading]').wait_for(state='detached',timeout=25000)
    closed=p.locator('[data-open=false] [data-testid^=trip-toggle-]')
    for _ in range(50):
        if not await closed.count(): break
        await closed.first.click(); await p.wait_for_timeout(150)

async def choose(p,k):
    await p.get_by_test_id('structured-bar').click(timeout=15000)
    loc=p.get_by_test_id('structured-type-'+k)
    if not await loc.is_visible(): await p.get_by_test_id('structured-view-all').click()
    await loc.click(); await p.get_by_test_id('structured-sheet').wait_for()

async def pick(p,h):
    await p.get_by_test_id('structured-horse-input').fill(h['name'])
    await p.get_by_test_id('structured-horse-option-'+h['id']).wait_for()
    assert not await p.get_by_test_id('structured-sheet-actions').is_visible(), 'Footer overlaps horse search'
    await p.get_by_test_id('structured-horse-option-'+h['id']).click()
    await p.get_by_test_id('structured-sheet-actions').wait_for()

async def chip(p,k,o):
    v=p.get_by_test_id('structured-opt-'+k+'-'+re.sub(r'\W+','-',o).lower())
    if not await v.is_visible():
        ch=p.get_by_test_id('structured-change-'+k)
        if await ch.is_visible(): await ch.click()
    if await v.get_attribute('aria-pressed')!='true': await v.click()

async def pick_date(p,key):
    await p.get_by_test_id(key).click()
    dlg=p.get_by_test_id(key+'-calendar')
    today_button=dlg.locator('button').filter(has_text=re.compile('^'+str(date.fromisoformat(day()).day)+'$'))
    if await today_button.count()!=1:
        today_button=dlg.locator('button:not(.day-outside)').filter(has_text=re.compile('^'+str(date.fromisoformat(day()).day)+'$'))
    await today_button.first.click()

async def fill(p,k,opt):
    if k=='vet_board':
        await chip(p,'procedure',opt)
        if opt=='X-ray': await p.get_by_test_id('structured-field-xray_of').fill('Audit left fore')
    elif k=='farrier': await chip(p,'activity',opt)
    elif k=='clipping': await chip(p,'clip',opt)
    elif k=='bandages':await chip(p,'type',opt)
    elif k=='weights': await p.get_by_test_id('structured-field-kg').fill(str(opt))
    elif k=='temperatures': await p.get_by_test_id('structured-temperature-input').fill(str(opt))
    elif k=='leavers': await p.get_by_test_id('leavers-amount-'+opt.replace('/','-')).click()
    elif k in ('peptizole','antepsin','antibiotics'):
        if k=='peptizole': await p.get_by_test_id('pep-mode-custom').click()
        if k=='antibiotics': await p.get_by_test_id('antibiotic-'+opt.lower()).click()
        await pick_date(p,'structured-start-date'); await pick_date(p,'structured-last-date')
    elif k=='other_medication':
        await p.get_by_test_id('structured-field-product').fill('Audit test product')
        await pick_date(p,'structured-date-last')
    # Others have valid defaults; their alternate modes are exercised by API matrix.

async def post(p,k,h,opt):
    await choose(p,k); await pick(p,h); await fill(p,k,opt)
    post=p.get_by_test_id('structured-post'); assert await post.is_enabled(),'Post unexpectedly disabled'
    async with p.expect_response(lambda r:'/structured' in r.url and r.request.method=='POST',timeout=20000) as ev:
        await post.click()
    r=await ev.value; assert r.status==200,await r.text()
    body=await r.json(); assert all(e['status']=='saved' for e in body['structured']['entries']),body
    await p.get_by_test_id('structured-sheet').wait_for(state='hidden')
    return body

async def reveal(p,testid):
    """Portal work cards start closed when there are several: open the card holding this row (it stays mounted while closed)."""
    el=p.get_by_test_id(testid); await el.wait_for(state='attached',timeout=20000)
    if not await el.is_visible():
        await el.evaluate("e=>e.closest('section').querySelector('[data-testid$=\"-toggle\"]').click()"); await p.wait_for_timeout(200)

async def supplier(p,k,h,body):
    portal,user,section=PORTALS[k]; await go(p,'/')
    await p.get_by_test_id(portal+'-portal').wait_for(timeout=20000)
    r,=[r for r in req(user,'/api/portal/'+portal+'?date='+day())['rows'] if h['id'] in r['horse_ids']]
    rid=r['row_id']; tid=portal+'-'+rid
    await reveal(p,portal+'-tick-'+rid)
    tick=p.get_by_test_id(portal+'-tick-'+rid); await tick.wait_for()
    if r['result_required']:
        assert await tick.is_disabled(),'Result-required tick available before result'
    result=note(); notes=note(); has=await p.get_by_test_id(tid+'-result-input').count()>0
    if has: await p.get_by_test_id(tid+'-result-input').fill(result)
    await p.get_by_test_id(tid+'-notes-input').fill(notes)
    async with p.expect_response(lambda x:'/portal/'+portal+'/done' in x.url and x.request.method=='POST',timeout=20000) as ev:
        await tick.click()
    r2=await ev.value; assert r2.status==200,await r2.text()
    for u in (TR,STAFF):
        d=req(u,'/api/dailies2?date='+day()); row,=[d for g in d['groups'].values() for d in g if d['row_id']==rid]
        assert row['portal_done']['notes']==notes
        if has: assert row['portal_done']['result']==result
    hp=req(TR,'/api/horses/'+h['id']); work,=[w for w in hp['work'] if w['op_id']==r['op_id']]
    assert work['status']=='done' and work['notes']==notes
    a={s['key']:s for s in req(TR,'/api/accounts/day?date='+day())['sections']}
    if section: assert len([j for j in a[section]['jobs'] if j['source']['row_id']==rid])==1
    else: assert 'farrier' not in a

async def case(browser,k,opt):
    h=horse(); c,p=await context(browser,TR); sp=None;sc=None
    label=f'{k} / {opt}'
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id']); await p.get_by_test_id('structured-bar').wait_for(timeout=25000)
        body=await post(p,k,h,opt)
        if k in PORTALS:
            sc,sp=await context(browser,PORTALS[k][1]); await supplier(sp,k,h,body); await sc.close();sp=None
        else:
            assert DB.structured_entries.find_one({'message_id':body['id'],'horse_id':h['id'],'status':'saved'})
        record(label,True)
    except Exception as e:
        record(label,False,repr(e)[:800]); await (sp or p).screenshot(path=str(OUT/(re.sub(r'\W+','-',label)+'.png')))
    finally:
        if sc: await sc.close()
        await c.close()

async def custom(browser):
    h,k=horse(),horse(); c,p=await context(browser,DR); title='AUDIT Fethard '+uuid.uuid4().hex[:6]
    try:
        await go(p,'/'); await p.get_by_test_id('trip-new').click(timeout=25000)
        await p.get_by_test_id('trip-new-destination').fill(title)
        for hx in (h,k):
            await p.get_by_test_id('trip-new-horse-search').fill(hx['name'])
            await p.get_by_test_id('trip-new-horse-'+hx['id']).click()
        person=req(DR,'/api/portal/staff')[0]; staff=person['user_id']
        await p.get_by_test_id('trip-new-staff-search').fill(person['name']); await p.get_by_test_id('trip-new-staff-'+staff).click()
        assert await p.get_by_test_id('trip-new-miles').count()==0  # drivers no longer enter km
        await p.get_by_test_id('trip-new-notes').fill('Audit trip')
        async with p.expect_response(lambda r:'/portal/transport/custom' in r.url and r.request.method=='POST') as v: await p.get_by_test_id('trip-new-save').click()
        r=await v.value; assert r.status==200,await r.text()
        t,=[t for t in req(DR,'/api/portal/transport?date='+day())['trips'] if t.get('destination')==title]
        await open_all(p)
        await p.get_by_test_id('trip-weight-'+h['id']).fill('498'); await p.get_by_test_id('trip-weight-'+h['id']).press('Enter')
        await p.get_by_test_id('trip-staff-tick-'+staff).click(); await p.get_by_test_id('trip-horse-tick-'+h['id']).click()
        await p.get_by_test_id('trip-complete-'+t['id']).click()  # the second horse stayed home: confirm it
        await p.get_by_test_id('trip-complete-rest-didnt-go-'+t['id']).click()
        for _ in range(30):
            if any(x['id']==t['id'] and x.get('completed') for x in req(DR,'/api/portal/transport?date='+day())['trips']): break
            await p.wait_for_timeout(500)
        for user in (TR,STAFF): assert any(x['id']==t['id'] and x['completed'] for x in req(user,'/api/dailies2?date='+day())['trips'])
        a=next(s for s in req(TR,'/api/accounts/day?date='+day())['sections'] if s['key']=='racing_transport')
        entry,=[x for x in a['trips'] if x['id']=='trip:'+t['id']]; assert [x['name'] for x in entry['horses']]==[h['name']]
        assert any(w['title']==title and w['weight_kg']==498 for w in req(TR,'/api/horses/'+h['id'])['work'])
        record('custom transport UI',True)
    except Exception as e: record('custom transport UI',False,repr(e)[:800]);await p.screenshot(path=str(OUT/'custom-trip.png'))
    finally:await c.close()

async def racing(browser):
    c,p=await context(browser,'demo_racing')
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Racing'})['id']);await p.get_by_test_id('structured-bar').wait_for(timeout=25000)
        await choose(p,'going_racing'); await pick_date(p,'racing-date'); await p.get_by_test_id('racing-course').select_option('Leopardstown')
        decl=list(DB.hri_declarations.find({'date':day(),'racecourse':'Leopardstown','fixture':'audit'}));assert decl
        for h in decl:await p.get_by_test_id('racing-horse-'+h['horse_id']).click()
        await p.get_by_test_id('structured-post').click();await p.get_by_test_id('structured-sheet').wait_for(state='hidden')
        dc,dp=await context(browser,DR);await go(dp,'/');await dp.get_by_test_id('transport-portal').wait_for(timeout=25000);await open_all(dp)
        for h in decl:
            await dp.get_by_test_id('trip-weight-'+h['horse_id']).fill('512');await dp.get_by_test_id('trip-weight-'+h['horse_id']).press('Enter')
            await dp.get_by_test_id('trip-horse-tick-'+h['horse_id']).click()
        await dp.wait_for_timeout(1500)
        rt,=[t for t in req(DR,'/api/portal/transport?date='+day())['trips'] if t.get('racecourse')=='Leopardstown' and t.get('kind')!='custom']
        await dp.get_by_test_id('trip-complete-'+rt['id']).click(); await dp.wait_for_timeout(1500)  # Accounts counts a trip once the driver confirms it complete
        a=next(s for s in req(TR,'/api/accounts/day?date='+day())['sections'] if s['key']=='racing_transport');assert any(x.get('racecourse')=='Leopardstown' for x in a['trips'])
        await dc.close();record('Going Racing UI + driver ticks',True)
    except Exception as e:record('Going Racing UI + driver ticks',False,repr(e)[:800]);await p.screenshot(path=str(OUT/'racing.png'))
    finally:await c.close()

async def main():
    forms=req(TR,'/api/structured/types')['forms']
    opts=lambda f,k:next(x['options'] for x in forms[f]['fields'] if x['k']==k)
    cases=[('vet_board',v) for v in opts('vet_board','procedure')]+[('farrier',v) for v in opts('farrier','activity')]+[('clipping',v) for v in opts('clipping','clip')]+[('bandages',v) for v in opts('bandages','type')]+[('antibiotics',v) for v in ('Doxivet','Wondercef','Baytril')]+[('leavers',v) for v in ('1/2','1','2','3')]+[('temperatures',v) for v in (37.8,38.2)]+[('weights',v) for v in (480,510)]+[(k,None) for k in ('stomach_scope','chiropractor','physio','oats_left','peptizole','antepsin','other_medication','trot_up')]
    async with async_playwright() as pw:
        b=await pw.chromium.launch(headless=True)
        # Allow prerequisites to settle before going through each form with separate identities.
        for k,o in cases: await case(b,k,o)
        await racing(b);await custom(b)
        await b.close()
    print('Browser acceptance:',sum(x['pass'] for x in RESULT),'/',len(RESULT),'passed',flush=True)
    return 0 if all(x['pass'] for x in RESULT) else 1

if __name__=='__main__':sys.exit(asyncio.run(main()))
