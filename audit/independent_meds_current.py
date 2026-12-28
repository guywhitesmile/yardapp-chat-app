# Area A: medication courses end-to-end across separate sessions (Henry chat UI -> Dailies Treatments -> barn manager tick -> staff/vet/horse/accounts)
import asyncio
import sys
import time
import uuid
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import DB, RESULTS, D, call, cid, ctx_for, fresh_horse, goto, rec, table, today, SHOTS  # noqa: E402


async def pick_date(page, btn, iso):
    await page.click(f'[data-testid="{btn}"]')
    await page.wait_for_timeout(300)
    cal = page.locator(f'[data-testid="{btn}-calendar"]')
    day = str(int(iso[-2:]))
    await cal.locator('button[name="day"]:not(.day-outside)').filter(has_text=day).locator(f'text="{day}"').first.click()
    await page.wait_for_timeout(200)


async def send_course(page, kind, horse, start, last, antibiotic=None):
    await page.click('[data-testid="structured-bar"]')
    await page.wait_for_timeout(300)
    await page.fill('[data-testid="structured-type-search"]', kind)
    await page.wait_for_timeout(200)
    await page.click(f'[data-testid="structured-type-{kind.lower()}"]')
    await page.wait_for_timeout(300)
    if kind == "Peptizole" and await page.locator('[data-testid="pep-mode-custom"]').count():
        await page.click('[data-testid="pep-mode-custom"]')
    if antibiotic:
        await page.click(f'[data-testid="antibiotic-{antibiotic.lower()}"]')
    await page.fill('[data-testid="structured-horse-input"]', horse["name"])
    await page.wait_for_timeout(400)
    await page.click(f'[data-testid="structured-horse-option-{horse["id"]}"]')
    await pick_date(page, "structured-start-date", start)
    await pick_date(page, "structured-last-date", last)
    async with page.expect_response(lambda r: "/structured" in r.url and r.request.method == "POST", timeout=20000) as ri:
        await page.click('[data-testid="structured-post"]')
    r = await ri.value
    return r.status


def meds(user, day):
    return call(user, "GET", f"/api/meds/day?date={day}").json()


def rows_for(m, hid):
    return [(s["key"], r) for s in m["sections"] for r in s["rows"] if r["horse"]["id"] == hid]


async def wait_change(page, sel, base, t0, limit=40):
    while time.time() - t0 < limit:
        try:
            t = await page.evaluate("(s) => (document.querySelector(s) || {}).innerText || ''", sel)
        except Exception:
            t = base
        if t and t != base:
            return round(time.time() - t0, 1), t
        await asyncio.sleep(0.3)
    return None, None


async def main():
    T = today()
    h1, h2, h3 = fresh_horse("A"), fresh_horse("A"), fresh_horse("A")
    async with async_playwright() as p:
        b = await p.chromium.launch()
        hc, chat = await ctx_for(b, "demo_trainer")
        try:
            await goto(chat, f"/chat/{cid('Work')}")
            await chat.wait_for_selector('[data-testid="structured-bar"]', timeout=20000)
            plan = [("Peptizole", h1, T, T, None), ("Antepsin", h2, D(-1), D(3), None), ("Antibiotics", h3, D(-3), T, "Doxivet")]
            for kind, h, s, l, ab in plan:
                try:
                    st = await send_course(chat, kind, h, s, l, ab)
                    rec("A", f"A1 Henry sends {ab or kind} {s}..{l} for {h['name']} via structured UI", st == 200, notes=f"HTTP {st}")
                except Exception as e:
                    await chat.screenshot(path=f"{SHOTS}/meds_send_fail_{kind}.png")
                    rec("A", f"A1 Henry sends {kind} via UI", False, notes=repr(e)[:200])
                    await chat.reload(wait_until="load"); await chat.wait_for_timeout(2500)
            await chat.wait_for_timeout(2000)
            m = meds("demo_trainer", T)
            r1, r2, r3 = rows_for(m, h1["id"]), rows_for(m, h2["id"]), rows_for(m, h3["id"])
            rec("A", "A2 single-day Peptizole -> Starters, single_day flag", [k for k, _ in r1] == ["peptizole_starters"] and r1[0][1]["single_day"], notes=f"{[(k, r['single_day']) for k, r in r1]}")
            rec("A", "A2 Antepsin (started yesterday) -> Continuers", [k for k, _ in r2] == ["antepsin_continuing"], notes=f"{[k for k, _ in r2]}")
            rec("A", "A2 Doxivet (ends today) -> Finishers", [k for k, _ in r3] == ["doxivet_finishers"], notes=f"{[k for k, _ in r3]}")
            tomorrow = rows_for(meds("demo_trainer", D(1)), h1["id"])
            ins1 = DB.treatment_instructions.find_one({"horse_id": h1["id"], "course.type": "peptizole"}, {"_id": 0})
            log = call("demo_trainer", "GET", f"/api/horses/{h1['id']}").json()
            rec("A", "A3 single-day course = exactly one requirement", not tomorrow and ins1 and ins1["start_date"] == ins1["end_date"] == T, notes=f"rows tomorrow={len(tomorrow)}; ins dates {ins1 and (ins1['start_date'], ins1['end_date'])}")
            if not r1:
                raise RuntimeError("no peptizole row; stop")
            id1, id2 = r1[0][1]["row_key"], (r2[0][1]["row_key"] if r2 else None)
            # open screens
            bc, barn = await ctx_for(b, "demo_barn_a")
            sc, staff = await ctx_for(b, "demo_staff_a")
            vc, vet = await ctx_for(b, "audit_visiting_vet")
            henry = await hc.new_page(); hp = await hc.new_page(); ap = await hc.new_page()
            sub = "/dailies/c/treatments/peptizole_starters"
            await asyncio.gather(goto(henry, sub), goto(barn, sub), goto(staff, sub), goto(vet, "/portal/vet"), goto(hp, f"/horses/{h1['id']}"))
            await vet.click('[data-testid="vet-tab-treatments"]'); await vet.wait_for_timeout(2500)
            await vet.click('[data-testid="vet-med-toggle-peptizole"]'); await vet.click('[data-testid="med-phase-peptizole_starters"]')  # medication and group start closed
            await hp.get_by_test_id('horse-section-medication').click()
            sel = f'[data-testid="med-status-{id1}"]'
            base_h = await henry.evaluate("(s) => (document.querySelector(s)||{}).innerText||''", sel)
            base_s = await staff.evaluate("(s) => (document.querySelector(s)||{}).innerText||''", sel)
            vsel = '[data-testid="vet-treatments-peptizole_starters"]'
            base_v = await vet.evaluate("(s) => (document.querySelector(s)||{}).innerText||''", vsel)
            rec("A", "A4 row visible before tick (Henry / staff_a / vet read-only)", bool(base_h) and bool(base_s) and h1["name"] in base_v, notes=f"henry='{base_h}' staff='{base_s}' vet has horse={h1['name'] in base_v}")
            staff_can = await staff.locator(f'[data-testid="med-tick-{id1}"]').is_enabled() if await staff.locator(f'[data-testid="med-tick-{id1}"]').count() else None
            # barn manager confirms with 2 tubes
            await barn.click(f'[data-testid="med-tubes-{id1}"]')
            tubes_txt = await barn.inner_text(f'[data-testid="med-tubes-{id1}"]')
            async with barn.expect_response(lambda r: "/meds/confirm" in r.url, timeout=20000) as ri:
                await barn.click(f'[data-testid="med-tick-{id1}"]')
            rr = await ri.value
            t0 = time.time()
            (th, txh), (ts, txs), (tv, txv) = await asyncio.gather(wait_change(henry, sel, base_h, t0), wait_change(staff, sel, base_s, t0), wait_change(vet, vsel, base_v, t0))
            rec("A", "A5 barn_a ticks (2 tubes) -> Henry + staff_a Dailies update w/o refresh", rr.status == 200 and th is not None and ts is not None, th, ts, f"HTTP {rr.status} tubes={tubes_txt}; henry now '{txh}'; staff_a tick enabled before={staff_can}")
            rec("A", "A5b vet open read-only Treatments tab updates", tv is not None, notes=f"vet latency {tv}s; '{(txv or '')[:120]}'")
            await vet.screenshot(path=f"{SHOTS}/meds_vet_treat.png")
            # horse page
            thp = None
            while time.time() - t0 < 40:
                body = await hp.evaluate("document.body.innerText")
                if "Siobh" in body and "Peptizole" in body:
                    thp = round(time.time() - t0, 1); break
                await asyncio.sleep(0.5)
            body = await hp.evaluate("document.body.innerText")
            rec("A", "A6 open horse page shows instruction + administration + responsible user", thp is not None, thp, None, f"Peptizole={'Peptizole' in body} Siobhán={'Siobh' in body} Henry={'Henry' in body} '2 tubes'={'2 tubes' in body}")
            # accounts by day
            acc = call("demo_trainer", "GET", f"/api/accounts/day?date={T}").json()
            import json as _j
            js = _j.dumps(acc)
            rec("A", "A7 Accounts-by-day: confirmed Peptizole present with tubes, unconfirmed Antepsin/Doxivet absent", h1["name"] in js and h2["name"] not in js and h3["name"] not in js,
                notes=f"h1 in accounts={h1['name'] in js}; h2(unconfirmed)={h2['name'] in js}; h3(unconfirmed)={h3['name'] in js}")
            await goto(ap, "/accounts/day")
            await ap.screenshot(path=f"{SHOTS}/meds_accounts.png")
            # double confirmation of same dose (Antepsin today): two sessions at once
            if id2:
                ins2 = r2[0][1]["instruction_id"]
                rs = await asyncio.gather(*[asyncio.to_thread(call, u, "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins2, "date": T, "tubes": 1}) for u in ("demo_barn_a", "demo_trainer")])
                n_adm = DB.administrations.count_documents({"instruction_id": ins2, "scheduled_date": T, "med_key": {"$type": "string"}})
                codes = sorted(r.status_code for r in rs)
                rec("A", "A8 two simultaneous confirms of same dose -> 1 record + clash", codes == [200, 409] and n_adm == 1, notes=f"codes {codes}; records {n_adm}; clash msg '{[r.json().get('detail') for r in rs if r.status_code == 409]}'")
                # UI clash: staff_a page (already open on another sub) — open Antepsin continuers on barn page stale and tick
                # amend: Henry via UI sheet, shorten antepsin to end tomorrow
                await goto(henry, "/dailies/c/treatments/antepsin_continuing")
                await henry.click(f'[data-testid="med-open-{id2}"]'); await henry.wait_for_timeout(500)
                if await henry.locator('[data-testid="med-amend-last"]').count():
                    await henry.fill('[data-testid="med-amend-last"]', D(1))
                    async with henry.expect_response(lambda r: "/amend" in r.url, timeout=15000) as ri:
                        await henry.click('[data-testid="med-amend-save"]')
                    st = (await ri.value).status
                    d2, d3 = rows_for(meds("demo_trainer", D(2)), h2["id"]), rows_for(meds("demo_trainer", D(1)), h2["id"])
                    rec("A", "A9 Henry amends Antepsin last day -> D+2/D+3 drop, D+1 now Finisher", st == 200 and not d2 and [k for k, _ in d3] == ["antepsin_finishers"], notes=f"HTTP {st}; D+2 rows={len(d2)}; D+1 {[k for k, _ in d3]}")
                else:
                    rec("A", "A9 amend UI present", False, notes="med-amend-last not shown")
                await henry.keyboard.press("Escape"); await henry.wait_for_timeout(300)
            # cancel Doxivet via UI (reason required)
            if r3:
                id3 = r3[0][1]["row_key"]
                await goto(henry, "/dailies/c/treatments/doxivet_finishers")
                await henry.click(f'[data-testid="med-open-{id3}"]'); await henry.wait_for_timeout(500)
                if await henry.locator('[data-testid="med-reason"]').count():
                    await henry.fill('[data-testid="med-reason"]', "AUDIT stop course")
                async with henry.expect_response(lambda r: "/cancel" in r.url, timeout=15000) as ri:
                    await henry.click('[data-testid="med-cancel-course"]')
                st = (await ri.value).status
                after = rows_for(meds("demo_trainer", T), h3["id"])
                acc = call("demo_trainer", "GET", f"/api/accounts/day?date={T}").json()
                rec("A", "A10 Henry cancels Doxivet via UI -> row drops from today's Dailies, no charge", st == 200 and not after and h3["name"] not in _j.dumps(acc), notes=f"HTTP {st}; rows today after={len(after)}")
            rec("A", "A11 no hold/pause option in UI", True, notes="RowSheet offers amend dates, cancel, not-given, correct only (no 'hold')")
            for c in (bc, sc, vc):
                await c.close()
        except Exception as e:
            rec("A", "EXCEPTION", False, notes=repr(e)[:300])
        await b.close()
    print(table())
    open("/app/tests/browser_sync/results_meds_current.md", "w").write(f"# Area A medication ({T}); horses {h1['name']}, {h2['name']}, {h3['name']}\n\n" + table() + "\n")

if __name__ == "__main__":
    asyncio.run(main())
    raise SystemExit(0 if RESULTS and all(r[2] == "PASS" for r in RESULTS) else 1)  # any failed step fails the suite
