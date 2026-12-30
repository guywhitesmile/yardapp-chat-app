"""Going Racing Driver search offers the same people as the Staff search (YardApp users and When I Work staff). Fictional yardapp_audit data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import DB, req, day, context, go, choose
from evidence_race_times import pick

OUT = Path(__file__).parent / "evidence-driver-search"
OUT.mkdir(exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    W = "wiw:AUDIT_rota_driver"
    DB.staff_directory.update_one({"id": W}, {"$set": {"id": W, "name": "AUDIT Rota Person", "source": "wheniwork", "active": True, "positions": ["Yard"]}}, upsert=True)
    h = req(ADMIN, "/api/horses", method="post", json={"name": "AUDIT Driver Search Horse", "barn_id": "A"})
    DB.hri_declarations.insert_one({"date": day(), "racecourse": "Leopardstown", "horse_name": h["name"], "race": "A", "off_time": "13:40", "key": f"{day()}|Leopardstown|ds",
                                    "horse_id": h["id"], "active": True, "fixture": "audit"})
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, "demo_racing"); await p.set_viewport_size({"width": 390, "height": 860})
        await go(p, "/chat/" + DB.channels.find_one({"name": "Racing"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
        await choose(p, "going_racing")
        await pick(p, day()); await p.get_by_test_id("racing-course").select_option("Leopardstown")
        await p.get_by_test_id(f"racing-horse-{h['id']}").wait_for(timeout=15000)
        for q in ("AUDIT Rota", "Siob"):
            await p.get_by_test_id("racing-driver-search").fill(q); await p.wait_for_timeout(300)
            drv = await p.get_by_test_id("racing-driver-options").inner_text()
            await p.get_by_test_id("racing-staff-search").fill(q); await p.wait_for_timeout(300)
            stf = await p.get_by_test_id("racing-staff-options").inner_text()
            check(f"driver search '{q}' offers the same people as staff search", "No one matches" not in drv and drv.split("\n") == stf.split("\n"), f"driver={drv!r} staff={stf!r}")
            await p.get_by_test_id("racing-staff-search").fill("")
        await p.get_by_test_id("racing-driver-search").fill("AUDIT Rota"); await p.wait_for_timeout(300)
        await p.screenshot(path=str(OUT / "driver-search-390.png"))
        await p.set_viewport_size({"width": 390, "height": 520})  # about what is left above an iPhone keyboard
        await p.get_by_test_id("racing-driver-search").fill(""); await p.wait_for_timeout(200)
        await p.get_by_test_id("racing-driver-search").scroll_into_view_if_needed()
        await p.get_by_test_id("racing-driver-search").type("AUDIT Rota", delay=40); await p.wait_for_timeout(700)
        o = await p.get_by_test_id(f"racing-driver-option-{W}").bounding_box()
        hidden = await p.get_by_test_id("structured-post").count() == 0  # the footer steps aside while the keyboard is up
        check("driver suggestions in view above the keyboard, Post footer hidden while typing", o and hidden and o["y"] >= 0 and o["y"] + o["height"] <= 520, f"{o} hidden={hidden}")
        await p.screenshot(path=str(OUT / "driver-search-short-390.png"))
        await p.get_by_test_id(f"racing-driver-option-{W}").click()
        check("When I Work person chosen as driver", "AUDIT Rota Person" in await p.get_by_test_id("racing-driver-selected").inner_text())
        check("cursor moves to the Staff field", await p.evaluate("() => document.activeElement?.dataset?.testid") == "racing-staff-search")
        await p.keyboard.type("Siob", delay=40); await p.wait_for_timeout(700)
        so = await p.get_by_test_id("racing-staff-options").bounding_box()
        check("staff suggestions in view above the keyboard", so["y"] >= 0 and so["y"] + min(so["height"], 60) <= 520, f"{so}")
        await p.screenshot(path=str(OUT / "staff-search-short-390.png"))
        await p.get_by_test_id("racing-staff-search").fill("")
        await p.evaluate("() => document.activeElement.blur()")
        await p.set_viewport_size({"width": 390, "height": 860}); await p.wait_for_timeout(800)
        await p.get_by_test_id(f"racing-horse-{h['id']}").click()
        await p.get_by_test_id("structured-post").click(); await p.get_by_test_id("structured-sheet").wait_for(state="hidden"); await p.wait_for_timeout(1500)
        e = DB.structured_entries.find_one({"horse_id": h["id"], "type": "going_racing"}, {"_id": 0, "values.driver": 1})
        check("posted with that driver", (e or {}).get("values", {}).get("driver") == {"id": W, "name": "AUDIT Rota Person"}, str(e))
        await p.screenshot(path=str(OUT / "posted-390.png"))
        await c.close(); await b.close()
    print(f"DRIVER SEARCH CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
