"""PWA cold offline navigation with actual service worker; authentication adapter only, isolated fictional data."""
import asyncio, time, sys, uuid
from playwright.async_api import async_playwright
from independent_browser import DB, OUT, RESULT, TR, horse, go, choose, pick, fill, record
async def main():
    h=horse();ch=DB.channels.find_one({'name':'Work'})['id'];prefix='AUDIT cold '+uuid.uuid4().hex[:8]
    async with async_playwright() as pw:
        b=await pw.chromium.launch(headless=True)
        c=await b.new_context(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True,locale='en-IE',timezone_id='Europe/Dublin',service_workers='allow')
        async def route(r):await r.continue_(headers={**r.request.headers,'X-Audit-User':TR})
        await c.route('http://localhost:8030/**',route)
        p=await c.new_page()
        try:
            t=time.monotonic();await go(p,'/chat/'+ch);await p.get_by_test_id('composer-input').wait_for(timeout=20000)
            print('COLD_FIRST_CHAT_SECONDS',round(time.monotonic()-t,3))
            await p.wait_for_function("navigator.serviceWorker.controller !== null",timeout=30000)
            await p.wait_for_function("async () => !!(await caches.match('/'))",timeout=30000)
            await p.wait_for_timeout(1500)
            await c.set_offline(True)
            for msg in [prefix+' first',prefix+' second']:
                await p.get_by_test_id('composer-input').fill(msg);await p.get_by_test_id('composer-send-btn').click()
                await p.get_by_text(msg,exact=True).first.wait_for(timeout=10000)
            await choose(p,'temperatures');await pick(p,h);await fill(p,'temperatures',38.1);await p.get_by_test_id('structured-post').click();await p.get_by_test_id('structured-sheet').wait_for(state='hidden')
            await p.close();p=await c.new_page()
            t=time.monotonic();await p.goto('http://localhost:3010/chat/'+ch,wait_until='domcontentloaded',timeout=20000)
            await p.get_by_test_id('composer-input').wait_for(timeout=20000)
            print('COLD_OFFLINE_CHAT_SECONDS',round(time.monotonic()-t,3))
            await p.screenshot(path=str(OUT/'cold-offline-reopen.png'))
            for msg in [prefix+' first',prefix+' second']:await p.get_by_text(msg,exact=True).first.wait_for(timeout=12000)
            record('Cached PWA opens from closed tab with signal off, pending texts visible',True)
            await c.set_offline(False)
            for _ in range(60):
                if DB.messages.count_documents({'text':{'$in':[prefix+' first',prefix+' second']}})==2 and DB.structured_entries.count_documents({'horse_id':h['id'],'status':'saved'})==1:break
                await p.wait_for_timeout(1000)
            docs=list(DB.messages.find({'text':{'$in':[prefix+' first',prefix+' second']}}).sort('created_at',1))
            assert [x['text'] for x in docs]==[prefix+' first',prefix+' second'],docs
            assert DB.structured_entries.count_documents({'horse_id':h['id'],'status':'saved'})==1
            record('Cold offline reopen: queued mixed text and structured entries persisted exactly once in order',True)
        except Exception as e:
            record('Cold offline PWA recovery',False,repr(e)[:800])
            if not p.is_closed():await p.screenshot(path=str(OUT/'cold-offline-failure.png'))
        finally:await c.close();await b.close()
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
