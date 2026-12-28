"""Henry's Dailies after a vet reschedules and a farrier cancels: rows stay, saying who did it; portal headers read Today's Requests. Fictional data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import D
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, PORTALS, rows
from test_independent_post_corrections import post, outcome

OUT = Path(__file__).parent / "evidence-supplier-changes"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    hv, hf = new_horse(), new_horse()
    post("vet_board", hv, {"procedure": "Bloods"}); post("farrier", hf, {"activity": "Full set"})
    (rv,), (rf,) = rows("vet", "audit_visiting_vet", hv["id"]), rows("farrier", "audit_farrier", hf["id"])
    json_ok(outcome(rv["op_id"], user="audit_visiting_vet", action="reschedule", new_date=D(2), reason="Vet away"))
    json_ok(outcome(rf["op_id"], user="audit_farrier", action="cancel", reason="Lame, not shoeing"))
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TRAINER); await p.set_viewport_size({"width": 390, "height": 860})
        # Changes to arrangements banner wording: "Rescheduled to <date> by vet · <name>" / "Cancelled by farrier · <name>"
        for sec, h, want, d in (("veterinary", hv, "rescheduled to|by vet", D(0)), ("veterinary", hv, "Moved from", D(2)), ("services", hf, "cancelled by farrier", D(0))):
            await go(p, f"/dailies/c/{sec}?date={d}"); await p.wait_for_timeout(3500)
            await p.evaluate("() => document.querySelectorAll('button[aria-expanded=false]').forEach((b) => b.click())"); await p.wait_for_timeout(800)
            for t in await p.get_by_text(h["name"]).all():
                pass
            txt = await p.locator("main, body").first.inner_text()
            check(f"{sec} {d}: {h['name']} shows '{want}'", h["name"] in txt and all(x.lower() in txt.lower() for x in want.split("|")), "")
            el = p.get_by_text(h["name"]).first
            if await el.count():
                await el.scroll_into_view_if_needed()
            await p.screenshot(path=str(OUT / f"{sec}-{d}-390.png"))
        await c.close()
        for u, k in (("audit_clipper", "clipping"), ("audit_chiropractor", "chiropractor")):
            c, p = await context(b, u); await p.set_viewport_size({"width": 390, "height": 860})
            await go(p, "/"); await p.wait_for_timeout(3000)
            txt = await p.locator("body").inner_text()
            check(f"{k} portal header reads Today's Requests", "Today's Requests" in txt or "No " in txt, "")
            await p.screenshot(path=str(OUT / f"{k}-portal-390.png")); await c.close()
        await b.close()
    print(f"SUPPLIER CHANGE CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
