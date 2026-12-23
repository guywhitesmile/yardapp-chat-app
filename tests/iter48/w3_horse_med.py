# iter48 W3: horse record medication sections (TEST horses + Minella Machine) + accounts after withdrawal + Dailies no archived course
import asyncio, json, sys
from playwright.async_api import async_playwright
from lib import ctx_for, goto, SHOTS
H = json.load(open("/tmp/iter48_horses.json"))
MM = "69602a27-d1a3-47ae-a7a2-44901924435d"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, "admin")
        for nm, hid in (("alpha", H["TEST_Iter48 Alpha"]), ("bravo", H["TEST_Iter48 Bravo"]), ("minella", MM)):
            await goto(pg, f"/horses/{hid}?s=medication", 4000)
            t = await pg.evaluate("document.body.innerText")
            print(f"=== {nm}:", t[:900].replace("\n", " | "))
            await pg.screenshot(path=f"{SHOTS}/w3_{nm}.jpg", quality=40)
        await goto(pg, "/accounts/day", 4000)
        await pg.click('[data-testid="acct-toggle-treatments"]'); await pg.wait_for_timeout(800)
        t = await pg.evaluate("document.body.innerText"); i = t.find("Treatments")
        print("ACCOUNTS after withdraw:", t[i:i + 400].replace("\n", " | "))
        await b.close()
asyncio.run(main())
