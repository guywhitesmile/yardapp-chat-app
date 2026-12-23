# iter48 W1: Vet Board Bloods requested (bottom sheet, Henry) -> vet portal result+complete -> Henry & staff Dailies live
import asyncio, json, time, sys
sys.path.insert(0, "/app/tests/iter48")
from playwright.async_api import async_playwright
from lib import FE, DB, WORK, SHOTS, ctx_for, goto, wait_text, has

H = json.load(open("/tmp/iter48_horses.json"))
NM = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("TEST_") else "TEST_Iter48 Alpha"
A = H[NM]
RES = "TEST_result_" + NM.split()[-1]


async def open_type(page, key, search):
    t0 = time.time()
    await page.click('[data-testid="structured-bar"]')
    await page.wait_for_selector('[data-testid="structured-type-search"]', timeout=5000)
    await page.fill('[data-testid="structured-type-search"]', search)
    await page.click(f'[data-testid="structured-type-{key}"]')
    await page.wait_for_selector('[data-testid="structured-sheet"]', timeout=5000)
    return round((time.time() - t0) * 1000)


async def pick_horse(page, hid, name):
    await page.fill('[data-testid="structured-horse-input"]', name)
    t0 = time.time()
    await page.click(f'[data-testid="structured-horse-option-{hid}"]', timeout=8000)
    return round((time.time() - t0) * 1000)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        hc, henry = await ctx_for(b, "trainer")
        sc, staff = await ctx_for(b, "staff_a")
        vc, vet = await ctx_for(b, "vet")
        ac, poster = await ctx_for(b, "admin")
        await asyncio.gather(goto(henry, "/dailies/c/veterinary"), goto(staff, "/dailies/c/veterinary"), goto(vet, "/portal/vet"), goto(poster, f"/chat/{WORK}"))
        print("henry dailies url", henry.url, "staff", staff.url, "vet", vet.url)
        await vet.screenshot(path=f"{SHOTS}/w1_vet_before.jpg", quality=40)
        ms = await open_type(poster, "vet_board", "Vet")
        print("sheet open ms (incl. picker)", ms)
        print("horse pick ms", await pick_horse(poster, A, NM))
        await poster.click('[data-testid="structured-opt-procedure-bloods"]')
        await poster.click('[data-testid="structured-opt-status-requested"]')
        await poster.screenshot(path=f"{SHOTS}/w1_sheet.jpg", quality=40)
        t0 = time.time()
        await poster.click('[data-testid="structured-post"]')
        r = await asyncio.gather(wait_text(vet, NM, t0), wait_text(henry, NM, t0), wait_text(staff, NM, t0))
        print("REQUEST visible: vet", r[0], "henry", r[1], "staff", r[2])
        job = DB.vet_jobs.find_one({"horse_ids": A}, {"_id": 0}) or DB.vet_jobs.find_one({"horse_id": A}, {"_id": 0})
        print("vet_job", json.dumps(job, default=str)[:400] if job else None)
        row = vet.locator('[data-testid^="vet-row-"]', has_text=NM).first
        rid = (await row.get_attribute("data-testid"))[len("vet-row-"):]
        print("row id", rid)
        await vet.fill(f'[data-testid="vet-{rid}-result-input"]', RES)
        await vet.wait_for_timeout(300)
        t1 = time.time()
        await vet.click(f'[data-testid="vet-tick-{rid}"]')
        r2 = await asyncio.gather(wait_text(henry, "result: " + RES, t1), wait_text(staff, "result: " + RES, t1))
        print("DONE+RESULT visible: henry", r2[0], "staff", r2[1])
        await henry.screenshot(path=f"{SHOTS}/w1_henry_done.jpg", quality=40)
        await staff.screenshot(path=f"{SHOTS}/w1_staff_done.jpg", quality=40)
        await vet.screenshot(path=f"{SHOTS}/w1_vet_done.jpg", quality=40)
        # horse record veterinary
        await goto(henry, f"/horses/{A}?s=veterinary", 3500)
        txt = await henry.evaluate("document.body.innerText")
        print("horse record count 'Bloods':", txt.count("Bloods"), "TEST_result:", txt.count(RES))
        await henry.screenshot(path=f"{SHOTS}/w1_horse_vet.jpg", quality=40)
        # accounts
        acc = await ac.new_page()
        await goto(acc, "/accounts/day", 4000)
        await acc.click('[data-testid="acct-toggle-veterinary"]'); await acc.wait_for_timeout(800)
        t = await acc.evaluate("document.body.innerText")
        i = t.find(NM)
        print("accounts has alpha:", i >= 0, repr(t[max(0, i - 200): i + 300]) if i >= 0 else "")
        await acc.screenshot(path=f"{SHOTS}/w1_accounts.jpg", quality=40)
        await b.close()

if __name__ == "__main__":
    asyncio.run(main())
