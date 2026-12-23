# iter48 W7: performance timings (admin, 390px) + render screenshots 390/1920 for Chats, Dailies, horse record, Accounts, Vet portal
import asyncio, json, time, sys
sys.path.insert(0, "/app/tests/iter48")
from playwright.async_api import async_playwright
from lib import FE, DB, WORK, SHOTS, ctx_for, goto

H = json.load(open("/tmp/iter48_horses.json"))
MM = "69602a27-d1a3-47ae-a7a2-44901924435d"


async def ms_until(pg, fn, limit=20):
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            if await pg.evaluate(fn):
                return round((time.time() - t0) * 1000)
        except Exception:
            pass
        await asyncio.sleep(0.03)
    return None


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, "admin")
        await goto(pg, "/", 5000)  # warm caches
        for i in range(2):
            t0 = time.time(); await pg.reload(wait_until="commit")
            print(f"chat list after reload #{i + 1}:", await ms_until(pg, "!!document.querySelector('[data-testid^=\"chat-row-\"]')"), "ms (from commit)", "| total from reload", round((time.time() - t0) * 1000))
            await pg.wait_for_timeout(2000)
        t0 = time.time()
        await pg.locator('[data-testid^="chat-row-work"]').first.click()
        print("open Work chat -> composer+messages:", await ms_until(pg, "!!document.querySelector('[data-testid=\"composer-input\"]') && document.querySelectorAll('[data-testid^=\"message-\"]').length > 3"), "ms")
        await pg.wait_for_timeout(1500)
        await pg.fill('[data-testid="composer-input"]', "TEST_iter48 echo")
        t0 = time.time(); await pg.click('[data-testid="composer-send-btn"]')
        print("local echo:", await ms_until(pg, "document.body.innerText.includes('TEST_iter48 echo')"), "ms")
        await pg.wait_for_timeout(1500)
        t0 = time.time(); await pg.click('[data-testid="structured-bar"]')
        print("structured picker open:", await ms_until(pg, "!!document.querySelector('[data-testid=\"structured-type-search\"]')"), "ms")
        await pg.fill('[data-testid="structured-type-search"]', "Vet")
        t0 = time.time(); await pg.click('[data-testid="structured-type-vet_board"]')
        print("bottom sheet open after category tap:", await ms_until(pg, "!!document.querySelector('[data-testid=\"structured-sheet\"]')"), "ms")
        await pg.click('[data-testid="structured-sheet-close"]'); await pg.wait_for_timeout(300)
        await goto(pg, "/horses", 3000)
        await pg.fill('[data-testid="horse-search-input"]', "")
        t0 = time.time(); await pg.type('[data-testid="horse-search-input"]', "Minella Mach", delay=20)
        print("horse search (type 12 chars @20ms + filter):", await ms_until(pg, "document.body.innerText.includes('Minella Machine') && !document.body.innerText.includes('Maxminelli')"), "ms after typing", "| total", round((time.time() - t0) * 1000))
        await b.close()
        # renders
        b = await p.chromium.launch()
        for mobile, tag in ((True, "390"), (False, "1920")):
            c, pg = await ctx_for(b, "admin", mobile=mobile)
            for name, path in (("chats", "/"), ("chat", f"/chat/{WORK}"), ("dailies", "/dailies"), ("horse", f"/horses/{MM}?s=medication"), ("accounts", "/accounts/day")):
                await goto(pg, path, 3500)
                ov = await pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
                await pg.screenshot(path=f"{SHOTS}/r_{tag}_{name}.jpg", quality=40)
                print(tag, name, "horizontal overflow:", ov)
            vc, vp = await ctx_for(b, "vet", mobile=mobile)
            await goto(vp, "/portal/vet", 4000)
            print(tag, "vet portal overflow:", await vp.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"), "| rows", await vp.locator('[data-testid^="vet-row-"]').count())
            await vp.screenshot(path=f"{SHOTS}/r_{tag}_vet.jpg", quality=40)
            await vp.click('[data-testid="vet-tab-treatments"]') if await vp.locator('[data-testid="vet-tab-treatments"]').count() else None
            await vp.wait_for_timeout(1500)
            t = await vp.evaluate("document.body.innerText")
            print(tag, "vet treatments tab: archived-minella course?", "11 Dec" in t or "11/12" in t, "| Minella present", "Minella Machine" in t)
            await vp.screenshot(path=f"{SHOTS}/r_{tag}_vet_treat.jpg", quality=40)
        await b.close()

asyncio.run(main())
