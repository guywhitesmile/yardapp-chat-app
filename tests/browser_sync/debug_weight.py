# debug: driver weight entry for the latest Thurles horse
import asyncio, sys
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright
from sync_lib import ctx_for, goto, call, today

async def main():
    tr = [t for t in call("audit_driver", "GET", f"/api/portal/transport?date={today()}").json()["trips"] if t["racecourse"] == "Thurles"]
    for t in tr:
        print(t["id"], [(h["name"], h["went"], h.get("weight_kg")) for h in t["horses"]])
    h = [x for x in tr[0]["horses"] if x.get("weight_kg") is None][-1]
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, "audit_driver")
        pg.on("request", lambda r: print("REQ", r.method, r.url[-60:]) if r.method == "POST" else None)
        await goto(pg, "/")
        sel = f'[data-testid="trip-weight-{h["id"]}"]'
        print("count", await pg.locator(sel).count())
        await pg.fill(sel, "487")
        await pg.press(sel, "Enter")
        await pg.wait_for_timeout(2000)
        print("value", await pg.input_value(sel), "toasts", await pg.evaluate("[...document.querySelectorAll('[data-sonner-toast]')].map(t=>t.innerText)"))
        await b.close()
asyncio.run(main())
