"""Rendered checks (fictional yardapp_audit data, 390px phone): the combined transport scenario on every screen it touches.
Henry reassigns the journey in Dailies; the old driver can no longer record it; the new driver swaps two staff, records a horse that
stayed home (with the reason) and one that travelled then did not run, enters actual km and a note and completes the trip; Henry
sees it in Dailies and corrects a weight; Accounts and the horses' histories show confirmed travel only; a cancelled journey shows as
cancelled to its driver. Run after `audit_ui.py setup && audit_ui.py start`."""
import asyncio
from pathlib import Path

from playwright.async_api import async_playwright
from independent_browser import DB, TR, req, day, context, go

OUT = Path(__file__).parent / "evidence-transport-workflow"
OUT.mkdir(exist_ok=True)
A, B = "audit_driver", "audit_driver_b"
AN, BN = "Lorry Driver (fictional)", "Second Driver (fictional)"
_d = DB.users.find_one({"user_id": A}, {"_id": 0})
DB.users.update_one({"user_id": B}, {"$set": {**{k: v for k, v in _d.items() if k not in ("user_id", "id", "name", "email")}, "user_id": B, "id": B,
                                              "name": BN, "email": f"{B}@example.invalid"}}, upsert=True)
STAFF = list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_"}},
                           {"_id": 0, "user_id": 1, "name": 1}).sort("user_id", 1).limit(5))
CHECKS = []


def check(name, ok, info=""):
    CHECKS.append((name, bool(ok)))
    print("CHECK", "PASS" if ok else "FAIL", name, str(info)[:300].replace("\n", " | "), flush=True)


def seed(tag, n, driver, staff=()):
    c = f"AUDIT {tag} Downs"
    req(TR, "/api/accounts/racecourses", method="post", json={"name": c, "km": 120})
    hs = [req("demo_trainer", "/api/horses", method="post", json={"name": f"AUDIT {tag} Runner {i}", "barn_id": "A"}) for i in range(1, n + 1)]
    for h in hs:
        DB.hri_declarations.insert_one({"key": f"{day()}|{c}|{h['name'].casefold()}", "date": day(), "racecourse": c, "horse_id": h["id"], "horse_name": h["name"],
                                        "active": True, "fixture": "audit", "race": "1", "off_time": "2:00PM"})
    ch = DB.channels.find_one({"name": "Racing"})["id"]
    req("demo_racing", f"/api/channels/{ch}/structured", method="post", json={"client_id": f"ev-{tag}-{day()}", "type": "going_racing", "entries": [
        {"horse_id": h["id"], "race_date": day(), "racecourse": c, "staff_ids": [s["user_id"] for s in staff], "driver_id": driver} for h in hs]})
    t = next(x for x in req(A, f"/api/portal/transport?date={day()}")["trips"] if x["racecourse"] == c)
    return c, hs, t


async def text(p, tid):
    return await p.get_by_test_id(tid).inner_text()


async def main():
    c, (h1, h2, h3), t = seed("W1", 3, B, STAFF[:3])
    tid = t["id"]
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        # 1. Henry reassigns the journey from his Dailies
        cx, p = await context(b, TR)
        await go(p, f"/dailies/c/racing_movements?date={day()}"); await p.wait_for_timeout(2500)
        card = p.locator(f"[data-testid='daily-trip-{c}-2']")
        if not await card.get_by_test_id(f"daily-trip-manage-{tid}").is_visible():
            await p.get_by_test_id(f"daily-trip-{c}-2-toggle").click()
        await p.get_by_test_id(f"daily-trip-manage-{tid}").click(); await p.get_by_test_id(f"trip-reassign-{tid}").click()
        await p.get_by_test_id(f"trip-reassign-select-{tid}").select_option(A); await p.get_by_test_id(f"trip-reassign-save-{tid}").click(); await p.wait_for_timeout(1500)
        check("Henry reassigns the journey in Dailies", f"Driver: {AN} (assigned)" in await text(p, f"trip-driver-{tid}"))
        await p.screenshot(path=str(OUT / "01-henry-reassigns.png"), full_page=True); await cx.close()
        # 2. the previous driver still sees it, but cannot record or confirm it
        cx, p = await context(b, B)
        await go(p, "/"); await p.get_by_test_id("transport-portal").wait_for(timeout=25000); await p.wait_for_timeout(1200)
        check("previous driver: journey is read-only", await p.get_by_test_id(f"trip-horse-tick-{h1['id']}").is_disabled()
              and await p.get_by_test_id(f"trip-complete-{tid}").count() == 0 and await p.get_by_test_id(f"trip-staff-add-{tid}").count() == 0)
        await p.screenshot(path=str(OUT / "02-previous-driver-read-only.png"), full_page=True); await cx.close()
        # 3. the new driver records what actually happened
        cx, p = await context(b, A)
        await go(p, "/"); await p.get_by_test_id("transport-portal").wait_for(timeout=25000); await p.wait_for_timeout(1200)
        for s in STAFF[:2]:
            await p.get_by_test_id(f"trip-staff-remove-{s['user_id']}").click(); await p.wait_for_timeout(900)
        for s in STAFF[3:5]:
            await p.get_by_test_id(f"trip-staff-add-{tid}").click()
            await p.get_by_test_id(f"trip-staff-pick-{tid}-search").fill(s["name"].split()[0][:4])
            await p.get_by_test_id(f"trip-staff-pick-{tid}-{s['user_id']}").click(); await p.wait_for_timeout(900)
        for s in (STAFF[2], STAFF[3], STAFF[4]):
            await p.get_by_test_id(f"trip-staff-tick-{s['user_id']}").click(); await p.wait_for_timeout(700)
        for h, kg in ((h1, "505"), (h3, "490")):
            await p.get_by_test_id(f"trip-weight-{h['id']}").fill(kg); await p.get_by_test_id(f"trip-weight-{h['id']}").press("Enter"); await p.wait_for_timeout(700)
            await p.get_by_test_id(f"trip-horse-tick-{h['id']}").click(); await p.wait_for_timeout(700)
        await p.get_by_test_id(f"trip-horse-tick-{h2['id']}").click(); await p.wait_for_timeout(700)
        await p.get_by_test_id(f"trip-horse-tick-{h2['id']}").click(); await p.wait_for_timeout(900)  # ticked by mistake, then Didn't go
        await p.get_by_test_id(f"trip-reason-input-{h2['id']}").fill("Coughing this morning"); await p.get_by_test_id(f"trip-reason-input-{h2['id']}").press("Enter"); await p.wait_for_timeout(900)
        await p.get_by_test_id(f"trip-miles-input-{tid}").fill("262"); await p.get_by_test_id(f"trip-miles-save-{tid}").click(); await p.wait_for_timeout(900)
        await p.get_by_test_id(f"trip-note-edit-{tid}").click(); await p.get_by_test_id(f"trip-note-input-{tid}").fill("Left the yard 7am"); await p.get_by_test_id(f"trip-note-save-{tid}").click(); await p.wait_for_timeout(900)
        DB.hri_results.insert_one({"key": f"{day()}|{c}|{h3['name'].casefold()}", "date": day(), "racecourse": c, "horse_name": h3["name"], "non_runner": True})
        DB.hri_result_meetings.update_one({"date": day(), "racecourse": c}, {"$set": {"complete": True}}, upsert=True)
        await p.screenshot(path=str(OUT / "03-new-driver-records.png"), full_page=True)
        body = await p.locator(f"[data-trip-id='{tid}']").inner_text()
        staff_part = body.lower().split("staff going")[1]
        check("staff swapped on the same journey", STAFF[0]["name"].lower() not in staff_part and STAFF[3]["name"].lower() in staff_part and STAFF[4]["name"].lower() in staff_part, body)
        check("horse that stayed home shows Didn't go with its reason", await p.get_by_test_id(f"trip-didnt-go-{h2['id']}").count() == 1)
        await p.get_by_test_id(f"trip-complete-{tid}").click(); await p.wait_for_timeout(1500)
        check("driver confirms: completed, no more edits", "Completed" in await text(p, f"trip-completed-{tid}") and await p.get_by_test_id(f"trip-horse-tick-{h1['id']}").is_disabled())
        check("non-runner still recorded as travelled", "Did not run" in await text(p, f"trip-horse-{h3['id']}") and await p.get_by_test_id(f"trip-didnt-go-{h3['id']}").count() == 0)
        await p.screenshot(path=str(OUT / "04-new-driver-completed.png"), full_page=True)
        await p.set_viewport_size({"width": 360, "height": 780}); await p.wait_for_timeout(500)
        await p.screenshot(path=str(OUT / "04b-completed-360px.png"), full_page=True)
        await cx.close()
        # 4. Henry's Dailies show it; he corrects a weight on the completed journey
        cx, p = await context(b, TR)
        await go(p, f"/dailies/c/racing_movements?date={day()}"); await p.wait_for_timeout(2500)
        if not await p.get_by_test_id(f"daily-trip-completed-{tid}").is_visible():
            await p.get_by_test_id(f"daily-trip-{c}-2-toggle").click()
        dtxt = await p.locator(f"[data-testid='daily-trip-{c}-2']").inner_text()
        check("Dailies: completed, current driver, reason, note, km", f"Completed by {AN}" in dtxt and f"Driver: {AN}" in dtxt and "Coughing this morning" in dtxt
              and "Left the yard 7am" in dtxt and "262 km" in dtxt, dtxt)
        await p.get_by_test_id(f"daily-trip-manage-{tid}").click(); await p.wait_for_timeout(1500)
        check("Henry sees the correction notice", await p.get_by_test_id(f"trip-correcting-{tid}").count() == 1)
        await p.get_by_test_id(f"trip-weight-{h1['id']}").fill("507"); await p.get_by_test_id(f"trip-weight-{h1['id']}").press("Enter"); await p.wait_for_timeout(1500)
        await p.get_by_test_id(f"trip-history-{tid}").locator("summary").click(); await p.wait_for_timeout(400)
        hist = await text(p, f"trip-history-{tid}")
        check("change history: reassignment, staff, reason, km, note, completion and the correction", all(x in hist for x in ("Reassigned from", "Removed", "Added", "Coughing", "Actual km", "Note:", "Trip completed", "Correction")), hist)
        await p.screenshot(path=str(OUT / "05-henry-dailies-correction.png"), full_page=True)
        # 5. Accounts: confirmed travel only
        await go(p, f"/accounts/day?date={day()}"); await p.get_by_test_id("acct-toggle-racing_transport").click(); await p.wait_for_timeout(800)
        row = p.locator("[data-testid^='acct-trip-']").filter(has_text=c).first
        await row.click(); await p.wait_for_timeout(900)
        sheet = await p.locator("body").inner_text()
        check("Accounts sheet: travelled horses only (non-runner included), actual km, current driver, corrected weight",
              h1["name"] in sheet and h3["name"] in sheet and h2["name"] not in sheet and "262" in sheet and AN in sheet and "507" in sheet, sheet[-900:])
        check("Accounts: only staff confirmed as travelled", all(s["name"] in sheet for s in STAFF[2:5]) and STAFF[0]["name"] not in sheet and STAFF[1]["name"] not in sheet)
        await p.screenshot(path=str(OUT / "06-accounts-trip-sheet.png"), full_page=True)
        # 6. horse histories
        for h, want, shot in ((h2, "Didn't travel: Coughing this morning", "07-history-stayed-home.png"), (h3, "Travelled", "08-history-non-runner.png")):
            await go(p, "/horses/" + h["id"]); await p.get_by_test_id("horse-detail").wait_for(timeout=20000)
            await p.get_by_test_id("horse-section-racing").click(); await p.wait_for_timeout(1200)
            ht = await p.get_by_test_id("horse-view-racing").inner_text()
            check(f"{h['name']} history shows '{want}'", want in ht, ht[:400])
            await p.screenshot(path=str(OUT / shot), full_page=True)
        await cx.close()
        # 7. a cancelled journey, as its driver sees it
        c2, (k,), t2 = seed("W2", 1, A)
        req(TR, "/api/portal/transport/action", method="post", json={"date": day(), "trip_id": t2["id"], "action": "cancel", "reason": "Meeting abandoned (frost)"})
        cx, p = await context(b, A)
        await go(p, "/"); await p.get_by_test_id("transport-portal").wait_for(timeout=25000); await p.wait_for_timeout(1200)
        check("driver sees the journey cancelled with its reason, nothing to confirm", "Meeting abandoned (frost)" in await text(p, f"trip-cancelled-{t2['id']}")
              and await p.get_by_test_id(f"trip-complete-{t2['id']}").count() == 0 and await p.get_by_test_id(f"trip-horse-tick-{k['id']}").is_disabled())
        await p.get_by_test_id(f"trip-cancelled-{t2['id']}").scroll_into_view_if_needed(); await p.screenshot(path=str(OUT / "09-driver-cancelled.png"))
        await cx.close(); await b.close()
    print("TRANSPORT WORKFLOW CHECKS", sum(ok for _, ok in CHECKS), "/", len(CHECKS))
    return 0 if all(ok for _, ok in CHECKS) else 1


raise SystemExit(asyncio.run(main()))
