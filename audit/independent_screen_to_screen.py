"""Screen-to-screen audit. Actual UI posts and navigates to detail, not just saved DB rows.
Isolated fictional database and test auth only. Each shard has its own DB.
"""
import asyncio, os, re, sys
from playwright.async_api import async_playwright
from independent_browser import DB, OUT, RESULT, TR, STAFF, PORTALS, context, horse, go, choose, pick, fill, req, day, record, supplier

# Expected destinations derived from the agreed Dailies structure, not the horse summary's current count.
MAP={'oats_left':('health','monitoring','oats-card'),'leavers':('health','monitoring','leavers-card'),'temperatures':('health','monitoring','temps-card'),'weights':('health','monitoring','weights-card'),'bandages':('health','monitoring','bandages-card'),'trot_up':('health','monitoring','trotups-card'),
'vet_board':('veterinary','veterinary',None),'stomach_scope':('veterinary','veterinary',None),'farrier':('care','services','farrier-card'),'clipping':('care','services','clipping-card'),'chiropractor':('care','services','chiropractor-card'),'physio':('care','services','physio-card'),
'peptizole':('medication','treatments',None),'antepsin':('medication','treatments',None),'antibiotics':('medication','treatments',None),'other_medication':('medication','treatments',None)}
async def check(label, p, f):
    try:
        await f()
        record(label,True)
    except Exception as e:
        record(label,False,repr(e)[:700])
        await p.screenshot(path=str(OUT/(re.sub(r'[^a-zA-Z0-9]+','-',label)+'.png')))
async def daily(p,h,k):
    sec,group,card=MAP[k]
    route='/dailies/c/'+group
    if group=='treatments':
        m=req(TR,'/api/meds/day?date='+day())
        keys=[s['key'] for s in m['sections'] if any(r['horse']['id']==h['id'] for r in s['rows'])]
        if keys: route+='/'+keys[0]
    await go(p,route)
    if card:
        toggle=p.get_by_test_id(card+'-toggle')
        await toggle.wait_for(timeout=15000)
        if await toggle.get_attribute('aria-expanded')=='false': await toggle.click()
    if group=='veterinary':  # Henry's Veterinary Dailies: one closed card per procedure, as in the vet portal (a card can arrive with the background refresh)
        for _ in range(30):
            await p.evaluate("() => document.querySelectorAll('[data-testid^=vet-daily-] > button[aria-expanded=false]').forEach((b) => b.click())")
            if await p.get_by_text(h['name'],exact=False).locator('visible=true').count(): break
            await p.wait_for_timeout(500)
    await p.get_by_text(h['name'],exact=False).locator('visible=true').first.wait_for(timeout=15000)
async def history(p,h,k,opt):
    sec,_,_=MAP[k]
    await go(p,'/horses/'+h['id'])
    await p.get_by_test_id('horse-detail').wait_for(timeout=15000)
    card=p.get_by_test_id('horse-section-'+sec)
    await card.click()
    v=p.get_by_test_id('horse-view-'+sec)
    await v.wait_for(timeout=15000)
        for t in await v.locator('button[data-testid^=rec-card-][aria-expanded=false]').all(): await t.click()
    await v.wait_for(timeout=15000)
    # Assert a real rendered record, not a summary count or DB document.
    row=v.locator('[data-testid^="rec-"]').filter(has_text=re.compile(r'.+'))
    await row.first.wait_for(timeout=10000)
    assert not await v.get_by_text('Nothing recorded from the chats yet.',exact=True).count()
    expected={'oats_left':'Left their oats behind','leavers':'Leaver','temperatures':str(opt),'weights':str(opt),'peptizole':'Peptizole','antepsin':'Antepsin','antibiotics':opt,'other_medication':'Audit test product','trot_up':'Trot','bandages':opt,'vet_board':opt,'stomach_scope':'Stomach scope','farrier':opt,'clipping':opt,'chiropractor':'Chiropractor','physio':'Physio'}[k]
    await v.get_by_text(expected,exact=False).first.wait_for(timeout=10000)
    if k=='oats_left': await v.get_by_text(re.compile(r'2 scoop',re.I)).first.wait_for(timeout=10000)
    await p.screenshot(path=str(OUT/('history-'+k+'-'+h['id']+'.png')))
async def case(b,k,opt):
    h=horse(); c,p=await context(b,TR); sc,sp=await context(b,STAFF)
    label=f'{k} / {opt}'
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id'])
        await choose(p,k);await pick(p,h);await fill(p,k,opt)
        if k=='oats_left':
            await p.get_by_test_id('leavers-amount-2').click()
            await p.get_by_test_id('structured-add-note').click()
            await p.get_by_test_id('structured-note-input').fill('Audit feed observation')
        async with p.expect_response(lambda r:'/structured' in r.url and r.request.method=='POST',timeout=20000) as ev:
            await p.get_by_test_id('structured-post').click()
        r=await ev.value;assert r.status==200,await r.text()
        body=await r.json();assert all(e['status']=='saved' for e in body['structured']['entries'])
        await p.get_by_test_id('structured-sheet').wait_for(state='hidden')
        record(label+' / Chat post',True)
        await check(label+' / Henry Dailies',p,lambda:daily(p,h,k))
        await check(label+' / Staff Dailies',sp,lambda:daily(sp,h,k))
        await check(label+' / Horse detail actual visible record',p,lambda:history(p,h,k,opt))
        if k in PORTALS:
            pc,pp=await context(b,PORTALS[k][1])
            try:
                await check(label+' / Supplier completion and backend links',pp,lambda:supplier(pp,k,h,body))
                await check(label+' / Horse detail after completion',p,lambda:history(p,h,k,opt))
            finally: await pc.close()
    except Exception as e:
        record(label+' / Chat setup or posting',False,repr(e)[:700])
        await p.screenshot(path=str(OUT/(re.sub(r'[^a-zA-Z0-9]+','-',label)+'-setup.png')))
    finally:
        await c.close();await sc.close()
async def main():
    forms=req(TR,'/api/structured/types')['forms']
    opts=lambda f,k:next(x['options'] for x in forms[f]['fields'] if x['k']==k)
    cases=[('oats_left',None)]+[('vet_board',v) for v in opts('vet_board','procedure')]+[('farrier',v) for v in opts('farrier','activity')]+[('clipping',v) for v in opts('clipping','clip')]+[('bandages',v) for v in opts('bandages','type')]+[('antibiotics',v) for v in ('Doxivet','Wondercef','Baytril')]+[('leavers',v) for v in ('1/2','1','2','3')]+[('temperatures',v) for v in (37.8,38.2)]+[('weights',v) for v in (480,510)]+[(k,None) for k in ('stomach_scope','chiropractor','physio','peptizole','antepsin','other_medication','trot_up')]
    shard=int(os.environ.get('AUDIT_SHARD','0'))
    async with async_playwright() as pw:
        b=await pw.chromium.launch(headless=True)
        for k,o in cases[shard::4]: await case(b,k,o)
        await b.close()
    print('SCREEN CHECKS',sum(x['pass'] for x in RESULT),'/',len(RESULT),'passed',flush=True)
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
