"""Horse profile Veterinary / Horse Services / Treatments & Medication: one dropdown card per procedure, service or medication,
listing every time it happened (date, result) — the same records as before, laid out like the Dailies. Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import D, structured
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, post

OUT = Path(__file__).parent / "evidence-horse-record-cards"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


def s(kind, h, v):
    r = json_ok(structured(TRAINER, kind, [{"horse_id": h["id"], "values": v}]))
    assert all(e["status"] == "saved" for e in r["structured"]["entries"]), r


async def cards(p, sec):
    await p.get_by_test_id(f"horse-view-{sec}").wait_for(timeout=20000); await p.wait_for_timeout(1500)
    return {t.split("\n")[0]: t.replace("\n", " | ") for t in await p.locator("[data-testid^=rec-card-][data-testid$=-toggle]").all_inner_texts()}


async def main():
    h = new_horse()
    s("vet_board", h, {"procedure": "Scope", "status": "Requested", "date": D(-30)})
    s("vet_board", h, {"procedure": "Scope", "status": "Requested", "date": D(-3)})
    s("vet_board", h, {"procedure": "Bloods", "status": "Requested", "date": D(-8)})
    s("stomach_scope", h, {"mode": "Record result", "result": "Ulcers reported", "sq": "2", "date": D(-4)})
    post("farrier", h, {"activity": "Full set"}); post("clipping", h, {"clip": "Trace"})
    s("clipping", h, {"clip": "Full", "status": "Clipped", "date": D(-40)})
    s("other_medication", h, {"product": "Peptizole", "start": D(-20), "last": D(-12)})
    s("other_medication", h, {"product": "Antepsin", "start": D(-1), "last": D(5)})
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TRAINER)
        for w in (390, 820):
            await p.set_viewport_size({"width": w, "height": 900})
            await go(p, f"/horses/{h['id']}?s=veterinary"); v = await cards(p, "veterinary")
            check(f"{w}px vet: Scope card holds both scopes", "Scope" in v and "2 records" in v["Scope"], str(v))
            check(f"{w}px vet: Bloods + Stomach scope cards", "Bloods" in v and "Stomach scope" in v)
            await p.get_by_test_id("rec-card-stomach-scope-toggle").click(); await p.wait_for_timeout(300)
            body = await p.get_by_test_id("rec-card-stomach-scope-body").inner_text()
            check(f"{w}px vet: scope result shown inside", "Ulcers reported" in body, body.replace("\n", " | ")[:160])
            check(f"{w}px vet: no loose 'From the chats' list", await p.get_by_text("From the chats", exact=True).count() == 0)
            await p.screenshot(path=str(OUT / f"vet-{w}.png"))
            await go(p, f"/horses/{h['id']}?s=care"); v = await cards(p, "care")
            check(f"{w}px services: Farrier + Clipping cards", "Farrier" in v and "Clipping" in v and "2 records" in v["Clipping"], str(v))
            await p.get_by_test_id("rec-card-clipping-toggle").click(); await p.wait_for_timeout(300)
            await p.screenshot(path=str(OUT / f"services-{w}.png"))
            await go(p, f"/horses/{h['id']}?s=medication"); v = await cards(p, "medication")
            names = list(v)
            check(f"{w}px meds: one card each, running first", names[:2] == ["Antepsin", "Peptizole"] and "Running" in v["Antepsin"], str(v))
            await p.get_by_test_id("rec-card-peptizole-toggle").click(); await p.wait_for_timeout(300)
            check(f"{w}px meds: Peptizole dates inside", await p.get_by_test_id("rec-card-peptizole-body").count() == 1)
            await p.get_by_test_id("rec-card-antepsin-toggle").click(); await p.wait_for_timeout(300)
            ex = p.locator("[data-testid^=course-expand-]")
            labels = await ex.all_inner_texts()
            check(f"{w}px meds: dose day lists start closed, named 'Dose <start> to <last>'", await p.locator("[data-testid^=course-day-]").count() == 0
                  and any(l.startswith("Dose ") and " to " in l for l in labels), str(labels))
            if await ex.count():
                await ex.first.click(); await p.wait_for_timeout(300)
                check(f"{w}px meds: dose list opens", await p.locator("[data-testid^=course-log-]").count() == 1 and await ex.first.get_attribute("aria-expanded") == "true")
            await p.screenshot(path=str(OUT / f"meds-{w}.png"))
            sw = await p.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
            check(f"{w}px no sideways scroll", sw)
        await c.close(); await b.close()
    print(f"HORSE RECORD CARD CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
