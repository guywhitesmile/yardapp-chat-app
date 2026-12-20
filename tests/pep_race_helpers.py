# Shared snippet for Peptizole race-date UI tests (exec'd inside browser_automation scripts). Routes /api to isolated :8002.
import re, json, urllib.request
ISO = "http://localhost:8002"
PREVIEW = "https://yardapp-stage--0wdaf3x7.preview.emergentagent.com"
WORK = "ab40e4e0-b5f6-434e-9132-514fe52aaa78"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
SENT = []
CFG = {"post_delay": 0}


async def _route(route):
    req = route.request
    url = ISO + "/api/" + req.url.split("/api/", 1)[1]
    hdr = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "authorization")}
    try:
        if req.method == "POST" and "/structured" in url:
            SENT.append(req.post_data)
            import asyncio as _a
            await _a.sleep(CFG.get("post_delay", 0))
        resp = await route.fetch(url=url, headers=hdr)
        await route.fulfill(response=resp)
    except Exception as e:
        await route.abort()


async def setup(page):
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.route(re.compile(r".*/api/.*"), _route)


async def open_pep(page):
    await page.goto(f"{PREVIEW}/chat/{WORK}", wait_until="domcontentloaded")
    await page.wait_for_selector('[data-testid="structured-bar"]', timeout=20000)
    await page.click('[data-testid="structured-bar"]')
    await page.click('[data-testid="structured-type-peptizole"]')
    await page.wait_for_selector('[data-testid="structured-horse-input"]')


async def horse(page, name):
    await page.fill('[data-testid="structured-horse-input"]', name)
    await page.wait_for_timeout(250)
    await page.locator('[data-testid^="structured-horse-option-"]').first.click()
    await page.wait_for_selector('[data-testid="structured-horse-selected"]')


async def pick_date(page, testid, y, m, d):
    await page.click(f'[data-testid="{testid}"]')
    cal = page.locator(f'[data-testid="{testid}-calendar"]')
    await cal.wait_for()
    for _ in range(40):
        cap = (await cal.locator('[role="presentation"][id]').first.text_content()).strip()
        mn, yr = cap.split()
        cur = int(yr) * 12 + MONTHS.index(mn)
        tgt = y * 12 + m - 1
        if cur == tgt:
            break
        await cal.get_by_role("button", name="Go to next month" if tgt > cur else "Go to previous month").click()
        await page.wait_for_timeout(60)
    await cal.locator('button[name="day"]:not(.day-outside)', has_text=re.compile(rf"^{d}$")).first.click()
    await page.wait_for_timeout(150)


async def txt(page, tid):
    loc = page.locator(f'[data-testid="{tid}"]')
    return (await loc.text_content()).strip() if await loc.count() else None


def api(path):
    return json.load(urllib.request.urlopen(ISO + path))
