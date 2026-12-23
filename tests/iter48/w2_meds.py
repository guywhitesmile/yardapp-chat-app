# iter48 W2: Antepsin/Peptizole courses via bottom sheet -> confirm from Dailies (2 tubes / 1 tube) -> Henry live -> Accounts prices
import asyncio, json, time, sys
sys.path.insert(0, "/app/tests/iter48")
from playwright.async_api import async_playwright
from lib import DB, WORK, SHOTS, ctx_for, goto, wait_text
from w1_vet import open_type, pick_horse

H = json.load(open("/tmp/iter48_horses.json"))
A, Bv = H["TEST_Iter48 Alpha"], H["TEST_Iter48 Bravo"]


async def pick_date(page, btn, iso):
    await page.click(f'[data-testid="{btn}"]'); await page.wait_for_timeout(300)
    cal = page.locator(f'[data-testid="{btn}-calendar"]')
    day = str(int(iso[-2:]))
    await cal.locator('button[name="day"]:not(.day-outside)').filter(has_text=day).locator(f'text="{day}"').first.click()
    await page.wait_for_timeout(200)


async def course(page, key, hid, name, last, pep=False):
    ms = await open_type(page, key, key[:5])
    await pick_horse(page, hid, name)
    if pep:
        await page.click('[data-testid="pep-mode-custom"]'); await page.wait_for_timeout(200)
    await pick_date(page, "structured-last-date", last)
    hint = await page.locator('[data-testid="structured-missing-hint"]').all_inner_texts()
    await page.screenshot(path=f"{SHOTS}/w2_sheet_{key}.jpg", quality=40)
    async with page.expect_response(lambda r: "/structured" in r.url and r.request.method == "POST", timeout=20000) as ri:
        await page.click('[data-testid="structured-post"]')
    r = await ri.value
    print(key, "sheet ms", ms, "hint", hint, "post", r.status)


async def row_for(page, name, group):
    loc = page.locator('[data-testid^="med-row-"]', has_text=name).first
    if not await loc.count():
        g = page.locator(f'[data-testid^="med-phase-{group}_"]')
        if await g.count():
            await g.first.click(); await page.wait_for_timeout(1500)
    loc = page.locator('[data-testid^="med-row-"]', has_text=name).first
    await loc.wait_for(timeout=15000)
    return (await loc.get_attribute("data-testid"))[len("med-row-"):]


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ac, poster = await ctx_for(b, "admin")
        hc, henry = await ctx_for(b, "trainer")
        sc, staff = await ctx_for(b, "staff_a")
        await goto(poster, f"/chat/{WORK}")
        today = poster and DB.config.find_one({"key": "__none__"}) or None
        if "skip" not in sys.argv:
          await course(poster, "antepsin", A, "TEST_Iter48 Alpha", "2026-12-24")
          await course(poster, "peptizole", Bv, "TEST_Iter48 Bravo", "2026-12-24", pep=True)
        for n, hid in (("A", A), ("B", Bv)):
            for i in DB.treatment_instructions.find({"horse_id": hid}, {"_id": 0, "id": 1, "product": 1, "start_date": 1, "end_date": 1, "status": 1}):
                print("instruction", n, i)
        await asyncio.gather(goto(henry, "/dailies/c/treatments", 3500), goto(staff, "/dailies/c/treatments", 3500))
        await staff.screenshot(path=f"{SHOTS}/w2_staff_treat.jpg", quality=40)
        ra = await row_for(staff, "TEST_Iter48 Alpha", "antepsin")
        await row_for(henry, "TEST_Iter48 Alpha", "antepsin")
        print("antepsin row", ra, await staff.inner_text(f'[data-testid="med-status-{ra}"]'))
        await staff.click(f'[data-testid="med-tubes-{ra}"]'); await staff.wait_for_timeout(200)
        print("tubes now", await staff.inner_text(f'[data-testid="med-tubes-{ra}"]'))
        before = await henry.inner_text(f'[data-testid="med-status-{ra}"]')
        t0 = time.time()
        await staff.click(f'[data-testid="med-tick-{ra}"]')
        while time.time() - t0 < 60:
            now = await henry.inner_text(f'[data-testid="med-status-{ra}"]')
            if now != before: break
            await asyncio.sleep(0.4)
        print("HENRY antepsin status change after", round(time.time() - t0, 1), "s:", before, "->", now)
        print("staff status:", await staff.inner_text(f'[data-testid="med-status-{ra}"]'))
        await staff.screenshot(path=f"{SHOTS}/w2_staff_after.jpg", quality=40)
        # peptizole 1 tube
        await goto(staff, "/dailies/c/treatments", 3000)
        print("TOTAL Count on staff treatments page:", (await staff.evaluate("document.body.innerText"))[:300].replace("\n"," | "))
        rb = await row_for(staff, "TEST_Iter48 Bravo", "peptizole")
        print("pep row", rb, await staff.inner_text(f'[data-testid="med-status-{rb}"]'))
        await staff.click(f'[data-testid="med-tick-{rb}"]'); await staff.wait_for_timeout(2500)
        print("pep status after:", await staff.inner_text(f'[data-testid="med-status-{rb}"]'))
        for adm in DB.administrations.find({"horse_id": {"$in": [A, Bv]}}, {"_id": 0, "id": 1, "horse_id": 1, "product": 1, "tubes": 1, "quantity": 1, "status": 1}):
            print("adm", adm)
        acc = await ac.new_page()
        await goto(acc, "/accounts/day", 4000)
        await acc.click('[data-testid="acct-toggle-treatments"]'); await acc.wait_for_timeout(800)
        t = await acc.evaluate("document.body.innerText")
        i = t.find("Treatments")
        print("ACCOUNTS:", repr(t[i: i + 700]))
        print("DAY TOTAL", await acc.inner_text('[data-testid="acct-day-total"]'))
        await acc.screenshot(path=f"{SHOTS}/w2_accounts.jpg", quality=40)
        await b.close()

asyncio.run(main())
