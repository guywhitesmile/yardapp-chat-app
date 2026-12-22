# Live sync: Racing & Transport (Going Racing -> driver portal -> Dailies / Accounts) and driver-created custom trips
import asyncio
import json
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import (DB, call, click_and_t0, ctx_for, D, fresh_horse, goto, open_cards, rec, structured, table, today, wait_both,  # noqa: E402
                      wait_text, SHOTS)

DRV = "audit_driver"


def acct_travel(h):
    a = call("demo_trainer", "GET", f"/api/accounts/day?date={today()}").json()
    s = next((s for s in a["sections"] if s["key"] == "racing_transport"), {})
    return h["name"] in json.dumps(s), s


async def main():
    T = today()
    tag = f"T{int(time.time()) % 100000}"
    async with async_playwright() as p:
        b = await p.chromium.launch()
        hc, henry = await ctx_for(b, "demo_trainer")
        sc, staff = await ctx_for(b, "demo_barn_a")
        dc, drv = await ctx_for(b, DRV)
        ap = await hc.new_page()
        await asyncio.gather(goto(henry, "/dailies/c/racing_movements"), goto(staff, "/dailies/c/racing_movements"), goto(drv, "/"), goto(ap, "/accounts/day"))
        W = "transport"
        h = fresh_horse("A")
        course = "Thurles"
        sys.path.insert(0, "/app/audit")
        from test_phase2 import declare
        declare(h, course)
        r = structured("demo_trainer", "going_racing", [{"horse_id": h["id"], "race_date": T, "racecourse": course}], channel="Racing")
        if r.status_code != 200:
            print("Henry going_racing in Racing:", r.status_code, r.text[:200])
            r = structured("demo_trainer", "going_racing", [{"horse_id": h["id"], "race_date": T, "racecourse": course}], channel="Work")
        t0 = time.time()
        rec(W, "1 Henry Going Racing instruction", r.status_code == 200, notes=f"HTTP {r.status_code} {r.text[:120] if r.status_code != 200 else ''}")
        tp = await wait_text(drv, h["name"], t0)
        rec(W, "2 trip + horse appear in open driver portal", tp is not None, notes=f"{tp}s")
        for pg in (henry, staff):
            try:
                await pg.wait_for_selector(f'[data-testid="daily-trip-{course}"]', timeout=25000)
                await open_cards(pg, [f"daily-trip-{course}"])
            except Exception:
                pass
        th, ts = await wait_both([henry, staff], h["name"], t0)
        rec(W, "2b trip visible in Henry/staff Dailies", th is not None and ts is not None, th, ts)
        await drv.screenshot(path=f"{SHOTS}/portal_transport.png")
        # tick horse went
        t0, st = await click_and_t0(drv, f'[data-testid="trip-horse-tick-{h["id"]}"]', "/portal/transport/tick")
        sel_went = f"daily-trip-horse-{h['id']}"

        async def went_on(pg, want="Went"):
            while time.time() - t0 < 40:
                t = await pg.evaluate(f"() => (document.querySelector('[data-testid={sel_went}]') || {{}}).innerText || ''")
                if want in t.split("\n") or (want in t and want != "Went") or (want == "Went" and "Went" in t and "Didn't" not in t):
                    return round(time.time() - t0, 1)
                await asyncio.sleep(0.4)
        th, ts = await asyncio.gather(went_on(henry), went_on(staff))
        rec(W, "3-5 'Went' tick reaches Henry + staff", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}")
        # weight
        await drv.fill(f'[data-testid="trip-weight-{h["id"]}"]', "487")
        async with drv.expect_response(lambda x: "/portal/transport/tick" in x.url, timeout=15000) as ri:
            await drv.press(f'[data-testid="trip-weight-{h["id"]}"]', "Enter")
        await ri.value
        t0 = time.time()
        th, ts = await wait_both([henry, staff], "487 kg", t0)
        rec(W, "3b racing weight reaches Henry + staff", th is not None and ts is not None, th, ts)
        ok, s = acct_travel(h)
        ta = await wait_text(ap, h["name"], t0, 35) if ok else None
        rec(W, "7 Accounts travel from ticked horse (no invented price)", ok, ta, None, f"open Accounts screen latency {ta}s; total={s.get('total')} to_price={s.get('to_price')}")
        # correction: untick -> out of accounts
        t0, st = await click_and_t0(drv, f'[data-testid="trip-horse-tick-{h["id"]}"]', "/portal/transport/tick")
        th, ts = await asyncio.gather(went_on(henry, "Didn't go"), went_on(staff, "Didn't go"))
        ok2, _ = acct_travel(h)
        rec(W, "C1 untick -> Dailies shows Didn't go, Accounts drops travel", th is not None and ts is not None and not ok2, th, ts, f"in accounts after untick={ok2}")
        await drv.click(f'[data-testid="trip-horse-tick-{h["id"]}"]')
        await drv.wait_for_timeout(1500)
        ok3, s3 = acct_travel(h)
        n = json.dumps(s3).count(h["id"])
        rec(W, "C2 re-tick -> back in Accounts once", ok3, notes=f"horse id occurrences in travel section={n}")
        hh = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
        hp = await hc.new_page(); await goto(hp, f"/horses/{h['id']}"); await hp.wait_for_timeout(2500)
        body = await hp.evaluate("document.body.innerText")
        i = body.find("Racing & Travel")
        rec(W, "6 horse page Racing & Travel shows the trip", course in body, notes=body[i:i + 120].replace(chr(10), " / "))
        await hp.close()
        # ---------------- custom trips
        W = "custom_trip"
        dest = f"AUDIT Vet Hospital {tag}"
        hx = fresh_horse("A")
        await drv.click('[data-testid="trip-new"]')
        await drv.wait_for_selector(f'[data-testid="trip-new-horse-{hx["id"]}"]', timeout=15000)
        await drv.fill('[data-testid="trip-new-date"]', D(2))
        await drv.fill('[data-testid="trip-new-destination"]', dest + " FUTURE")
        await drv.click(f'[data-testid="trip-new-horse-{hx["id"]}"]')
        t0, st = await click_and_t0(drv, '[data-testid="trip-new-save"]', "/portal/transport/custom")
        fut = [t for t in call(DRV, "GET", f"/api/portal/transport?date={D(2)}").json()["trips"] if t["racecourse"].startswith(dest)]
        rec(W, "1a future-dated trip via trip-new-date saved on that date", st == 200 and len(fut) == 1, notes=f"HTTP {st}")
        if fut:
            c = call(DRV, "POST", "/api/portal/transport/custom/action", json={"date": D(2), "trip_id": fut[0]["id"], "action": "complete"})
            rec(W, "1b 'Trip completed' blocked for future trip", c.status_code == 422, notes=f"HTTP {c.status_code}")
            c = call(DRV, "POST", "/api/portal/transport/custom/action", json={"date": D(2), "trip_id": fut[0]["id"], "action": "cancel"})
            rec(W, "1c cancel future trip", c.status_code == 200, notes=f"HTTP {c.status_code}")
        # today's trip with staff, miles, notes
        await drv.click('[data-testid="trip-new"]')
        await drv.wait_for_selector(f'[data-testid="trip-new-horse-{hx["id"]}"]', timeout=15000)
        stuck = await drv.input_value('[data-testid="trip-new-date"]')
        rec(W, "1d reopened form date resets to the day shown", stuck == T, notes=f"date field shows {stuck} (Dailies day {T})")
        await drv.fill('[data-testid="trip-new-date"]', T)
        await drv.fill('[data-testid="trip-new-destination"]', dest)
        await drv.click(f'[data-testid="trip-new-horse-{hx["id"]}"]')
        st_btn = drv.locator('[data-testid^="trip-new-staff-"]').first
        staff_id = (await st_btn.get_attribute("data-testid")).replace("trip-new-staff-", "") if await st_btn.count() else None
        if staff_id:
            await st_btn.click()
        await drv.fill('[data-testid="trip-new-miles"]', "42")
        await drv.fill('[data-testid="trip-new-notes"]', f"AUDIT {tag} trip notes")
        t0, st = await click_and_t0(drv, '[data-testid="trip-new-save"]', "/portal/transport/custom")
        trip = next((t for t in call(DRV, "GET", f"/api/portal/transport?date={T}").json()["trips"] if t["racecourse"] == dest), None)
        rec(W, "1 driver adds non-racing trip (dest, horse, staff, miles, notes)", st == 200 and trip is not None, notes=f"HTTP {st} staff={staff_id}")
        th, ts = await wait_both([henry, staff], dest, t0)
        rec(W, "2 new trip reaches Henry + staff Dailies", th is not None and ts is not None, th, ts)
        for pg in (henry, staff):
            await open_cards(pg, [f"daily-trip-{dest}"])
        await drv.screenshot(path=f"{SHOTS}/portal_transport_custom.png")
        tid = trip["id"]
        c = await click_and_t0(drv, f'[data-testid="trip-complete-{tid}"]', "/portal/transport/custom/action")
        rec(W, "3a 'Trip completed' blocked with no horse ticked (409)", c[1] == 409, notes=f"HTTP {c[1]}")
        t0, st = await click_and_t0(drv, f'[data-testid="trip-horse-tick-{hx["id"]}"]', "/portal/transport/tick")
        sel_went = f"daily-trip-horse-{hx['id']}"
        th, ts = await asyncio.gather(went_on(henry), went_on(staff))
        rec(W, "3b horse ticked reaches Henry + staff", st == 200 and th is not None and ts is not None, th, ts)
        t0, st = await click_and_t0(drv, f'[data-testid="trip-complete-{tid}"]', "/portal/transport/custom/action")
        th, ts = await wait_both([henry, staff], "Own trip · completed", t0)
        rec(W, "3c completion reaches Henry + staff", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}")
        ok, s = acct_travel(hx)
        rec(W, "7 Accounts: custom trip travel from ticked horse only, no invented price", ok, notes=f"total={s.get('total')}")
        n_trips = len([t for t in call(DRV, "GET", f"/api/portal/transport?date={T}").json()["trips"] if t["racecourse"] == dest])
        rec(W, "8 no duplicate trip", n_trips == 1, notes=f"trips={n_trips}")
        # cancel a second trip and watch it vanish
        hy = fresh_horse("A")
        r2 = call(DRV, "POST", "/api/portal/transport/custom", json={"date": T, "destination": dest + " B", "horse_ids": [hy["id"]], "staff_ids": [], "notes": "", "client_id": f"trip-AUDIT-{tag}"})
        t2 = next(t for t in r2.json()["trips"] if t["racecourse"] == dest + " B")
        await wait_both([henry, staff], dest + " B", time.time())
        await wait_text(drv, dest + " B", time.time())
        t0, st = await click_and_t0(drv, f'[data-testid="trip-cancel-{t2["id"]}"]', "/portal/transport/custom/action")
        th, ts = await wait_both([henry, staff], dest + " B", t0, gone=True)
        rec(W, "C cancel trip disappears from Henry + staff", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}")
        okc, _ = acct_travel(hy)
        rec(W, "C cancelled trip not in Accounts", not okc)
        # connection loss on Henry's Dailies while the driver ticks
        await hc.set_offline(True)
        call(DRV, "POST", "/api/portal/transport/tick", json={"date": T, "racecourse": t2["racecourse"], "trip_id": tid, "kind": "staff", "id": staff_id, "went": True}) if staff_id else None
        hz = fresh_horse("A")
        call(DRV, "POST", "/api/portal/transport/custom", json={"date": T, "destination": dest + " OFF", "horse_ids": [hz["id"]], "staff_ids": [], "notes": "", "client_id": f"trip-AUDIT-off-{tag}"})
        await henry.wait_for_timeout(12000)
        off_seen = await henry.evaluate("(t) => document.body.innerText.includes(t)", dest + " OFF")
        await hc.set_offline(False)
        t1 = time.time()
        back = await wait_text(henry, dest + " OFF", t1, 30)
        rec("offline", "Henry Dailies offline then online catches up", not off_seen and back is not None, back, None, f"seen while offline={off_seen}")
        await henry.screenshot(path=f"{SHOTS}/dailies_henry_transport.png")
        await b.close()
    print(table())
    open("/app/tests/browser_sync/results_transport.md", "w").write(table())

asyncio.run(main())
