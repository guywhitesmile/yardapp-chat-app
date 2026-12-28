
import asyncio
from playwright.async_api import async_playwright
from independent_browser import context,go,TR,STAFF,reveal
from test_independent_arrangements import CASES
from test_independent_post_corrections import D,future_rows
from test_independent_portal_matrix import new_horse,json_ok,PORTALS
from test_journeys import structured
async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for form,values in CASES:
            h=new_horse();kind,u,_=PORTALS[form];sec='veterinary' if kind=='vet' else 'services'
            json_ok(structured(TR,form,[{'horse_id':h['id'],'values':{**values,'date':D(-1)}}]))
            r,=future_rows(kind,u,h,D(0));tid=kind+'-'+r['row_id']
            c,p=await context(b,u);await go(p,'/')
            await reveal(p,tid+'-menu');await p.get_by_test_id(tid+'-menu').click()
            await p.get_by_test_id(tid+'-opt-reschedule').click()
            await p.get_by_test_id('outcome-date').fill(D(4));await p.get_by_test_id('outcome-reason').fill('AUDIT actual supplier move')
            async with p.expect_response(lambda x:'/portal/outcome/' in x.url and x.request.method=='POST') as ev:await p.get_by_test_id('outcome-save').click()
            assert (await ev.value).status==200
            await c.close()
            for user in (TR,STAFF):
                c,p=await context(b,user)
                for d in (D(-1),D(0),D(4)):
                    await go(p,f'/dailies/c/{sec}?date={d}')
                    await p.wait_for_timeout(2500)
                    ban=p.get_by_test_id('arrangement-changes')
                    if d!=D(4):
                        await ban.wait_for()
                        if await ban.get_by_test_id('arrangement-changes-row').get_attribute('aria-expanded')=='false':await ban.get_by_test_id('arrangement-changes-row').click()
                        assert h['name'] in await ban.inner_text()
                    await p.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false]').forEach(b=>b.click())")
                    cards=await p.locator('[data-testid^=vet-daily-], [data-testid$=-card]').all_inner_texts()
                    assert any(h['name'] in x for x in cards)==(d==D(4)),(form,user,d,cards)
                await c.close()
            print('PASS rendered supplier move original/change/new date',form,flush=True)
        await b.close()
asyncio.run(main())
