"""Optional screenshots for an independent test run (GitHub Actions). The app is served locally on the runner and pointed at
the isolated fictional test database; pages are opened as a read-only viewer account (Henry's trainer view).

  python scripts/ci_screenshots.py --base http://localhost:3000 --out RESULT_DIR --dates 2026-07-01,2026-07-02
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fictional_dev_test as fdt  # noqa: E402
from core import db, uid, real_now_iso  # noqa: E402

GROUPS = ["vet_treatments", "services", "monitoring", "exercise_feeding", "racing_movements", "other"]


async def viewer():
    """Read-only screenshot account: added after processing, so it takes no part in the test."""
    fdt.safe()
    em = (os.environ.get("PREVIEW_AUTO_LOGIN_EMAIL") or "").strip().lower()
    if not em:
        sys.exit("screenshots need PREVIEW_AUTO_LOGIN_EMAIL")
    u = {"user_id": "dev-viewer-henry", "id": "dev-viewer-henry", "email": em, "name": "Screenshot viewer (Henry view)", "role": "trainer", "active": True,
         "roster": False, "barn_ids": [], "note": "read-only screenshot account; not part of the dataset", "created_at": real_now_iso()}
    await db.users.update_one({"user_id": u["user_id"]}, {"$set": u}, upsert=True)
    async for c in db.channels.find({"confidential": {"$ne": True}}, {"_id": 0, "id": 1}):
        await db.memberships.update_one({"channel_id": c["id"], "user_id": u["user_id"]},
                                        {"$setOnInsert": {"id": uid(), "channel_id": c["id"], "user_id": u["user_id"]}}, upsert=True)


async def shots(a):
    from playwright.async_api import async_playwright
    await viewer()
    out = os.path.join(a.out, "screenshots")
    os.makedirs(out, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        page = await b.new_page(viewport={"width": 390, "height": 844})
        await page.goto(a.base + "/")
        await page.evaluate("() => sessionStorage.setItem('ya_view_env', 'fictional')")

        async def shot(path, name):
            try:
                await page.goto(a.base + path)
                await page.wait_for_timeout(3000)
                await page.screenshot(path=os.path.join(out, f"{name}.jpeg"), quality=60, full_page=True, type="jpeg")
                print("ok", name, flush=True)
            except Exception as e:
                print("screenshot failed", name, e, flush=True)
        for d in a.dates.split(","):
            await shot(f"/dailies?date={d}", f"henry_dailies_{d}")
            for g in GROUPS:
                await shot(f"/dailies/c/{g}?date={d}", f"dailies_{g}_{d}")
            await shot(f"/dailies/accounts?date={d}", f"accounts_daily_{d}")
        await shot("/dailies/attention", "needs_attention")
        await shot("/horses", "horses")
        links = await page.eval_on_selector_all("a[href^='/horses/']", "els => [...new Set(els.map(e => e.getAttribute('href')))]")
        for l in links:
            await shot(l, "horse_profile_" + l.rsplit("/", 1)[-1])
        await shot("/accounts", "accounts_queue")
        await b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dates", required=True)
    asyncio.run(shots(ap.parse_args()))
