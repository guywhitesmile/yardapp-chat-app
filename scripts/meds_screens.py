"""Screenshots of the Chats -> Dailies -> Horse profile medication journey, taken against the isolated test backend (:8002) only."""
import asyncio
import os
import re
import sys

from playwright.async_api import async_playwright

APP = open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0]
OUT = "/app/memory/screens"
HORSE = sys.argv[1] if len(sys.argv) > 1 else ""


async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)

        async def iso(route):
            u = re.sub(r"^https://[^/]+/api/", "http://localhost:8002/api/", route.request.url)
            h = {k: v for k, v in route.request.headers.items() if k.lower() not in ("host", "authorization")}
            try:
                await route.fulfill(response=await route.fetch(url=u, headers=h))
            except Exception:
                await route.abort()
        await pg.route(re.compile(r".*/api/.*"), iso)
        await pg.goto(f"{APP}/dailies")
        await pg.wait_for_timeout(5000)
        await pg.screenshot(path=f"{OUT}/1_dailies.png")
        await pg.get_by_test_id("diary-cat-treatments").click()
        await pg.wait_for_timeout(3000)
        await pg.screenshot(path=f"{OUT}/2_treatments_medication.png")
        await pg.screenshot(path=f"{OUT}/3_treatments_medication_full.png", full_page=True)
        await pg.get_by_test_id("med-phase-peptizole_starters").click()
        await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f"{OUT}/3b_peptizole_starters.png")
        await pg.locator('[data-testid^="med-tick-"]').first.click()
        await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f"{OUT}/3c_peptizole_starters_ticked.png")
        await pg.locator('[data-testid^="med-open-"]').first.click()
        await pg.wait_for_timeout(900)
        await pg.screenshot(path=f"{OUT}/4_row_sheet.png")
        await pg.keyboard.press("Escape")
        await pg.get_by_test_id("diary-prev-day").click()
        await pg.wait_for_timeout(2500)
        await pg.screenshot(path=f"{OUT}/5_yesterday.png")
        for _ in range(4):
            await pg.get_by_test_id("diary-next-day").click()
            await pg.wait_for_timeout(400)
        await pg.wait_for_timeout(2500)
        await pg.screenshot(path=f"{OUT}/6_future_day.png")
        if HORSE:
            await pg.goto(f"{APP}/horses/{HORSE}?s=medication")
            await pg.wait_for_timeout(4000)
            el = pg.locator('[data-testid^="course-log-"]').first
            await el.scroll_into_view_if_needed()
            await pg.wait_for_timeout(500)
            await pg.screenshot(path=f"{OUT}/7_horse_profile_course.png")
        await b.close()
    print("saved to", OUT, sorted(os.listdir(OUT)))


asyncio.run(main())
