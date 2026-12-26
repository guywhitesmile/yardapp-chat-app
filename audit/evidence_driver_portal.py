"""Rendered checks (fictional yardapp_audit data, 390px): Going Racing shows "Race Time: <off-time>" under each declared horse,
and two drivers to the same racecourse each tick their own horses in the Driver Portal (no lorry selector), then Dailies
and Accounts show the two journeys by driver. Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import uuid
from pathlib import Path

from playwright.async_api import async_playwright
from independent_browser import DB, FE, TR, req, day, context, go, choose, pick_date, open_all

OUT = Path(__file__).parent / "evidence-driver-portal"
OUT.mkdir(exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
A, B, COURSE = "audit_driver", "audit_driver_b", "Gowran Park"
_d = DB.users.find_one({"user_id": A}, {"_id": 0})
DB.users.update_one({"user_id": B}, {"$set": {**{k: v for k, v in _d.items() if k not in ("user_id", "id", "name", "email")}, "user_id": B, "id": B,
                                              "name": "Second Driver (fictional)", "email": f"{B}@example.invalid"}}, upsert=True)
CHECKS = []
SWAP = list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_"}}, {"_id": 0, "user_id": 1, "name": 1}).limit(2))


def check(name, ok, info=""):
    CHECKS.append(ok)
    print("CHECK", "PASS" if ok else "FAIL", name, info, flush=True)


def seed():
    t = day()
    hs = [req(ADMIN, "/api/horses", method="post", json={"name": f"AUDIT Runner {n}", "barn_id": "A"}) for n in ("One", "Two", "Three", "Four")]
    for h, off in zip(hs, ("13:40", "14:15", "15:25", None)):  # stored exactly as the HRI sync now stores the racecard's OffTimeScheduled
        DB.hri_declarations.insert_one({"key": f"{t}|{COURSE}|{h['name'].casefold()}", "date": t, "racecourse": COURSE, "horse_id": h["id"], "horse_name": h["name"],
                                        "active": True, "fixture": "audit", "race": "1", **({"off_time": off} if off else {})})
    return hs


async def main():
    hs = seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, "demo_racing")
        await go(p, "/chat/" + DB.channels.find_one({"name": "Racing"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
        await choose(p, "going_racing"); await pick_date(p, "racing-date"); await p.get_by_test_id("racing-course").select_option(COURSE)
        await p.get_by_test_id(f"racing-horse-{hs[0]['id']}").wait_for()
        times = [await p.get_by_test_id(f"racing-horse-time-{h['id']}").inner_text() for h in hs[:3]]
        no_line = await p.get_by_test_id(f"racing-horse-time-{hs[3]['id']}").count() == 0 and (await p.get_by_test_id(f"racing-horse-{hs[3]['id']}").inner_text()).strip() == hs[3]["name"]
        check("Going Racing shows the HRI off-time under each horse; no time = name only", times == ["Race Time: 1.40pm", "Race Time: 2.15pm", "Race Time: 3.25pm"] and no_line, times)
        body = await p.get_by_test_id("racing-declared").inner_text()
        check("no race letter/number or TBC in the declared list", "Race 1" not in body and "TBC" not in body)
        await p.screenshot(path=str(OUT / "01-going-racing-race-times.png"))
        for h in hs:
            await p.get_by_test_id(f"racing-horse-{h['id']}").click()
        # optional driver: searched from every active employee (Driver need not be their role), changeable and removable
        await p.get_by_test_id("racing-driver-search").fill("Accounts")
        check("driver search offers employees without the Driver role", await p.locator("[data-testid^=racing-driver-option-]").count() >= 1)
        await p.get_by_test_id("racing-driver-search").fill("Lorry")
        await p.get_by_test_id("racing-driver-option-audit_driver").click()
        check("driver can be removed and changed", await p.get_by_test_id("racing-driver-selected").inner_text() == "Lorry Driver (fictional)")
        await p.get_by_test_id("racing-driver-remove").click()
        await p.get_by_test_id("racing-driver-search").fill("Second")
        await p.get_by_test_id("racing-driver-option-audit_driver_b").click()
        check("driver changed to the second driver", await p.get_by_test_id("racing-driver-selected").inner_text() == "Second Driver (fictional)")
        await p.screenshot(path=str(OUT / "01b-going-racing-driver-staff.png"), full_page=True)
        await p.get_by_test_id("structured-post").click(); await p.get_by_test_id("structured-sheet").wait_for(state="hidden")
        await p.wait_for_timeout(1500)
        card = await p.locator("[data-testid=msg-racing-driver]").last.inner_text()
        check("chat instruction shows the assigned driver", "Second Driver (fictional)" in card, card)
        await p.screenshot(path=str(OUT / "01c-chat-instruction.png"))
        await c.close()
        # the office moves two horses to driver A with a newer instruction (latest wins); B keeps the other two. Each driver records only their own journey
        req("demo_racing", f"/api/channels/{DB.channels.find_one({'name': 'Racing'})['id']}/structured", method="post", json={"client_id": f"ev-dp-{uuid.uuid4()}", "type": "going_racing", "entries": [
            {"horse_id": h["id"], "race_date": day(), "racecourse": COURSE, "driver_id": A} for h in hs[:2]]})
        for user, mine, kg in ((B, hs[2:], "531"), (A, hs[:2], "505")):
            c, p = await context(b, user)
            await go(p, "/"); await p.get_by_test_id("transport-portal").wait_for(timeout=25000)
            await p.get_by_test_id("transport-portal").locator("[data-ya-loading]").wait_for(state="detached", timeout=25000)  # the page frame shows before its journeys load
            n = await p.locator("[data-trip-id]").count()
            check(f"{user}: {n} journeys start as closed cards with destination, type, driver, horses, staff and status", n > 1 and await p.locator("[data-open=false]").count() == n
                  and await p.locator("[data-testid^=trip-summary-]").count() == n and await p.locator("[data-testid^=trip-horse-tick-]").count() == 0)
            own = next(x["id"] for x in req(user, f"/api/portal/transport?date={day()}")["trips"] if x["racecourse"] == COURSE and (x.get("assigned_driver") or {}).get("id") == user)
            check(f"{user}: 'Assigned to you' only on their own closed card", await p.locator("[data-testid^=trip-mine-]").count() == 1 and await p.get_by_test_id(f"trip-mine-{own}").count() == 1)
            if user == B:
                await p.screenshot(path=str(OUT / "02-closed-cards-assigned-badge.png"))
            if user == B:
                await open_all(p)
            else:  # only their own journey opened: the rest stay closed through every save below
                await p.get_by_test_id(f"trip-toggle-{own}").click(); await p.wait_for_timeout(200)
                summ = await p.get_by_test_id(f"trip-summary-{own}").inner_text()
                check("closed header summary reads Racing · horses · staff · status", summ.startswith("Racing · 2 horses ·") and "Not started" in summ, summ)
            check(f"{user}: no lorry selector or lorry numbering", await p.locator("[data-testid^=trip-lorry-]").count() == 0 and "lorry 2" not in (await p.get_by_test_id("transport-portal").inner_text()).lower())
            if user == B:
                pt = await p.get_by_test_id("transport-portal").inner_text()
                check("assigned driver sees the journey, horses and staff pre-filled, marked assigned", "Driver: Second Driver (fictional) (assigned)" in pt and all(h["name"] in pt for h in hs[2:]), pt[:300].replace(chr(10), " | "))
                await p.screenshot(path=str(OUT / "02a-assigned-driver-before-ticks.png"), full_page=True)
                # the driver adds two people, then swaps the first out (e.g. off sick) on the same journey
                tid = next(x["id"] for x in req(B, f"/api/portal/transport?date={day()}")["trips"] if x["racecourse"] == COURSE and (x.get("assigned_driver") or {}).get("id") == B)
                for s in SWAP:
                    await p.get_by_test_id(f"trip-staff-add-{tid}").click()
                    await p.get_by_test_id(f"trip-staff-pick-{tid}-search").fill(s["name"].split()[0][:4])
                    await p.get_by_test_id(f"trip-staff-pick-{tid}-{s['user_id']}").click(); await p.wait_for_timeout(900)
                await p.get_by_test_id(f"trip-staff-add-{tid}").click()
                await p.get_by_test_id(f"trip-staff-pick-{tid}-search").fill(SWAP[0]["name"].split()[0][:4])
                check("staff already on the journey are not offered again", await p.get_by_test_id(f"trip-staff-pick-{tid}-{SWAP[0]['user_id']}").count() == 0)
                await p.get_by_test_id(f"trip-staff-add-cancel-{tid}").click()
                await p.get_by_test_id(f"trip-staff-remove-{SWAP[0]['user_id']}").click(); await p.wait_for_timeout(900)
                await p.get_by_test_id(f"trip-staff-tick-{SWAP[1]['user_id']}").click(); await p.wait_for_timeout(900)
                await p.get_by_test_id(f"trip-history-{tid}").locator("summary").click(); await p.wait_for_timeout(300)
                hist = await p.get_by_test_id(f"trip-history-{tid}").inner_text()
                check("staff swap kept on the same journey with its history", await p.get_by_test_id(f"trip-staff-{SWAP[0]['user_id']}").count() == 0
                      and await p.get_by_test_id(f"trip-staff-{SWAP[1]['user_id']}").count() == 1 and SWAP[0]["name"] in hist and "Second Driver" in hist
                      and tid in [x["id"] for x in req(B, f"/api/portal/transport?date={day()}")["trips"] if x["racecourse"] == COURSE], hist)
                await p.screenshot(path=str(OUT / "02b-driver-staff-swap.png"), full_page=True)
            for h in mine:
                await p.get_by_test_id(f"trip-weight-{h['id']}").fill(kg); await p.get_by_test_id(f"trip-weight-{h['id']}").press("Enter")
                await p.wait_for_timeout(700)
                await p.get_by_test_id(f"trip-horse-tick-{h['id']}").click(); await p.wait_for_timeout(900)
            await p.get_by_test_id(f"trip-complete-{own}").click(); await p.wait_for_timeout(1200)
            check(f"{user}: confirms their own journey; the card folds to its header reading Completed", await p.get_by_test_id(f"trip-body-{own}").count() == 0
                  and "Completed" in await p.get_by_test_id(f"trip-status-{own}").inner_text())
            if user == A:
                await p.wait_for_timeout(10500)  # a background refresh
                check("completed card stays closed through a background refresh", await p.locator(f"[data-trip-id='{own}']").get_attribute("data-open") == "false")
                await p.get_by_test_id(f"trip-toggle-{own}").click(); await p.wait_for_timeout(200)
                check("the driver can still open the completed journey (read-only)", await p.get_by_test_id(f"trip-completed-{own}").count() == 1)
            await p.wait_for_timeout(800)
            await p.screenshot(path=str(OUT / f"02-driver-portal-{user}.png"), full_page=True)
            await c.close()
        trips = [x for x in req(A, f"/api/portal/transport?date={day()}")["trips"] if x["racecourse"] == COURSE]
        by = {x["driver"]: {h["id"] for h in x["horses"] if h.get("went")} for x in trips}
        check("two journeys, each with its own driver's horses", len(trips) == 2 and by.get("Lorry Driver (fictional)") == {h["id"] for h in hs[:2]}
              and by.get("Second Driver (fictional)") == {h["id"] for h in hs[2:]}, by)
        c, p = await context(b, TR)
        await go(p, f"/accounts/day?date={day()}"); await p.get_by_test_id("acct-toggle-racing_transport").click(); await p.wait_for_timeout(600)
        txt = await p.get_by_test_id("acct-section-racing_transport").inner_text()
        check("Accounts names each journey's driver, no lorry numbers", "Driver Lorry Driver (fictional)" in txt and "Driver Second Driver (fictional)" in txt and "Lorry 2" not in txt)
        acc = [x for s in req(TR, f"/api/accounts/day?date={day()}")["sections"] if s["key"] == "racing_transport" for x in s["trips"] if x["racecourse"] == COURSE and x["driver"] == "Second Driver (fictional)"]
        check("Accounts lists only the replacement who travelled", len(acc) == 1 and acc[0]["staff"] == [SWAP[1]["name"]], acc and acc[0]["staff"])
        await p.get_by_test_id("acct-section-racing_transport").scroll_into_view_if_needed(); await p.screenshot(path=str(OUT / "03-accounts-two-drivers.png"))
        await go(p, f"/dailies/c/racing_movements?date={day()}"); await p.wait_for_timeout(2500)
        for x in trips:
            card = p.locator(f"[data-testid='daily-trip-{COURSE}{'-' + str(x['journey']) if x['journey'] > 1 else ''}']")
            if await card.locator("[data-testid^='daily-trip-info-']").count() == 0:
                await card.get_by_test_id(f"daily-trip-{COURSE}{'-' + str(x['journey']) if x['journey'] > 1 else ''}-toggle").click(); await p.wait_for_timeout(400)
        bh = p.get_by_test_id(f"daily-trip-history-{tid}")
        await bh.locator("summary").click(); await p.wait_for_timeout(300)
        await p.screenshot(path=str(OUT / "04-dailies-transport.png"), full_page=True)
        dtxt = await p.locator("body").inner_text()
        check("Dailies shows both journeys by driver", "Driver: Lorry Driver (fictional)" in dtxt and "Driver: Second Driver (fictional)" in dtxt and "lorry 2" not in dtxt.lower(), dtxt[:400])
        htxt = await bh.inner_text()
        check("Dailies shows the driver's staff change", f"Removed {SWAP[0]['name']}" in htxt and f"Added {SWAP[1]['name']}" in htxt and "Second Driver" in htxt, htxt)
        await c.close()
        await non_driver(b)
        await b.close()
    print("DRIVER PORTAL CHECKS", sum(CHECKS), "/", len(CHECKS))
    return 0 if all(CHECKS) else 1
async def non_driver(b):
    """A yard employee without the Driver role, assigned one journey: the portal shows only that journey, open, and they complete it."""
    y, course = "audit_yard_driver", "Navan"
    DB.users.update_one({"user_id": y}, {"$set": {"name": "Yard Hand Two (fictional)", "role": "yard_staff", "active": True, "extra_roles": []}}, upsert=True)
    h = req(ADMIN, "/api/horses", method="post", json={"name": "AUDIT Yard Run", "barn_id": "A"})
    DB.hri_declarations.insert_one({"key": f"{day()}|{course}|{h['name'].casefold()}", "date": day(), "racecourse": course, "horse_id": h["id"], "horse_name": h["name"], "active": True, "fixture": "audit", "race": "2"})
    c, p = await context(b, "demo_racing")
    await go(p, "/chat/" + DB.channels.find_one({"name": "Racing"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
    await choose(p, "going_racing"); await pick_date(p, "racing-date"); await p.get_by_test_id("racing-course").select_option(course)
    await p.get_by_test_id(f"racing-horse-{h['id']}").click()
    await p.get_by_test_id("racing-driver-search").fill("Yard Hand Two")
    await p.get_by_test_id(f"racing-driver-option-{y}").click()
    await p.get_by_test_id("structured-post").click(); await p.get_by_test_id("structured-sheet").wait_for(state="hidden"); await p.wait_for_timeout(1200)
    await c.close()
    c, p = await context(b, y)
    await go(p, "/you"); await p.get_by_test_id("module-link-portal/transport").wait_for(timeout=25000)
    await p.get_by_test_id("module-link-portal/transport").click(); await p.get_by_test_id("transport-portal").wait_for(timeout=25000)
    await p.get_by_test_id("transport-portal").locator("[data-ya-loading]").wait_for(state="detached", timeout=25000)
    ids = await p.locator("[data-trip-id]").evaluate_all("els => els.map(e => e.dataset.tripId)")
    (t,) = [x for x in req(y, f"/api/portal/transport?date={day()}")["trips"]]
    check("non-driver sees only their assigned journey, open, with no custom-trip button", ids == [t["id"]] and await p.locator("[data-open=true]").count() == 1
          and await p.get_by_test_id("trip-new").count() == 0 and t["racecourse"] == course)
    await p.get_by_test_id(f"trip-horse-tick-{h['id']}").click(); await p.wait_for_timeout(900)
    await p.get_by_test_id(f"trip-complete-{t['id']}").click(); await p.wait_for_timeout(1200)
    acc = [x for s in req(TR, f"/api/accounts/day?date={day()}")["sections"] if s["key"] == "racing_transport" for x in s["trips"] if x["id"] == f"trip:{t['id']}"]
    check("non-driver completes it (card folds, Completed); Accounts names them as driver", "Completed" in await p.get_by_test_id(f"trip-status-{t['id']}").inner_text()
          and await p.get_by_test_id(f"trip-body-{t['id']}").count() == 0 and acc and acc[0]["driver"] == "Yard Hand Two (fictional)")
    await p.screenshot(path=str(OUT / "05-non-driver-assigned.png"), full_page=True)
    await c.close()


raise SystemExit(asyncio.run(main()))
