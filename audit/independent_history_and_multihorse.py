"""New structured amount / multi-horse integrity and three-year rendered history checks."""
import asyncio,sys,uuid,copy,re
from datetime import date,timedelta
from playwright.async_api import async_playwright
from independent_browser import DB,OUT,RESULT,TR,context,horse,go,choose,pick,post,req,day,record
from independent_screen_to_screen import check
async def feed(b):
    h1,h2=horse(),horse();c,p=await context(b,TR)
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id']);await choose(p,'oats_left');await pick(p,h1)
        await p.get_by_test_id('leavers-amount-other').click();await p.get_by_test_id('oats-amount-other').fill('1.5 scoops')
        await p.get_by_test_id('structured-temperature-input').fill('38.1')
        await p.get_by_test_id('structured-add-note').click();await p.get_by_test_id('structured-note-input').fill('audit first horse only')
        await p.get_by_test_id('structured-add-another').click();await pick(p,h2)
        assert not await p.get_by_test_id('structured-note-input').is_visible()
        assert await p.get_by_test_id('structured-temperature-input').input_value()==''
        await p.get_by_test_id('leavers-amount-3').click()
        await p.get_by_test_id('structured-entry-edit-0').click()
        await check('Custom quantity is visible and editable after reopening entry',p,lambda:p.get_by_test_id('oats-amount-other').wait_for(state='visible',timeout=3000))
        if await p.get_by_test_id('oats-amount-other').is_visible():
            assert await p.get_by_test_id('oats-amount-other').input_value()=='1.5 scoops'
        async with p.expect_response(lambda r:'/structured' in r.url and r.request.method=='POST') as ev: await p.get_by_test_id('structured-post').click()
        r=await ev.value;assert r.status==200,await r.text();m=await r.json()
        rows=list(DB.structured_entries.find({'message_id':m['id']}));rs={x['horse_id']:x['values'] for x in rows}
        assert rs[h1['id']]['amount_left']=='1.5 scoops' and rs[h1['id']]['temperature_c']==38.1 and rs[h1['id']]['note']=='audit first horse only'
        assert rs[h2['id']]['amount_left']=='3' and not rs[h2['id']].get('temperature_c') and not rs[h2['id']].get('note')
        record('Two horses preserve different scoop values, temperature and notes',True)
    except Exception as e: record('Multi-horse custom amount',False,repr(e)[:800]);await p.screenshot(path=str(OUT/'multihorse-feed.png'))
    finally:await c.close()
async def history(b):
    h=horse();c,p=await context(b,TR)
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id']);await post(p,'bandages',h,'Poultice')
        seed=DB.structured_entries.find_one({'horse_id':h['id'],'type':'bandages'});assert seed
        docs=[]
        for i in range(1,1096):
            row=copy.deepcopy(seed);row.pop('_id',None)
            d=(date.fromisoformat(day())-timedelta(days=i)).isoformat() if i==1 else (date.fromisoformat(base)-timedelta(days=i)).isoformat()
            if i==1: base=day()
            mid='historic-audit-'+uuid.uuid4().hex;row.update(id=mid+':0',message_id=mid,reported_at=d+'T12:00:00+00:00')
            row['values']={**row['values'],'start':d,'note':f'Historical poultice {i:04d}'};docs.append(row)
        DB.structured_entries.insert_many(docs)
        await go(p,'/horses/'+h['id']);await p.get_by_test_id('horse-detail').wait_for(timeout=20000)
        await p.get_by_test_id('horse-section-health').click()
        v=p.get_by_test_id('horse-view-health')
        await v.wait_for(timeout=15000)
                for t in await v.locator('button[data-testid^=rec-card-][aria-expanded=false]').all(): await t.click()
        await v.get_by_text('Historical poultice 1095',exact=False).wait_for(timeout=20000)
        n=await v.locator('[data-testid^="rec-struct-"]').count();assert n>=1096,n
        record('Three-year horse history: 1096 individual bandage records accessible including oldest',True)
        await p.screenshot(path=str(OUT/'long-history.png'))
    except Exception as e:record('Three-year horse history rendering',False,repr(e)[:800])
    finally:await c.close()
async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch();await feed(b);await history(b);await b.close()
    print('HISTORY / MULTIHORSE CHECKS',sum(x['pass'] for x in RESULT),'/',len(RESULT));return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
