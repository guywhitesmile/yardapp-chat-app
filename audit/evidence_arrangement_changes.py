"""Henry's Dailies "Changes to arrangements": vet reschedules yesterday's Bloods today to the 31st, farrier cancels today's job.
No card is created for today; the banner says who changed what and where it moved to. Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import D, structured
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, PORTALS, rows
from test_independent_post_corrections import post, outcome

OUT = Path(__file__).parent / "evidence-arrangement-changes"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    hv, hf = new_horse(), new_horse()
    structured(TRAINER, "vet_board", [{"horse_id": hv["id"], "values": {"procedure": "Bloods", "status": "Requested", "date": D(-1)}}])
    rv, = [r for r in json_ok(__import__("test_journeys").call("audit_visiting_vet", "GET", f"/api/portal/vet?date={D(0)}"))["rows"] if hv["id"] in r["horse_ids"]]
    json_ok(outcome(rv["op_id"], user="audit_visiting_vet", action="reschedule", new_date=D(4), reason="Vet away"))
    post("farrier", hf, {"activity": "Full set"}); (rf,) = rows("farrier", "audit_farrier", hf["id"])
    json_ok(outcome(rf["op_id"], user="audit_farrier", action="cancel", reason="Lame, not shoeing"))
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TRAINER)
        for w in (360, 390):
            await p.set_viewport_size({"width": w, "height": 860})
            for sec, h, want in (("veterinary", hv, "Rescheduled to"), ("services", hf, "Cancelled by farrier")):
                await go(p, f"/dailies/c/{sec}"); await p.wait_for_timeout(4000)
                ban = p.get_by_test_id("arrangement-changes")
                if await ban.count() and await p.get_by_test_id("arrangement-changes-row").get_attribute("aria-expanded") == "false":
                    await p.get_by_test_id("arrangement-changes-row").click(); await p.wait_for_timeout(300)  # banner opens via its toggle
                bt = await ban.inner_text() if await ban.count() else ""
                check(f"{w}px {sec}: banner tells {want}", h["name"] in bt and want in bt and ("by vet" in bt if sec == "veterinary" else True), bt.replace("\n", " | ")[:220])
                await p.evaluate("() => document.querySelectorAll('[data-testid$=-card] > button[aria-expanded=false], [data-testid^=vet-daily-] > button[aria-expanded=false]').forEach((b) => b.click())")
                await p.wait_for_timeout(500)
                cards = await p.locator("[data-testid^=vet-daily-], [data-testid$=-card]").all_inner_texts()
                check(f"{w}px {sec}: no work card for it today", not any(h["name"] in t for t in cards))
                await p.screenshot(path=str(OUT / f"{sec}-{w}.png"))
            await go(p, "/dailies"); await p.wait_for_timeout(4000)
            hc = p.get_by_test_id("dailies-changes-count")
            n = int(await hc.inner_text()) if await hc.count() else 0
            check(f"{w}px home: changes count shown", n >= 2, str(n))
            await p.get_by_test_id("dailies-changes-row").click(); await p.wait_for_timeout(300)
            vis = [await p.get_by_test_id(f"dailies-changes-cat-{k}").count() for k in ("veterinary", "services")]
            check(f"{w}px home: vet + services listed", vis == [1, 1])
            await p.screenshot(path=str(OUT / f"home-{w}.png"))
            if w == 390:
                await p.get_by_test_id("dailies-changes-cat-veterinary").click(); await p.wait_for_timeout(3000)
                check("home link opens veterinary banner", "/dailies/c/veterinary" in p.url and await p.get_by_test_id("arrangement-changes").count() == 1)
        await go(p, f"/dailies/c/veterinary?date={D(4)}"); await p.wait_for_timeout(4000)
        await p.evaluate("() => document.querySelectorAll('[data-testid^=vet-daily-] > button[aria-expanded=false]').forEach((b) => b.click())"); await p.wait_for_timeout(500)
        check("new day: the Bloods is planned there", hv["name"] in await p.locator("body").inner_text())
        await p.screenshot(path=str(OUT / "veterinary-new-day-390.png"))
        await c.close(); await b.close()
    print(f"ARRANGEMENT CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
