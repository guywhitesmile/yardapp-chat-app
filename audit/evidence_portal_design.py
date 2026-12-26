"""Busy-day portal design review (fictional yardapp_audit data only). Seeds a realistic busy day, then captures every professional
portal at 360/390/430 px (and 820 px tablet), collapsed and expanded. `python evidence_portal_design.py before|after`.
Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

from playwright.async_api import async_playwright
from independent_browser import DB, TR, req, day, context, go

STAGE = sys.argv[1] if len(sys.argv) > 1 else "after"
OUT = Path(__file__).parent / "design-review-2026-12-26" / STAGE
OUT.mkdir(parents=True, exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
WORK = DB.channels.find_one({"name": "Work"})["id"]
LONG = ("Scope after second work. Owner asked for full bloods panel too; check left fore heat again and "
        "compare with last month's readings before deciding on treatment.")


def post(kind, entries):
    return req(TR, f"/api/channels/{WORK}/structured", method="post", json={"client_id": f"AUDIT_design_{uuid.uuid4().hex}", "type": kind, "entries": entries})


def seed():
    t = day()
    D = lambda n: (date.fromisoformat(t) + timedelta(days=n)).isoformat()  # noqa: E731
    names = ["Champagne Classic Supreme", "Minella Lantern", "Ballyhigh", "Coral Sunset", "Native Speaker", "The Store Boy", "Birdie Or Bust",
             "Matin Midi Et Soir", "Quart D'espoir", "Stoneyford Lady", "Workahead", "Raglan Road", "Rockonliam", "Senior Chief", "Le Coq Hardi"]
    hs = [req(ADMIN, "/api/horses", method="post", json={"name": f"{n} {i // len(names) + 1}" if i >= len(names) else n, "barn_id": "AB"[i % 2]}) for i, n in enumerate(names * 3)]
    procs = ["Bloods", "Stomach scope", "X-ray", "Vaccination", "Bloods", "Scope", "Injection", "Tracheal wash"]
    post("vet_board", [{"horse_id": h["id"], "note": LONG if i % 4 == 0 else None, "values": {"procedure": procs[i % len(procs)], "status": "Requested", "date": t}} for i, h in enumerate(hs[:24])])
    post("vet_board", [{"horse_id": hs[0]["id"], "values": {"procedure": "X-ray", "status": "Requested", "date": t}}])  # two procedures, one horse
    post("farrier", [{"horse_id": h["id"], "note": "Watch the left hind clench" if i % 5 == 0 else None, "values": {"activity": ["Front shoes", "Full set", "Trim", "Remove shoes"][i % 4], "status": "Requested", "date": t}} for i, h in enumerate(hs[5:30])])
    post("clipping", [{"horse_id": h["id"], "values": {"status": "Needs clipping", "clip": ["Full", "Trace", "Hunter", "Blanket"][i % 4], "date": t}} for i, h in enumerate(hs[10:32])])
    post("chiropractor", [{"horse_id": h["id"], "note": "Stiff through the back after racing" if i % 2 else None, "values": {"status": "Requested", "date": t}} for i, h in enumerate(hs[:8])])
    post("physio", [{"horse_id": h["id"], "note": LONG if i == 0 else None, "values": {"status": "Requested", "date": t}} for i, h in enumerate(hs[8:16])])
    post("peptizole", [{"horse_id": h["id"], "start_date": D(-(i % 3)), "last_date": D(2 - (i % 3) * 1 if i % 3 != 2 else 0)} for i, h in enumerate(hs[:24])])
    post("antepsin", [{"horse_id": h["id"], "start_date": D(-(i % 3)), "last_date": D(0 if i % 3 == 2 else 3)} for i, h in enumerate(hs[20:38])])
    post("antibiotics", [{"horse_id": h["id"], "product": "Doxivet", "start_date": D(-(i % 2)), "last_date": D(2)} for i, h in enumerate(hs[38:45])])
    # some work done, some results pending, so mixed states show
    for kind, u, n in (("vet", "audit_visiting_vet", 6), ("farrier", "audit_farrier", 8), ("clipping", "audit_clipper", 5), ("chiropractor", "audit_chiropractor", 3), ("physio", "audit_physio", 3)):
        rows = req(u, f"/api/portal/{kind}?date={t}")["rows"]
        for i, r in enumerate(rows[:n]):
            body = {"date": t, "row_id": r["row_id"], "done": True, "notes": "AUDIT done neatly", "result": "Clear — no abnormality seen" if r.get("result_required") or kind in ("chiropractor", "physio") else None}
            if kind == "vet" and i % 3 == 0:
                body = {"date": t, "row_id": r["row_id"], "done": True, "stage": "pending", "notes": "Samples sent to the lab"}
            req(u, f"/api/portal/{kind}/done", method="post", json=body)
    for dest, hh in (("AUDIT Fethard Equine Clinic", hs[:3]), ("AUDIT Fethard Equine Clinic", hs[3:5]), ("AUDIT Goffs Sales Paddocks, Kildare", hs[5:9])):
        req("audit_driver", "/api/portal/transport/custom", method="post", json={"client_id": f"AUDIT_design_{uuid.uuid4().hex}", "date": t, "destination": dest, "horse_ids": [h["id"] for h in hh]})
    return t


PORTALS = [("vet", "audit_visiting_vet"), ("farrier", "audit_farrier"), ("clipping", "audit_clipper"), ("chiropractor", "audit_chiropractor"), ("physio", "audit_physio"), ("transport", "audit_driver")]


async def shoot(b, kind, user):
    c, p = await context(b, user)
    await go(p, "/"); await p.wait_for_timeout(5000)
    for w in (360, 390, 430, 820):
        await p.set_viewport_size({"width": w, "height": 900}); await p.wait_for_timeout(300)
        await p.screenshot(path=str(OUT / f"{kind}-{w}.png"), full_page=w == 390)
    await p.set_viewport_size({"width": 390, "height": 900})
    if kind == "vet":
        await p.get_by_test_id("vet-tab-treatments").click(); await p.wait_for_timeout(2500)
        await p.screenshot(path=str(OUT / "vet-treatments-390.png"), full_page=True)
        t = p.locator("[data-testid^=vet-med-toggle-]").first
        if await t.count():
            await t.click(); await p.wait_for_timeout(300)
            await p.screenshot(path=str(OUT / "vet-treatments-expanded-390.png"), full_page=True)
            for w in (360, 390, 430):
                await p.set_viewport_size({"width": w, "height": 900}); await p.screenshot(path=str(OUT / f"vet-treatments-level2-{w}.png"))
            await p.set_viewport_size({"width": 390, "height": 900})
            await p.locator("[data-testid^=med-phase-][aria-expanded=false]").first.click(); await p.wait_for_timeout(300)
            for w in (360, 390, 430):
                await p.set_viewport_size({"width": w, "height": 900}); await p.screenshot(path=str(OUT / f"vet-treatments-level3-{w}.png"))
            await p.set_viewport_size({"width": 390, "height": 900})
            await p.screenshot(path=str(OUT / "vet-treatments-level3-full-390.png"), full_page=True)
        for w in (360, 430):
            await p.set_viewport_size({"width": w, "height": 900}); await p.screenshot(path=str(OUT / f"vet-treatments-{w}.png"))
    else:
        tg = p.locator("[data-testid$=-toggle][aria-expanded=false], [data-testid^=trip-toggle-][aria-expanded=false]").first
        if await tg.count():
            await tg.click(); await p.wait_for_timeout(300)
            await p.screenshot(path=str(OUT / f"{kind}-expanded-390.png"), full_page=True)
    await c.close()


async def main():
    if STAGE == "before" or not DB.messages.find_one({"client_id": {"$regex": "^AUDIT_design_"}}):
        seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for kind, user in PORTALS:
            await shoot(b, kind, user)
        await b.close()
    print("saved", len(list(OUT.glob("*.png"))), "screenshots to", OUT)
if __name__ == "__main__":
    asyncio.run(main())
