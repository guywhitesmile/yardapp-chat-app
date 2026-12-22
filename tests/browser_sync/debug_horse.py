# debug: what the horse page and accounts page show for a horse
import asyncio, sys
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright
from sync_lib import ctx_for, goto, DB

async def main():
    h = DB.horses.find_one({"name": sys.argv[1]})
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, "demo_trainer")
        await goto(pg, f"/horses/{h['id']}")
        await pg.wait_for_timeout(3000)
        t = await pg.evaluate("document.body.innerText")
        print(t[:1500])
        await goto(pg, "/accounts/day")
        for l in await pg.locator('[data-testid^="acct-toggle-"]').all():
            await l.click()
        await pg.wait_for_timeout(500)
        t = await pg.evaluate("document.body.innerText")
        i = t.find(sys.argv[1]); print("ACCOUNTS has horse at", i, t[max(0, i-300):i+300])
        await b.close()
asyncio.run(main())
