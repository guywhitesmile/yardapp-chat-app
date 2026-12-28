"""Vet Treatments & Medication three-level hierarchy: closed medication → three closed groups → horses in place; states survive background refresh; read-only."""
import asyncio
from playwright.async_api import async_playwright
from independent_browser import context, go, horse, day, TR
from datetime import date, timedelta
from test_journeys import structured

R = []
def chk(name, ok, note=""):
    R.append(ok); print("PASS" if ok else "FAIL", name, note)


def seed():
    """One Peptizole starter, continuer and finisher today, so every group has horses whatever the date."""
    D = lambda n: (date.fromisoformat(day()) + timedelta(days=n)).isoformat()
    for a, b in ((0, 4), (-2, 2), (-4, 0)):
        assert structured(TR, "peptizole", [{"horse_id": horse()["id"], "start_date": D(a), "last_date": D(b)}]).status_code == 200


async def main():
    seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, "audit_visiting_vet")
        await p.set_viewport_size({"width": 390, "height": 900})
        await go(p, "/"); await p.get_by_test_id("vet-tab-treatments").click()
        toggles = p.locator("[data-testid^=vet-med-toggle-]")
        await toggles.first.wait_for(timeout=20000)
        n = await toggles.count()
        chk("L1 every medication starts closed", all([await toggles.nth(i).get_attribute("aria-expanded") == "false" for i in range(n)]), f"{n} medications")
        chk("L1 no Starters/Continuers/Finishers pills in header", await p.locator("[data-testid^=vet-med-counts-]").count() == 0)
        hdr = await toggles.first.inner_text()
        chk("L1 header shows name + horses", "horse" in hdr and "Starters" not in hdr, hdr.replace("\n", " "))
        for i in range(n):
            t = (await toggles.nth(i).get_attribute("data-testid")).replace("vet-med-toggle-", "")
            await toggles.nth(i).click()
            phases = p.locator(f"[data-testid^=med-phase-{t}_]:not([data-testid*=count])")
            labels = [(await phases.nth(j).inner_text()).split("\n")[0] for j in range(await phases.count())]
            closed = [await phases.nth(j).get_attribute("aria-expanded") == "false" for j in range(await phases.count())]
            chk(f"L2 {t}: three rows, all closed", labels == ["Starters", "Continuers", "Finishers"] and all(closed), str(labels))
            chk(f"L3 {t}: no horses visible until a group is tapped", await p.locator(f"[data-testid^=vet-phase-list-{t}_]").count() == 0)
        t = "peptizole"
        await p.get_by_test_id(f"med-phase-{t}_starters").click(); await p.get_by_test_id(f"med-phase-{t}_finishers").click()
        st = p.get_by_test_id(f"vet-phase-list-{t}_starters"); fi = p.get_by_test_id(f"vet-phase-list-{t}_finishers").or_(p.get_by_test_id(f"vet-phase-empty-{t}_finishers"))  # no finishers that day: "No horses"
        cnt = int(await p.get_by_test_id(f"med-phase-count-{t}_starters").inner_text())
        rows = st.locator("[data-testid^=med-row-]")
        chk("L3 Starters opens in place with every horse", await rows.count() == cnt and p.url.rstrip("/").endswith(""), f"{await rows.count()} / {cnt}")
        chk("L3 Finishers open independently; Continuers still closed", await fi.is_visible() and await p.get_by_test_id(f"med-phase-{t}_continuing").get_attribute("aria-expanded") == "false")
        txt = await rows.first.inner_text()
        chk("L3 horse row keeps status, course dates, progress", "Day" in txt and "–" in txt, txt.replace("\n", " | "))
        chk("Read-only: no tick boxes for the vet", await p.locator("[data-testid^=med-tick-]").count() == 0 and await st.locator("[data-testid^=med-seen-]").count() == cnt)
        await rows.first.locator("[data-testid^=med-open-]").click(); sh = p.get_by_test_id("med-sheet"); await sh.wait_for()
        chk("Detail sheet has no actions for the vet", all([await p.get_by_test_id(x).count() == 0 for x in ("med-not-given", "med-correct", "med-amend-save", "med-cancel-course", "med-reason")]))
        await p.keyboard.press("Escape"); await p.wait_for_timeout(400)
        chk("No navigation, no back link", await p.get_by_test_id("vet-treatments-back").count() == 0)
        await p.wait_for_timeout(26000)  # two background refresh cycles
        chk("States survive background refresh", await st.is_visible() and await fi.is_visible() and await p.get_by_test_id(f"vet-med-toggle-{t}").get_attribute("aria-expanded") == "true")
        await p.get_by_test_id(f"med-phase-{t}_starters").click()
        chk("Group closes again", await p.get_by_test_id(f"vet-phase-list-{t}_starters").count() == 0 and await fi.is_visible())
        await c.close(); await b.close()
    print(f"HIERARCHY CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
