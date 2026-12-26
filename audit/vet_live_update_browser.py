"""Vet Treatments updates by itself when yard staff record a dose; Accounts shows owners with no Yardman wording. Fictional audit data only."""
import asyncio
import time

from playwright.async_api import async_playwright
from independent_browser import DB, FE, TR, req, day
from test_journeys import structured
from evidence_portals_owners import H, obs, ctx, OUT


async def main():
    t = day()
    h = H("AUDIT Live Update Horse")
    obs(h, "AUDIT Registered Owner", t)
    assert structured(TR, "peptizole", [{"horse_id": h["id"], "start_date": t, "last_date": t[:8] + "28"}]).status_code == 200
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await ctx(b, "audit_visiting_vet", 390)
        await p.goto(FE + f"/?date={t}"); await p.get_by_test_id("vet-tab-treatments").click()
        await p.get_by_test_id("vet-med-toggle-peptizole").click()  # medication cards start closed
        await p.get_by_test_id("med-phase-peptizole_starters").click()
        row = p.locator("[data-testid^=med-row-]", has_text=h["name"]).first
        await row.wait_for(timeout=20000)
        assert await row.locator("[data-testid^=med-tick-]").count() == 0, "vet must not see a tick box"
        before = await row.inner_text()
        m = next(r for s in req(TR, f"/api/meds/day?date={t}")["sections"] for r in s["rows"] if r["horse"]["id"] == h["id"])
        start = time.time()
        req("demo_staff_a", "/api/meds/confirm", method="post", json={"client_id": f"AUDIT_live_{int(start)}", "instruction_id": m["instruction_id"], "date": t, "status": "given", "tubes": 1})
        for _ in range(60):
            if await row.inner_text() != before:
                break
            await p.wait_for_timeout(500)
        took = round(time.time() - start, 1)
        print("VET_VIEW_UPDATED_SECONDS", took, "|", (await row.inner_text()).replace("\n", " "))
        assert took < 25 and await row.inner_text() != before
        await p.screenshot(path=str(OUT / "vet-treatments-live-update-390.png"))
        await c.close()
        c, p = await ctx(b, TR, 390)
        await p.goto(FE + f"/accounts/day?date={t}"); await p.get_by_test_id("accounts-day").wait_for(timeout=20000)
        for k in ("treatments", "racing_transport"):
            await p.get_by_test_id(f"acct-toggle-{k}").click()
        txt = await p.get_by_test_id("accounts-day").inner_text()
        assert "Yardman" not in txt, txt[:800]  # owner names now sit in each row's detail sheet (covered by evidence_accounts_redesign.py)
        print("ACCOUNTS_NO_YARDMAN ok")
        await p.screenshot(path=str(OUT / "accounts-owner-simplified-390.png"), full_page=True)
        await c.close(); await b.close()
    print("PASS")


asyncio.run(main())
