"""Horse profile Horse Monitoring: one dropdown card per monitoring type, in the Dailies order and colours. Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import D, structured
from test_independent_portal_matrix import new_horse, json_ok, TRAINER

OUT = Path(__file__).parent / "evidence-horse-monitoring-cards"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


def s(kind, h, **v):
    e = {"horse_id": h["id"], **({"values": v} if kind in ("weights", "bandages", "trot_up") else v)}
    r = json_ok(structured(TRAINER, kind, [e]))
    assert all(x["status"] == "saved" for x in r["structured"]["entries"]), r


async def main():
    h = new_horse()
    s("temperatures", h, temperature=38.1); s("temperatures", h, temperature=38.6)
    s("weights", h, mode="Record weight", kg=505, date=D(0)); s("weights", h, mode="Request weights", date=D(1))
    s("leavers", h, amount_left="1", temperature=38.2)
    s("oats_left", h, amount_left="1/2")
    s("bandages", h, type="Poultice", location="N/F", start=D(0))
    s("trot_up", h, mode="Result", result="Sound", date=D(0))
    want = ["Temperatures", "Leavers", "Left their oats behind", "Weights", "Bandages / Poultices", "Trot-ups"]
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TRAINER)
        for w in (390, 820):
            await p.set_viewport_size({"width": w, "height": 900})
            await go(p, f"/horses/{h['id']}?s=health")
            await p.get_by_test_id("horse-view-health").wait_for(timeout=20000); await p.wait_for_timeout(1500)
            t = await p.locator("[data-testid^=rec-card-][data-testid$=-toggle]").all_inner_texts()
            names = [x.split("\n")[0] for x in t]
            check(f"{w}px cards in Dailies order", names == want, str(names))
            cnt = {x.split("\n")[0]: x.replace("\n", " | ") for x in t}
            check(f"{w}px temps card holds both", "3 records" in cnt.get("Temperatures", ""), cnt.get("Temperatures"))  # the two readings + the Leaver's temperature, as in Dailies
            check(f"{w}px weights card: reading + request", "2 records" in cnt.get("Weights", ""), cnt.get("Weights"))
            await p.get_by_test_id("rec-card-temperatures-toggle").click(); await p.wait_for_timeout(400)
            body = await p.get_by_test_id("rec-card-temperatures-body").inner_text()
            check(f"{w}px temps newest first, no graphs", body.find("38.6") < body.find("38.1") and await p.locator("[data-testid=rec-temp-graph], [data-testid=rec-weight-graph]").count() == 0)
            await p.get_by_test_id("rec-card-weights-toggle").click(); await p.wait_for_timeout(300)
            check(f"{w}px weights card has no graph", await p.get_by_test_id("rec-weight-graph").count() == 0 and "505" in await p.get_by_test_id("rec-card-weights-body").inner_text())
            for k, txt in (("leavers", "scoop"), ("bandages-poultices", "Poultice"), ("trot-ups", "Sound")):
                await p.get_by_test_id(f"rec-card-{k}-toggle").click(); await p.wait_for_timeout(250)
                bt = await p.get_by_test_id(f"rec-card-{k}-body").inner_text()
                check(f"{w}px {k} details inside", txt.lower() in bt.lower(), bt.replace("\n", " | ")[:140])
            check(f"{w}px no loose lists", await p.get_by_text("From the chats", exact=True).count() == 0 and await p.get_by_text("Observations", exact=True).count() == 0)
            check(f"{w}px no sideways scroll", await p.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"))
            await p.get_by_test_id("rec-card-temperatures-body").scroll_into_view_if_needed()
            await p.screenshot(path=str(OUT / f"temps-{w}.png"))
            row = p.locator("[data-testid^=rec-temp-]:not([data-testid$=-value]):not([data-testid$=-graph])").first
            bx, vb = await row.bounding_box(), await row.locator("[data-testid$=-value]").bounding_box()
            check(f"{w}px temp value on the far right, date on the left", vb["x"] + vb["width"] > bx["x"] + bx["width"] - 24 and (await row.inner_text()).split("\n")[0][:3].isalpha(), str((bx, vb)))
            await p.screenshot(path=str(OUT / f"monitoring-{w}.png"), full_page=True)
        await c.close(); await b.close()
    print(f"HORSE MONITORING CARD CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
