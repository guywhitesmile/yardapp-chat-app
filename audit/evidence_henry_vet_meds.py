"""Henry's Veterinary Dailies uses the vet portal's procedure cards; his Treatments & Medication cards are closed dropdowns with a horse count.
Busy fictional day (yardapp_audit only)."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import TR, context, go
from evidence_portal_design import seed

OUT = Path(__file__).parent / "evidence-henry-vet-meds"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TR)
        for w in (360, 390):
            await p.set_viewport_size({"width": w, "height": 860})
            await go(p, "/dailies/c/veterinary"); await p.wait_for_timeout(4000)
            cards = p.locator("[data-testid^=vet-daily-]")
            titles = [t.split("\n")[0] for t in await cards.locator("button[aria-expanded]").all_inner_texts()]
            check(f"{w}px veterinary: one card per procedure", len(titles) >= 4 and "Bloods" in titles and all(await cards.locator("button[aria-expanded]").evaluate_all("bs => bs.map(b => b.getAttribute('aria-expanded'))")) , str(titles))
            await p.screenshot(path=str(OUT / f"henry-veterinary-closed-{w}.png"))
            bl = p.get_by_test_id("vet-daily-bloods")
            await bl.locator("button[aria-expanded]").first.click(); await p.wait_for_timeout(300)
            rows = bl.locator("[data-testid^=vet-daily-bloods-row-]")
            check(f"{w}px veterinary: Bloods opens to its horses", await rows.count() >= 1, str(await rows.count()))
            await p.screenshot(path=str(OUT / f"henry-veterinary-bloods-{w}.png"), full_page=True)
            await go(p, "/dailies/c/treatments"); await p.wait_for_timeout(4000)
            tg = p.get_by_test_id("vet-med-toggle-peptizole")
            check(f"{w}px treatments: medication card closed, header shows horse count", await tg.get_attribute("aria-expanded") == "false" and "horse" in await p.get_by_test_id("vet-med-total-peptizole").inner_text(), await tg.inner_text())
            await p.screenshot(path=str(OUT / f"henry-treatments-closed-{w}.png"))
            await tg.click(); await p.wait_for_timeout(300)
            check(f"{w}px treatments: opens to Starters / Continuers / Finishers", await p.get_by_test_id("med-phase-peptizole_starters").is_visible() and await p.get_by_test_id("med-phase-peptizole_finishers").is_visible())
            await p.screenshot(path=str(OUT / f"henry-treatments-open-{w}.png"))
            await p.get_by_test_id("med-phase-peptizole_starters").click(); await p.wait_for_timeout(2500)
            check(f"{w}px treatments: Starters still opens Henry's tick list", "/dailies/c/treatments/peptizole_starters" in p.url and await p.locator("[data-testid^=med-tick-]").count() > 0)
        await c.close(); await b.close()
    print(f"HENRY VET/MEDS CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
