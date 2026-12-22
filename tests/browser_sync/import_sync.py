# Area E: historical chiropractor visit import via the Imports page UI as Henry (preview, map, resolve/skip ambiguous, commit, re-upload idempotency, last-seen, no Dailies/Accounts side effects)
import asyncio
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import DB, call, cid, ctx_for, goto, rec, table, today, SHOTS  # noqa: E402

TAG = f"E{int(time.time()) % 100000}"
H = {n: DB.horses.find_one({"name": n}, {"_id": 0, "id": 1, "name": 1}) for n in ("Ardmore Lad", "Ardmore Rambler", "Ardmore Rocket", "Minella Machine", "Clonea Machine")}
ROWS = [("15/11/2026", "Ardmore Lad", f"{TAG} tight left SI"), ("16/11/2026", "Ardmore Rambler", f"{TAG} poll release"), ("17/11/2026", "Ardmore Rocket", f"{TAG} back fine"),
        ("18/11/2026", "Machine", f"{TAG} ambiguous row")]
CSV = f"/tmp/{TAG}_chiro_visits.csv"
DATES = ["2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18"]


def seen(prof):
    return call("demo_trainer", "GET", f"/api/visits/last-seen?profession={prof}").json()


def side_effects():
    jobs = DB.chiropractor_jobs.count_documents({}) + DB.physio_jobs.count_documents({})
    plans = DB.plans.count_documents({"horse_ids": {"$in": [h["id"] for h in H.values()]}, "category": {"$in": ["chiropractor", "physio"]}})
    acc = {d: str(call("demo_trainer", "GET", f"/api/accounts/day?date={d}").json()) for d in DATES}
    acc_hits = sum(v.count(TAG) + sum(v.count(h["id"]) for h in H.values()) for v in acc.values())
    portal = [r for d in DATES for r in call("audit_chiropractor", "GET", f"/api/portal/chiropractor?date={d}").json()["rows"]]
    return {"jobs": jobs, "plans": plans, "acc_hits": acc_hits, "portal_rows_on_dates": len(portal)}


async def upload_and_check(pg, resolve=None):
    await pg.set_input_files('[data-testid="visit-import-file"]', CSV)
    await pg.wait_for_selector('[data-testid="visit-map-horse"]', timeout=15000)
    mp = {k: await pg.input_value(f'[data-testid="visit-map-{k}"]') for k in ("horse", "date", "profession", "findings", "professional", "notes")}
    if not mp["professional"]:
        await pg.select_option('[data-testid="visit-map-professional"]', "Practitioner")
    await pg.select_option('[data-testid="visit-map-profession-default"]', "chiropractor")
    await pg.click('[data-testid="visit-import-check"]')
    await pg.wait_for_selector('[data-testid="visit-row-2"]', timeout=15000)
    if resolve:
        await pg.select_option('[data-testid="visit-confirm-5"]', resolve)
        await pg.click('[data-testid="visit-import-check"]'); await pg.wait_for_timeout(1200)
    rows = {i: (await pg.locator(f'[data-testid="visit-row-{i}"]').inner_text()).replace("\n", " ") for i in range(2, 6)}
    btn = await pg.locator('[data-testid="visit-import-commit"]').inner_text()
    return mp, rows, btn


async def commit(pg):
    async with pg.expect_response(lambda r: "/commit" in r.url, timeout=20000) as ri:
        await pg.click('[data-testid="visit-import-commit"]')
    r = await ri.value
    return r.status, await r.json()


async def picker_seen(b, h):
    hc, pg = await ctx_for(b, "demo_trainer")
    await goto(pg, f"/chat/{cid('Work')}")
    await pg.click('[data-testid="structured-bar"]'); await pg.wait_for_timeout(300)
    await pg.fill('[data-testid="structured-type-search"]', "Chiropractor"); await pg.wait_for_timeout(200)
    await pg.click('[data-testid="structured-type-chiropractor"]'); await pg.wait_for_timeout(500)
    await pg.fill('[data-testid="structured-horse-input"]', h["name"]); await pg.wait_for_timeout(1500)
    t = await pg.locator(f'[data-testid="structured-horse-option-{h["id"]}"]').inner_text()
    await pg.screenshot(path=f"{SHOTS}/e_picker.png")
    await hc.close()
    return t


async def main():
    open(CSV, "w").write("Date,Horse,Findings,Practitioner\n" + "".join(f"{d},{n},{f},Ted (fictional)\n" for d, n, f in ROWS))
    c0, p0, se0 = seen("chiropractor"), seen("physio"), side_effects()
    ids = [H[n]["id"] for n in ("Ardmore Lad", "Ardmore Rambler", "Ardmore Rocket", "Clonea Machine", "Minella Machine")]
    print("before chiro", {i: c0.get(i) for i in ids}, "physio", {i: p0.get(i) for i in ids}, se0)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        hc, pg = await ctx_for(b, "demo_trainer", mobile=False)
        try:
            await goto(pg, "/imports")
            ok = await pg.locator('[data-testid="visit-import"]').count() > 0
            rec("E", "E0 Henry opens Imports page, visit import section present", ok, notes="no separate 'Historical visits' tab: section 'Chiropractor / Physio visit history' at the bottom of the Roster import page")
            mp, rows, btn = await upload_and_check(pg)
            rec("E", "E1 preview + mapping (suggested mapping)", mp["horse"] == "Horse" and mp["date"] == "Date", notes=f"suggested={mp}")
            rec("E", "E2 rows checked: 3 ready, ambiguous 'Machine' needs confirming", "ambiguous" in rows[5] and all(rows[i].endswith(" ok") for i in (2, 3, 4)) and "Import 3" in btn,
                notes=f"{rows}; button='{btn}'; options={await pg.locator('[data-testid=visit-confirm-5] option').all_inner_texts()}")
            await pg.screenshot(path=f"{SHOTS}/e_preview.png")
            st, r = await commit(pg)
            rec("E", "E3 commit with ambiguous row skipped", st == 200 and r["created"] == 3 and len(r["skipped"]) == 1, notes=f"HTTP {st} created={r['created']} dup={r['duplicates']} skipped={[s['horse_text'] for s in r['skipped']]}")
            await pg.wait_for_timeout(1500)
            # re-upload same file
            await goto(pg, "/imports")
            mp, rows, btn = await upload_and_check(pg)
            rec("E", "E4 re-upload same file: 3 rows 'already imported', Import 0", all("already imported" in rows[i] for i in (2, 3, 4)) and "Import 0" in btn, notes=f"{rows}; button='{btn}'")
            n_hist = DB.professional_history.count_documents({"findings": {"$regex": TAG}})
            rec("E", "E5 no duplicate history records after re-upload", n_hist == 3, notes=f"professional_history rows with tag={n_hist}")
            # resolve the ambiguous row to Clonea Machine and import it
            mp, rows, btn = await upload_and_check(pg, resolve=H["Clonea Machine"]["id"])
            st, r = await commit(pg)
            rec("E", "E6 ambiguous row resolved to Clonea Machine -> 1 created, 3 duplicates", st == 200 and r["created"] == 1 and r["duplicates"] == 3, notes=f"rows={rows}; HTTP {st} {r['created']}/{r['duplicates']}")
            await pg.wait_for_timeout(1500)
            dis = await pg.locator('[data-testid="visit-import-commit"]').is_disabled()
            bid = DB.visit_import_batches.find_one({"created_by": "demo_trainer"}, sort=[("created_at", -1)])["id"]
            rr = call("demo_trainer", "POST", f"/api/imports/visits/{bid}/commit", json={"mapping": {"horse": "Horse", "date": "Date", "findings": "Findings", "professional": "Practitioner"}, "profession": "chiropractor", "confirmations": {"5": H["Clonea Machine"]["id"]}})
            st, r = rr.status_code, rr.json()
            rec("E", f"E7 same resolved batch again (UI Import button disabled={dis}; API commit) -> 0 created", st == 200 and r["created"] == 0, notes=f"{r['created']}/{r['duplicates']}")
            c1, p1, se1 = seen("chiropractor"), seen("physio"), side_effects()
            exp = dict(zip(("Ardmore Lad", "Ardmore Rambler", "Ardmore Rocket", "Clonea Machine"), DATES))
            got = {n: (c1.get(H[n]["id"]) or {}).get("date") for n in exp}
            rec("E", "E8 chiropractor last-seen = imported date", got == exp, notes=f"{got}; Minella Machine chiro={c1.get(H['Minella Machine']['id'])}")
            rec("E", "E9 physio last-seen unaffected", all(p1.get(i) == p0.get(i) for i in ids), notes=f"physio after={ {H[n]['name']: p1.get(H[n]['id']) for n in H} }")
            rec("E", "E10 no Dailies appointment / portal job / Accounts charge created", se1 == se0, notes=f"before={se0} after={se1}")
            t = await picker_seen(b, H["Ardmore Lad"])
            rec("E", "E11 structured picker shows chiropractor last seen", "15 Nov" in t, notes=f"option text='{t}'")
            # chiropractor portal: create one job for Ardmore Lad today to see last-seen there
            call("demo_trainer", "POST", f"/api/channels/{cid('Work')}/structured", json={"client_id": f"AUDIT_{TAG}_job", "type": "chiropractor", "entries": [{"horse_id": H["Ardmore Lad"]["id"], "note": f"AUDIT {TAG} portal check", "values": {"status": "Requested", "date": today()}}]})
            await asyncio.sleep(2)
            cc, cp = await ctx_for(b, "audit_chiropractor")
            await goto(cp, "/")
            await cp.wait_for_timeout(1500)
            body = await cp.evaluate("document.body.innerText")
            i = body.find("Ardmore Lad")
            rec("E", "E12 chiropractor portal shows last seen 15 Nov (history) for Ardmore Lad", i >= 0 and "15 Nov" in body[i:i + 300], notes=body[i:i + 200].replace("\n", " | ") if i >= 0 else "horse not in portal")
            await cp.screenshot(path=f"{SHOTS}/e_chiro_portal.png")
            hh = call("demo_trainer", "GET", f"/api/horses/{H['Ardmore Lad']['id']}").json()
            tl = [e["summary"] + " @ " + e["occurred_at"][:10] for e in hh.get("timeline", []) if "imported" in e.get("summary", "")]
            rec("E", "E13 horse history has the imported visit with its original date", any("2026-11-15" in x for x in tl), notes=str(tl))
        except Exception as e:
            rec("E", "EXCEPTION", False, notes=repr(e)[:300])
            await pg.screenshot(path=f"{SHOTS}/e_exc.png")
        await b.close()
    print(table())
    open("/app/tests/browser_sync/results_import.md", "w").write(f"# Area E historical visit import ({today()}, tag {TAG})\n\nCSV `{CSV}`:\n```\n{open(CSV).read()}```\n\n" + table() + "\n")

if __name__ == "__main__":
    asyncio.run(main())
