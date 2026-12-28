"""Clipping: Sedation offers Required / May Require / Not Required; the chat says "Sedation: <choice>". Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import DB, TR, context, go, choose, pick, chip

OUT = Path(__file__).parent / "evidence-clipping-sedation"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    hs = list(DB.horses.find({"active": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1}).limit(3))
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TR); await p.set_viewport_size({"width": 390, "height": 860})
        await go(p, "/chat/" + DB.channels.find_one({"name": "Work"})["id"])
        for h, sed in zip(hs, ("Required", "May Require", "Not Required")):
            await choose(p, "clipping"); await pick(p, h)
            await chip(p, "clip", "Full")
            opts = await p.locator("[data-testid^=structured-opt-sedation-]").all_inner_texts()
            if not opts:
                await p.get_by_test_id("structured-change-sedation").click(); opts = await p.locator("[data-testid^=structured-opt-sedation-]").all_inner_texts()
            check(f"sedation choices are the three ({h['name']})", [o.strip() for o in opts] == ["Required", "May Require", "Not Required"], str(opts))
            await chip(p, "sedation", sed)
            if sed == "Not Required":
                await p.screenshot(path=str(OUT / "clipping-form-390.png"))
            await p.get_by_test_id("structured-post").click(); await p.wait_for_timeout(2500)
            bt = await p.get_by_test_id("msg-structured").last.inner_text()
            check(f"chat says 'Sedation: {sed}'", f"Sedation: {sed}" in bt, bt.replace("\n", " | "))
        await p.get_by_test_id("msg-structured").last.scroll_into_view_if_needed(); await p.screenshot(path=str(OUT / "clipping-chat-390.png"))
        await c.close(); await b.close()
    print(f"SEDATION CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
