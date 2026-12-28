"""Temperatures: choosing a horse lands the cursor in the temperature box (mobile, touch), typing goes straight in, and the next horse works too. Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import DB, TR, context, go, choose

OUT = Path(__file__).parent / "evidence-temp-focus"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    hs = list(DB.horses.find({"active": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1}).limit(2))
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for w, (kind, box, val) in [(w, k) for w in (360, 390) for k in (("temperatures", "structured-temperature-input", "38.4"), ("weights", "structured-field-kg", "512"))]:
          c, p = await context(b, TR)  # mobile, touch
          await p.set_viewport_size({"width": w, "height": 780})
          await go(p, "/chat/" + DB.channels.find_one({"name": "Work"})["id"])
          await choose(p, kind)
          for i, h in enumerate(hs):
                await p.get_by_test_id("structured-horse-input").fill(h["name"][:6])
                opt = p.get_by_test_id("structured-horse-option-" + h["id"]); await opt.wait_for()
                await opt.tap() if await p.evaluate("'ontouchstart' in window") else await opt.click()
                focused = await p.evaluate("document.activeElement?.dataset?.testid")
                check(f"{kind} {w}px horse {i + 1}: cursor lands in the number box", focused == box, focused)
                await p.keyboard.type(val)
                check(f"{kind} {w}px horse {i + 1}: typed straight in", await p.get_by_test_id(box).input_value() == val)
                if i == 0:
                    await p.screenshot(path=str(OUT / f"{kind}-focused-{w}.png"))
                    await (p.keyboard.press("Enter") if kind == "temperatures" else p.get_by_test_id("structured-add-another").click()); await p.wait_for_timeout(400)
          if kind == "weights":
                await p.get_by_test_id("structured-post").click(); await p.wait_for_timeout(2500)
                bub = p.get_by_test_id("msg-structured").last
                txt = await bub.inner_text()
                got = [await bub.get_by_test_id(f"msg-reading-{h['id']}").inner_text() for h in hs]
                check(f"weights {w}px: chat shows name with weight on the right only", got == ["512 kg", "512 kg"] and "Record weight" not in txt and "/20" not in txt, txt.replace("\n", " | "))
                await bub.scroll_into_view_if_needed(); await p.screenshot(path=str(OUT / f"weights-chat-{w}.png"))
          await c.close()
        await b.close()
    print(f"TEMP FOCUS CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
