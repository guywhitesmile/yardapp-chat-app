"""Mobile browser acceptance for new lifecycle, date scoped alerts and 3-year history. Fictional Mongo only."""
import asyncio, copy, time, sys, uuid
from datetime import date,timedelta
from playwright.async_api import async_playwright
from independent_browser import DB, OUT, RESULT, TR, STAFF, context, horse, go, post, req, day, record
def D(n):return (date.fromisoformat(day())+timedelta(days=n)).isoformat()

async def lifecycle(b):
    h=horse();cs=[]
    try:
        for u in (TR,'audit_farrier',TR,STAFF):
            c,p=await context(b,u);cs.append((c,p))
        chat,pro,henry,staff=[p for c,p in cs]
        await go(chat,'/chat/'+DB.channels.find_one({'name':'Work'})['id']);await post(chat,'farrier',h,'Full set')
        await asyncio.gather(go(pro,'/'),go(henry,'/dailies/c/services'),go(staff,'/dailies/c/services'))
        row,=[r for r in req('audit_farrier','/api/portal/farrier?date='+day())['rows'] if h['id'] in r['horse_ids']]
        tid='farrier-'+row['row_id']
        await pro.get_by_test_id(tid+'-menu').click();await pro.get_by_test_id(tid+'-opt-reschedule').click()
        await pro.get_by_test_id('outcome-date').fill(D(2));await pro.get_by_test_id('outcome-reason').fill('AUDIT mobile move')
        async with pro.expect_response(lambda r:'/portal/outcome/' in r.url and r.request.method=='POST') as rv:await pro.get_by_test_id('outcome-save').click()
        resp=await rv.value;assert resp.status==200,await resp.text()
        for p in (henry,staff):
            tg=p.get_by_test_id('farrier-card-toggle')
            if await tg.get_attribute('aria-expanded')=='false':await tg.click()
            start=time.monotonic();await p.get_by_text('AUDIT mobile move',exact=False).first.wait_for(timeout=20000)
            print('MOVED_VIEW_LATENCY',round(time.monotonic()-start,2))
        await henry.screenshot(path=str(OUT/'new-outcome-henry.png'))
        await pro.screenshot(path=str(OUT/'new-outcome-supplier.png'))
        await go(pro,'/portal/farrier?date='+D(2))
        await pro.get_by_test_id('farrier-portal').wait_for(timeout=20000)
        nr,=[r for r in req('audit_farrier','/api/portal/farrier?date='+D(2))['rows'] if h['id'] in r['horse_ids']]
        tid='farrier-'+nr['row_id']
        await pro.get_by_test_id(tid+'-menu').click();await pro.get_by_test_id(tid+'-opt-cancel').click()
        await pro.get_by_test_id('outcome-reason').fill('AUDIT mobile cancel')
        async with pro.expect_response(lambda r:'/portal/outcome/' in r.url and r.request.method=='POST') as rv:await pro.get_by_test_id('outcome-save').click()
        assert (await rv.value).status==200
        await go(henry,'/dailies/c/services?date='+D(2));tg=henry.get_by_test_id('farrier-card-toggle')
        if await tg.get_attribute('aria-expanded')=='false':await tg.click()
        await henry.get_by_text('AUDIT mobile cancel',exact=False).first.wait_for(timeout=20000)
        await henry.screenshot(path=str(OUT/'new-outcome-cancel.png'))
        record('Mobile farrier reschedule and cancel -> both staff Dailies',True)
    except Exception as e:
        record('Mobile farrier reschedule and cancel -> both staff Dailies',False,repr(e)[:800])
        if cs:await cs[-1][1].screenshot(path=str(OUT/'new-outcome-failure.png'))
    finally:
        for c,p in cs:await c.close()

async def attention(b):
    h=horse(); c,p=await context(b,TR)
    try:
        ch=DB.channels.find_one({'name':'Work'})['id']
        # API creates genuine structured instruction for a past day; browser opens the exception and records the outcome.
        body={'kind':'structured','client_id':'audit-'+uuid.uuid4().hex,'structured':{'type':'farrier','entries':[{'horse_id':h['id'],'values':{'date':D(-4),'activity':'Full set'}}]}}
        # use existing audited API helper; real structured API, no synthetic dailies rows
        from test_journeys import structured
        r=structured(TR,'farrier',[{'horse_id':h['id'],'values':{'date':D(-4),'activity':'Full set'}}]);assert r.status_code==200,r.text
        await go(p,'/dailies?date='+D(-4))
        await p.get_by_test_id('dailies-attention-row').click(timeout=15000)
        await p.get_by_test_id('attention-cat-work-farriery-toggle').click()
        link=p.get_by_test_id('attention-cat-work-farriery').get_by_text(h['name'],exact=True)
        await link.wait_for(timeout=15000);await p.screenshot(path=str(OUT/'new-attention-expanded.png'))
        await link.click();await p.wait_for_url('**/dailies/c/services?*',timeout=15000)
        assert 'op=' in p.url
        await p.screenshot(path=str(OUT/'new-attention-deeplink.png'))
        await go(p,'/dailies?date='+D(-3))
        if await p.get_by_test_id('dailies-attention-row').count():
            await p.get_by_test_id('dailies-attention-row').click()
            assert not await p.get_by_text(h['name'],exact=True).count()
        record('Historical attention item deep links to exact operation and not next day',True)
    except Exception as e:
        record('Historical attention item deep links to exact operation and not next day',False,repr(e)[:800]);await p.screenshot(path=str(OUT/'new-attention-failure.png'))
    finally:await c.close()

async def history(b):
    h=horse();c,p=await context(b,TR)
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id']);await post(p,'farrier',h,'Full set')
        x=DB.operations.find_one({'horse_ids':h['id'],'category':'farriery'});assert x
        docs=[]
        for i in range(365):
            d=D(-(i*3+1));o=copy.deepcopy(x);o.pop('_id',None)
            o.update(id='history_'+uuid.uuid4().hex,title=f'AUDIT history {i:03d}',occurred_date=d,day_keys=[d],updated_at=d+'T12:00:00+00:00',reported_at=d+'T12:00:00+00:00')
            docs.append(o)
        DB.operations.insert_many(docs)
        start=time.monotonic();await go(p,'/horses/'+h['id']);await p.get_by_test_id('horse-detail').wait_for(timeout=20000)
        print('HISTORY_PROFILE_SECONDS',round(time.monotonic()-start,2))
        await p.get_by_test_id('horse-section-care').click()
        btn=p.get_by_test_id('horse-load-earlier');await btn.wait_for(timeout=15000)
        await p.screenshot(path=str(OUT/'long-history-initial.png'))
        await btn.click()
        await p.get_by_text('AUDIT history 364',exact=False).first.wait_for(timeout=20000)
        await p.screenshot(path=str(OUT/'long-history-earliest.png'))
        record('365 records over three years: earlier record reached via real mobile UI',True)
    except Exception as e:record('365 records over three years: earlier record reached via real mobile UI',False,repr(e)[:800]);await p.screenshot(path=str(OUT/'long-history-failure.png'))
    finally:await c.close()

async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch(headless=True)
        await lifecycle(b);await attention(b);await history(b);await b.close()
    print('NEW_BROWSER',sum(r['pass'] for r in RESULT),'/',len(RESULT),'passed')
    return 0 if all(r['pass'] for r in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
