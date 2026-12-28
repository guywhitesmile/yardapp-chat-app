"""Actual rendered supplier outcomes, Dailies, horse and Accounts. Local fictional data only."""
import asyncio, os, sys, re
from playwright.async_api import async_playwright
from independent_browser import DB, OUT, RESULT, TR, STAFF, PORTALS, context, horse, go, post, req, day, record, supplier
from independent_screen_to_screen import daily, MAP
async def check(label,p,fn):
    try:
        await fn();record(label,True)
    except Exception as e:
        record(label,False,repr(e)[:800]);await p.screenshot(path=str(OUT/(re.sub(r'[^a-zA-Z0-9]+','-',label)+'.png')))
async def actual_history(p,h,k,notes,result):
    await go(p,'/horses/'+h['id'])
    await p.get_by_test_id('horse-section-'+MAP[k][0]).click(timeout=15000)
    v=p.get_by_test_id('horse-view-'+MAP[k][0])
    await v.wait_for(timeout=15000)
        for t in await v.locator('button[data-testid^=rec-card-][aria-expanded=false]').all(): await t.click()
    row=v.locator('[data-testid^="rec-work-"]').filter(has_text=notes).first
    await row.wait_for(timeout=15000)
    assert 'Done' in await row.inner_text()
    if result: assert result in await row.inner_text()
    await row.click()
    await row.get_by_text('Original message',exact=True).wait_for(timeout=10000)
async def actual_daily(p,h,k,notes,result):
    await daily(p,h,k)
    row=p.get_by_text(h['name'],exact=False).first
    # Result is inline for services that require it; notes may be in the operation detail.
    if result: await p.get_by_text(result,exact=False).first.wait_for(timeout=10000)
    if not await p.get_by_text(notes,exact=False).count():
        await row.click()
        await p.get_by_text(notes,exact=False).first.wait_for(timeout=10000)
async def actual_accounts(p,h,section):
    await go(p,'/accounts/day')
    await p.get_by_test_id('accounts-day').wait_for(timeout=15000)
    if section is None:
        assert not await p.get_by_test_id('acct-section-farrier').count()
        # Open all chargeable sections to ensure this horse is absent.
        for t in await p.locator('[data-testid^="acct-toggle-"]').all():
            if await t.get_attribute('aria-expanded')=='false': await t.click()
        assert not await p.get_by_text(h['name'],exact=True).count()
    else:
        toggle=p.get_by_test_id('acct-toggle-'+section)
        if await toggle.get_attribute('aria-expanded')=='false': await toggle.click()
        s=p.get_by_test_id('acct-section-'+section)
        await s.get_by_text(h['name'],exact=True).wait_for(timeout=15000)
        assert await s.get_by_text(h['name'],exact=True).count()==1
async def run(b,k,opt):
    h=horse(); portal,u,section=PORTALS[k]
    c,p=await context(b,TR);sc,sp=await context(b,STAFF);pc,pp=await context(b,u)
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id'])
        body=await post(p,k,h,opt)
        await supplier(pp,k,h,body)
        w,=[w for w in req(TR,'/api/horses/'+h['id'])['work'] if w['status']=='done']
        notes=w['notes'];result=w.get('result')
        assert notes
        await check(k+' / Henry rendered completion',p,lambda:actual_daily(p,h,k,notes,result))
        await check(k+' / Staff rendered completion',sp,lambda:actual_daily(sp,h,k,notes,result))
        await check(k+' / Horse rendered result, notes and source',p,lambda:actual_history(p,h,k,notes,result))
        await check(k+' / Accounts rendered inclusion or exclusion',p,lambda:actual_accounts(p,h,section))
    except Exception as e: record(k+' / setup or supplier',False,repr(e)[:800])
    finally:
        for x in (c,sc,pc): await x.close()
async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch(headless=True)
        for k,o in [('vet_board','Bloods'),('vet_board','X-ray'),('stomach_scope',None),('farrier','Full set'),('clipping','Trace'),('chiropractor',None),('physio',None)]:
            await run(b,k,o)
        await b.close()
    print('RENDERED OUTCOME CHECKS',sum(x['pass'] for x in RESULT),'/',len(RESULT),flush=True)
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
