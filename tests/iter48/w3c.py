import asyncio, json
from playwright.async_api import async_playwright
from lib import ctx_for, goto, SHOTS
H = json.load(open("/tmp/iter48_horses.json"))
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); c, pg = await ctx_for(b, "admin")
        await goto(pg, f"/horses/{H['TEST_Iter48 Charlie']}?s=medication", 4000)
        print((await pg.evaluate("document.body.innerText"))[:700].replace("\n", " | "))
        await pg.get_by_text("each day").first.click(); await pg.wait_for_timeout(600)
        print((await pg.evaluate("document.body.innerText"))[:900].replace("\n", " | "))
        await pg.screenshot(path=f"{SHOTS}/w3_charlie.jpg", quality=40)
        await b.close()
asyncio.run(main())
