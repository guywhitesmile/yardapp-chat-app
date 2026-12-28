"""Actual mobile Dailies outcome controls and rendered history consistency."""
import asyncio,sys,re
from datetime import date,timedelta
from playwright.async_api import async_playwright
from independent_browser import DB,OUT,RESULT,TR,STAFF,PORTALS,context,horse,go,post,req,day,record
from independent_screen_to_screen import MAP
from independent_rendered_outcomes import actual_accounts,check
async def open_daily(p,h,k,d):
    sec,group,card=MAP[k]
    await go(p,'/dailies/c/'+group+'?date='+d)
    if card:
        t=p.get_by_test_id(card+'-toggle').filter(visible=True).first
        await t.wait_for(timeout=15000)
        if await t.get_attribute('aria-expanded')=='false': await t.click()
    elif group=='veterinary':  # one card per procedure, closed on entry: wait for the cards before opening them
        await p.locator('[data-testid^=vet-daily-][data-testid$=-toggle], [data-testid=arrangement-changes]').first.wait_for(timeout=15000)
    await p.wait_for_timeout(500)
    await p.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false], [data-testid=arrangement-changes-row][aria-expanded=false]').forEach(b=>b.click())")
    await p.get_by_text(h['name'],exact=False).locator('visible=true').first.wait_for(timeout=15000)
async def change(p,h,k,d,action,reason,new=None):
    await open_daily(p,h,k,d)
    groups=req(TR,'/api/dailies2?date='+d)['groups']
    row,=[r for g in groups.values() for r in g if h['id'] in r['horse_ids']]
    # Henry's Veterinary Dailies (redesigned) uses one card per procedure: vet-daily-<procedure>-<row>; services use <card>-<row>
    menu=p.locator('[data-testid$="-'+row['row_id']+'-menu"]').locator('visible=true').first
    await menu.wait_for(timeout=15000)
    tid=(await menu.get_attribute('data-testid'))[:-5]
    await menu.click()
    await p.get_by_test_id(tid+'-opt-'+action).click()
    if new: await p.get_by_test_id('outcome-date').fill(new)
    await p.get_by_test_id('outcome-reason').fill(reason)
    async with p.expect_response(lambda r:'/portal/outcome/' in r.url and r.request.method=='POST',timeout=20000) as ev:
        await p.get_by_test_id('outcome-save').click()
    r=await ev.value;assert r.status==200,await r.text()
    await p.get_by_test_id('outcome-dialog').wait_for(state='hidden')
async def verify_daily(p,h,k,d,reason):
    await open_daily(p,h,k,d)
    try:await p.get_by_text(reason,exact=False).first.wait_for(timeout=10000)
    except Exception:  # the banner can render after the first expand pass (closed by default): open what is still closed, once more
        await p.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false], [data-testid=arrangement-changes-row][aria-expanded=false]').forEach(b=>b.click())")
        await p.get_by_text(reason,exact=False).first.wait_for(timeout=10000)
async def verify_history(p,h,k,reason,word):
    await go(p,'/horses/'+h['id'])
    await p.get_by_test_id('horse-section-'+MAP[k][0]).click(timeout=15000)
    v=p.get_by_test_id('horse-view-'+MAP[k][0])
    await v.wait_for(timeout=15000)
    for t in await v.locator('button[data-testid^=rec-card-][aria-expanded=false]').all(): await t.click()
    await v.get_by_text(word,exact=False).first.wait_for(timeout=10000)
    if not await v.get_by_text(reason,exact=False).count():
        # expand any operation or work card; reason must be reachable in the history
        for row in await v.locator('button[data-testid^="rec-"]').all():
            await row.click()
            if await p.get_by_text(reason,exact=False).count(): break
    await p.get_by_text(reason,exact=False).first.wait_for(timeout=10000)
async def run(b,k,opt):
    h=horse();c,p=await context(b,TR);sc,sp=await context(b,STAFF)
    d=day();n=(date.fromisoformat(d)+timedelta(days=1)).isoformat()
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id']);await post(p,k,h,opt)
        await change(p,h,k,d,'reschedule','AUDIT moved because supplier unavailable',n)
        record(k+' / UI reschedule',True)
        await check(k+' / original day shows move reason',p,lambda:verify_daily(p,h,k,d,'AUDIT moved because supplier unavailable'))
        await check(k+' / staff new day shows move',sp,lambda:open_daily(sp,h,k,n))
        await change(p,h,k,n,'cancel','AUDIT cancelled after review')
        record(k+' / UI cancel',True)
        await check(k+' / staff cancellation reason',sp,lambda:verify_daily(sp,h,k,n,'AUDIT cancelled after review'))
        await check(k+' / horse cancellation history',p,lambda:verify_history(p,h,k,'AUDIT cancelled after review','Cancel'))
        await check(k+' / no charge after cancellation',p,lambda:actual_accounts(p,h,None))
    except Exception as e:
        record(k+' / lifecycle setup or action',False,repr(e)[:800]);await p.screenshot(path=str(OUT/(k+'-lifecycle.png')))
    finally:await c.close();await sc.close()
async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch(headless=True)
        for k,o in [('vet_board','Bloods'),('farrier','Full set'),('clipping','Trace'),('chiropractor',None),('physio',None)]:
            await run(b,k,o)
        await b.close()
    print('LIFECYCLE SCREEN CHECKS',sum(x['pass'] for x in RESULT),'/',len(RESULT),flush=True)
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
