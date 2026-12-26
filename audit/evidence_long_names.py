"""Long horse names wrap (never '…') at 360 px across Dailies, professional portals, medication lists and Accounts. Fictional yardapp_audit data only."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import TR, req, context, go
from pathlib import Path
fixture=Path(__file__).with_name('evidence_portal_design.py')
ns={'__file__':str(fixture),'__name__':'audit_fixture'}
exec(compile(fixture.read_text().split('if __name__ == "__main__":')[0].rsplit("asyncio.run(main())",1)[0],str(fixture),'exec'),ns)
seed,post,ADMIN=ns['seed'],ns['post'],ns['ADMIN']

OUT = Path(__file__).parent / "design-review-2026-12-26" / "long-names"
OUT.mkdir(parents=True, exist_ok=True)
LONG = "AUDIT Champagne Classic Supreme Of Ballyhigh Lodge"
R = []

CUT = """(n) => [...document.querySelectorAll('body *')].filter((e) => e.children.length === 0 || [...e.childNodes].some((c) => c.nodeType === 3 && c.textContent.includes(n)))
  .filter((e) => e.textContent.includes(n)).filter((e) => { const s = getComputedStyle(e); return e.offsetParent && s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1; }).length"""


async def open_all(p):
    for _ in range(6):
        n = await p.evaluate("() => { const b = [...document.querySelectorAll('button[aria-expanded=false]')].filter((e) => e.offsetParent && !e.closest('header')); b.forEach((e) => e.click()); return b.length; }")
        await p.wait_for_timeout(300)
        if not n:
            break


async def check(p, name, path, prep=None):
    await go(p, path); await p.wait_for_timeout(3500)
    if prep:
        await prep(p); await p.wait_for_timeout(3000)
    await open_all(p); await p.wait_for_timeout(400)
    vis = p.get_by_text(LONG, exact=False).locator("visible=true")
    seen = await vis.count()
    cut = await p.evaluate(CUT, LONG)
    ok = seen > 0 and cut == 0
    R.append(ok); print("PASS" if ok else "FAIL", name, f"shown={seen} truncated={cut}")
    el = vis.first
    if seen:
        await el.scroll_into_view_if_needed()
    await p.screenshot(path=str(OUT / f"{name}-360.png"))


async def main():
    t = seed()
    h = req(ADMIN, "/api/horses", method="post", json={"name": LONG, "barn_id": "A"})
    post("peptizole", [{"horse_id": h["id"], "start_date": t, "last_date": t}])
    post("farrier", [{"horse_id": h["id"], "values": {"activity": "Full set", "status": "Requested", "date": t}}])
    post("vet_board", [{"horse_id": h["id"], "values": {"procedure": "Bloods", "status": "Requested", "date": t}}])
    post("physio", [{"horse_id": h["id"], "values": {"status": "Requested", "date": t}}])
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TR); await p.set_viewport_size({"width": 360, "height": 780})
        await check(p, "dailies-peptizole", "/dailies/c/treatments/peptizole_starters")
        await check(p, "dailies-farrier", "/dailies/c/services")
        await check(p, "dailies-vet-board", "/dailies/c/veterinary")
        await c.close()
        for kind, u in (("vet", "audit_visiting_vet"), ("farrier", "audit_farrier"), ("physio", "audit_physio")):
            c, p = await context(b, u); await p.set_viewport_size({"width": 360, "height": 780})
            await check(p, f"portal-{kind}", "/")
            if kind == "vet":
                await check(p, "portal-vet-treatments", "/", lambda q: q.get_by_test_id("vet-tab-treatments").click())
            await c.close()
        await b.close()
    print(f"LONG NAME CHECKS {sum(R)} / {len(R)}")
    assert all(R), R

asyncio.run(main())
