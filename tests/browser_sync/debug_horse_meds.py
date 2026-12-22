# Debug: what the horse page shows for the Peptizole horse after a fresh load (A6)
import asyncio, sys, json
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright
from sync_lib import DB, call, ctx_for, goto, SHOTS, today

H = sys.argv[1]


async def main():
    h = DB.horses.find_one({"name": H}, {"_id": 0, "id": 1})
    d = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
    print("API keys:", list(d.keys())[:30])
    print("API mentions Siobh:", "Siobh" in json.dumps(d), "| tubes:", "2 tubes" in json.dumps(d))
    acc = call("demo_trainer", "GET", f"/api/accounts/day?date={today()}").json()
    for s in acc["sections"]:
        for x in json.dumps(s).split("adm:")[1:2]:
            pass
    print("acct rows for horse:", [j for s in acc["sections"] for j in s.get("jobs", []) + s.get("items", []) if H in json.dumps(j)][:3])
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, "demo_trainer")
        await goto(pg, f"/horses/{h['id']}")
        await pg.wait_for_timeout(2000)
        body = await pg.evaluate("document.body.innerText")
        print("PAGE Siobh:", "Siobh" in body, "| 2 tubes:", "2 tubes" in body)
        print(body[:1800])
        tids = await pg.evaluate("[...document.querySelectorAll('[data-testid]')].map(e=>e.dataset.testid).filter(t=>/med|treat|course|recent|tab/.test(t)).slice(0,40)")
        print(tids)
        for t in ("horse-section-medication", "horse-full-history"):
            loc = pg.locator(f'[data-testid^="{t}"]').first
            await loc.click(); await pg.wait_for_timeout(1200)
            body = await pg.evaluate("document.body.innerText")
            i = body.find("Siobh")
            print(f"after click {t}: Siobh={i >= 0} tubes={'2 tubes' in body} ::", body[max(0, i - 300):i + 200].replace("\n", " | ") if i >= 0 else body[:600].replace("\n", " | "))
            await pg.go_back(); await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f"{SHOTS}/horse_meds.png")
        await b.close()

asyncio.run(main())
