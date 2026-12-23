"""Current structured bottom-sheet offline test; only fictional isolated database."""
import asyncio, json, time, sys
from playwright.async_api import async_playwright
from independent_browser import DB, OUT, TR, context, horse, go, choose, pick, fill, req, day, note, record, RESULT
async def main():
    h=horse()
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        c,p=await context(b,TR)
        try:
            channel=DB.channels.find_one({'name':'Work'})['id']
            await go(p,'/chat/'+channel);await p.get_by_test_id('structured-bar').wait_for(timeout=15000)
            await p.wait_for_timeout(2000)
            await c.set_offline(True)
            await choose(p,'temperatures')
            await pick(p,h);await fill(p,'temperatures',38.1)
            await p.get_by_test_id('structured-post').click()
            await p.get_by_test_id('structured-sheet').wait_for(state='hidden',timeout=15000)
            record('Structured form first opened offline with roster cached by normal app opening',True)
            assert not DB.structured_entries.find_one({'horse_id':h['id']})
            await c.set_offline(False)
            for i in range(60):
                if DB.structured_entries.count_documents({'horse_id':h['id'],'status':'saved'})==1: break
                await p.wait_for_timeout(1000)
            n=DB.structured_entries.count_documents({'horse_id':h['id'],'status':'saved'})
            assert n==1,n
            await p.wait_for_timeout(2000)
            assert DB.structured_entries.count_documents({'horse_id':h['id'],'status':'saved'})==1
            record('Offline structured entry eventually saved once after reconnect',True)
        except Exception as e:
            record('Current offline structured workflow',False,repr(e)[:800])
            await p.screenshot(path=str(OUT/'offline-structured.png'))
        finally:await c.close();await b.close()
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
