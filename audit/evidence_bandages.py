"""Bandages / Poultices: no date, status or frequency asked; the chat shows the horse name with type · where · when underneath; Dailies shows it today. Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import DB, TR, context, go, choose, pick, chip, day, open_all

OUT = Path(__file__).parent / "evidence-bandages"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    h = DB.horses.find_one({"active": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1})
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TR); await p.set_viewport_size({"width": 390, "height": 860})
        await go(p, "/chat/" + DB.channels.find_one({"name": "Work"})["id"])
        await choose(p, "bandages"); await pick(p, h)
        sheet = p.get_by_test_id("structured-sheet")
        await chip(p, "type", "Poultice"); await chip(p, "location", "N/F"); await chip(p, "when", "In stable")
        txt = await sheet.inner_text()
        check("form asks no date, status or frequency", not any(x in txt for x in ("Start date", "Last day", "Status", "Frequency", "Add details")), txt.replace("\n", " | ")[:300])
        await p.screenshot(path=str(OUT / "bandage-form-390.png"))
        await p.get_by_test_id("structured-post").click(); await p.wait_for_timeout(2500)
        bub = p.get_by_test_id("msg-structured").last
        bt = await bub.inner_text()
        lines = [x for x in bt.split("\n") if x.strip()]
        check("chat: horse name, then type · where · when only", lines == ["Bandages / Poultices", h["name"], "Poultice · N/F · In stable"], bt.replace("\n", " | "))
        await bub.scroll_into_view_if_needed(); await p.screenshot(path=str(OUT / "bandage-chat-390.png"))
        e = DB.structured_entries.find_one({"horse_id": h["id"], "type": "bandages"}, {"_id": 0, "values": 1}, sort=[("reported_at", -1)])
        check("saved for today as an instruction", e["values"].get("start") == day() and e["values"].get("status") == "Instruction", str(e["values"]))
        await go(p, "/dailies/c/monitoring"); await p.wait_for_timeout(3500); await open_all(p)
        card = p.get_by_test_id("bandages-card")
        await p.get_by_text("Bandages / Poultices", exact=True).click(); await p.wait_for_timeout(400)
        check("Dailies shows it today", h["name"] in await card.inner_text())
        await card.scroll_into_view_if_needed(); await p.screenshot(path=str(OUT / "bandage-dailies-390.png"))
        await c.close(); await b.close()
    print(f"BANDAGE CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
