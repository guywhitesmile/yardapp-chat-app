"""Current mobile UI: instructor, two Dailies viewers, professional, horse history, Accounts.
Isolated fictional database and distinct audit identities. No provider or production calls.
"""
import asyncio, time, sys
from playwright.async_api import async_playwright
from independent_browser import DB, OUT, TR, STAFF, PORTALS, context, horse, go, post, req, day, note, record, reveal
from independent_browser import RESULT

async def visible(page, text, limit=25):
    await page.get_by_text(text,exact=False).locator('visible=true').first.wait_for(state='visible',timeout=limit*1000)
async def one(b,k,opt):
    h=horse(); p,u,a=PORTALS[k]; group='veterinary' if p=='vet' else 'services'
    label=f'{k} live multi-user'
    contexts=[]; pages=[]
    try:
        for ident in (TR,TR,STAFF,u,TR,TR):
            c,pg=await context(b,ident);contexts.append(c);pages.append(pg)
        chat,henry,staff,pro,hp,acc=pages
        paths=['/chat/'+DB.channels.find_one({'name':'Work'})['id'],'/dailies/c/'+group,'/dailies/c/'+group,'/','/horses/'+h['id'],'/accounts/day']
        await asyncio.gather(*(go(pg,path) for pg,path in zip(pages,paths)))
        for v in (henry,staff):
            await v.get_by_test_id('daily-category-'+group).wait_for(timeout=15000)
            if group=='services':
                tg=v.get_by_test_id(p+'-card-toggle')
                if await tg.get_attribute('aria-expanded')=='false': await tg.click()
        await pro.get_by_test_id(p+'-portal').wait_for(timeout=15000)
        await hp.get_by_test_id('horse-detail').wait_for(timeout=15000)
        await hp.get_by_test_id('horse-section-'+('veterinary' if p=='vet' else 'care')).click()
        await acc.get_by_test_id('accounts-day').wait_for(timeout=15000)
        if a:
            tg=acc.get_by_test_id('acct-toggle-'+a)
            if await tg.get_attribute('aria-expanded')=='false': await tg.click()
        await post(chat,k,h,opt)
        r,=[r for r in req(u,'/api/portal/'+p+'?date='+day())['rows'] if h['id'] in r['horse_ids']]
        rid=r['row_id'];tid=p+'-'+rid
        await reveal(pro,p+'-tick-'+rid)  # several work cards start closed: open the one holding this horse
        if group=='veterinary':  # Henry's Veterinary Dailies: one closed card per procedure (a new card can arrive with the refresh)
            for v in (henry,staff):
                for _ in range(30):
                    await v.evaluate("() => document.querySelectorAll('[data-testid^=vet-daily-] > button[aria-expanded=false]').forEach((b) => b.click())")
                    if await v.get_by_text(h['name'],exact=False).locator('visible=true').count(): break
                    await v.wait_for_timeout(500)
        await asyncio.gather(visible(henry,h['name']),visible(staff,h['name']),visible(pro,h['name']))
        tick=pro.get_by_test_id(p+'-tick-'+rid);await tick.wait_for(timeout=15000)
        result=note(); notes=note(); has=await pro.get_by_test_id(tid+'-result-input').count()>0
        if r['result_required']: assert await tick.is_disabled()
        if has: await pro.get_by_test_id(tid+'-result-input').fill(result)
        await pro.get_by_test_id(tid+'-notes-input').fill(notes)
        async with pro.expect_response(lambda x:'/portal/'+p+'/done' in x.url and x.request.method=='POST') as rv: await tick.click()
        v=await rv.value;assert v.status==200,await v.text()
        start=time.monotonic()
        async def watch(pg):
            await visible(pg,notes)
            if has: await visible(pg,result)
            return round(time.monotonic()-start,2)
        htime,stime=await asyncio.gather(watch(henry),watch(staff))
        record(label+' completion appears on both open Dailies',True,f'Henry={htime}s staff={stime}s')
        # Horse record rendered on screen, with result / expanded notes as applicable (cards start closed: open the first).
        card=hp.locator('button[data-testid^="rec-card-"][aria-expanded="false"]').first
        await card.wait_for(timeout=30000); await card.click()
        work=hp.locator('button[data-testid^="rec-work-"]').first
        await work.wait_for(timeout=30000)
        if has: await visible(hp,result)
        await work.click(); await visible(hp,notes)
        record(label+' horse section actual UI',True)
        if a: await visible(acc,h['name'],30)
        else: assert not await acc.get_by_text(h['name'],exact=False).count()
        record(label+' Accounts actual UI',True)
        for tag,pg in [('henry',henry),('staff',staff),('portal',pro),('horse',hp),('accounts',acc)]:
            await pg.screenshot(path=str(OUT/f'live-{k}-{tag}.png'))
    except Exception as e:
        record(label,False,repr(e)[:800])
        for i,pg in enumerate(pages):
            try: await pg.screenshot(path=str(OUT/f'live-{k}-failure-{i}.png'))
            except Exception: pass
    finally:
        for c in contexts: await c.close()
async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for k,o in [('vet_board','Bloods'),('farrier','Front shoes'),('clipping','Full'),('chiropractor',None),('physio',None)]:
            await one(b,k,o)
        await b.close()
    print('Current live browser steps:',sum(x['pass'] for x in RESULT),'/',len(RESULT),flush=True)
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__': sys.exit(asyncio.run(main()))
