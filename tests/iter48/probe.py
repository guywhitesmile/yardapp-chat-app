import asyncio, sys, time
from playwright.async_api import async_playwright
from lib import ctx_for, FE, WORK, SHOTS
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, sys.argv[1])
        pg.on("response", lambda r: print("RESP", r.status, r.url[-80:]) if "/api/" in r.url and r.status>=400 else None)
        t0=time.time(); await pg.goto(FE + sys.argv[2], wait_until="load")
        for i in range(30):
            await pg.wait_for_timeout(1000)
            t = await pg.evaluate("document.body.innerText")
            if "Loading" not in t[:200] and len(t)>50: break
        print("secs", round(time.time()-t0,1), pg.url); print(t[:600])
        await pg.screenshot(path=f"{SHOTS}/probe.jpg", quality=40)
        await b.close()
asyncio.run(main())
