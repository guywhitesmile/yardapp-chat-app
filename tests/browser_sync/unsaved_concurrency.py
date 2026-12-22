# Area C: unsaved typing in Dailies survives polling + concurrent changes; same-second actions on one row
import asyncio
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import D, DB, call, cid, ctx_for, fresh_horse, goto, rec, structured, table, today, SHOTS  # noqa: E402


async def val(page, tid):
    return await page.evaluate("(t) => { const e = document.querySelector(`[data-testid=\"${t}\"]`); return e ? e.value : null }", tid)


async def main():
    T = today()
    h = fresh_horse("A")
    r = structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": T, "last_date": D(2)}])
    print("structured resp keys", list(r.json().keys()), r.status_code)
    rk = [x for s in call("demo_trainer", "GET", f"/api/meds/day?date={T}").json()["sections"] for x in s["rows"] if x["horse"]["id"] == h["id"]][0]["row_key"]
    async with async_playwright() as p:
        b = await p.chromium.launch()
        bc, barn = await ctx_for(b, "demo_barn_a")
        try:
            await goto(barn, "/dailies/c/treatments/peptizole_starters")
            await barn.click(f'[data-testid="med-horse-{rk}"]'); await barn.wait_for_timeout(600)
            await barn.screenshot(path=f"{SHOTS}/c_open.png")
            print("sheet", await barn.locator("[data-testid=med-sheet]").count(), await barn.evaluate("[...document.querySelectorAll('[data-testid^=med-]')].map(e=>e.dataset.testid).slice(0,30)"))
            typed = "AUDIT_C reason being typed"
            await barn.click('[data-testid="med-reason"]')
            await barn.keyboard.type(typed, delay=20)
            amend_before = await val(barn, "med-amend-last")
            await barn.fill('[data-testid="med-amend-last"]', D(4))  # manager also edits the date field (unsaved)
            await barn.click('[data-testid="med-reason"]'); await barn.keyboard.press("End")
            await asyncio.sleep(5)
            ra = call("demo_trainer", "POST", f"/api/meds/courses/{r.json().get('entries', [{}])[0].get('instruction_id') or DB.treatment_instructions.find_one({'horse_id': h['id']})['id']}/amend", json={"start_date": T, "last_date": D(3)})
            await asyncio.sleep(25)
            await barn.keyboard.type(" more", delay=20)
            v_reason, v_last = await val(barn, "med-reason"), await val(barn, "med-amend-last")
            focus = await barn.evaluate("document.activeElement && document.activeElement.dataset.testid")
            sheet = await barn.locator('[data-testid="med-sheet"]').count()
            prog = await barn.evaluate(f"(document.querySelector('[data-testid=\"med-progress-{rk}\"]')||{{}}).innerText")
            rec("C", "C1 typed med-reason survives 30 s polling + Henry's amend of same course", v_reason == typed + " more" and focus == "med-reason" and sheet == 1,
                notes=f"amend HTTP {ra.status_code}; reason='{v_reason}'; focus={focus}; sheet open={sheet}")
            rec("C", "C1b unsaved date edit in sheet not overwritten", v_last == D(4), notes=f"before={amend_before} typed={D(4)} now={v_last}; row line behind sheet now '{prog}'")
            await barn.screenshot(path=f"{SHOTS}/c_sheet.png")
            await barn.keyboard.press("Escape")
            # composer typing while others post
            await goto(barn, f"/chat/{cid('Work')}")
            await barn.click('[data-testid="composer-input"]')
            await barn.keyboard.type("AUDIT_C composer draft", delay=20)
            for i in range(3):
                call("demo_trainer", "POST", f"/api/channels/{cid('Work')}/messages", json={"text": f"AUDIT_C Henry {i}", "client_id": f"AUDIT_C_{time.time()}_{i}"})
            await asyncio.sleep(12)
            cv = await val(barn, "composer-input")
            seen = await barn.evaluate("document.body.innerText.includes('AUDIT_C Henry 2')")
            rec("C", "C2 composer draft kept while 3 incoming messages render", cv == "AUDIT_C composer draft" and seen, notes=f"composer='{cv}' incoming shown={seen}")
            await barn.fill('[data-testid="composer-input"]', "")
        except Exception as e:
            rec("C", "EXCEPTION", False, notes=repr(e)[:300])
        await bc.close()
        await b.close()
    # same second: vet completes while Henry deletes the instruction message; and two vet taps with different results
    for scenario in ("vet_done_vs_henry_delete", "two_vet_results"):
        hh = fresh_horse("A")
        rr = structured("demo_trainer", "vet_board", [{"horse_id": hh["id"], "note": f"AUDIT_C {scenario}", "values": {"procedure": "Bloods", "status": "Requested", "date": T}}])
        mid = rr.json().get("message", {}).get("id") or rr.json().get("id")
        for _ in range(30):
            rows_ = [x for x in call("audit_visiting_vet", "GET", f"/api/portal/vet?date={T}").json()["rows"] if hh["name"] in x["horses"]]
            if rows_:
                break
            await asyncio.sleep(1)
        row = rows_[-1]
        done = lambda res: call("audit_visiting_vet", "POST", "/api/portal/vet/done", json={"date": T, "row_id": row["row_id"], "done": True, "result": res})
        if scenario == "vet_done_vs_henry_delete":
            a, d = await asyncio.gather(asyncio.to_thread(done, "AUDIT_C result"), asyncio.to_thread(call, "demo_trainer", "POST", f"/api/messages/{mid}/delete", json={"scope": "everyone"}))
            codes = f"vet done {a.status_code} {a.text[:80]}; delete {d.status_code} {d.text[:120]}"
        else:
            a, d = await asyncio.gather(asyncio.to_thread(done, "AUDIT_C result A"), asyncio.to_thread(done, "AUDIT_C result B"))
            codes = f"{a.status_code} {a.text[:60]} / {d.status_code} {d.text[:60]}"
        await asyncio.sleep(2)
        prow = [x for x in call("audit_visiting_vet", "GET", f"/api/portal/vet?date={T}").json()["rows"] if hh["name"] in x["horses"]]
        dl = call("demo_trainer", "GET", f"/api/dailies2?date={T}").json()
        drows = [x for g in dl["groups"].values() for x in g if hh["name"] in x.get("horses", [])]
        plan = DB.plans.find({"horse_id": hh["id"]}, {"_id": 0, "status": 1, "withdrawn": 1, "result": 1})
        ev = DB.events.count_documents({"horse_ids": hh["id"], "type": "vet.done"})
        rec("C", f"C3 same-second: {scenario}", len(prow) <= 1 and len(drows) <= 1 and ev <= 1,
            notes=f"{codes}; portal rows={[(x.get('done'), x.get('result')) for x in prow]}; dailies rows={len(drows)} {[x.get('status') for x in drows]}; plans={list(plan)}; vet.done events={ev}")
    print(table())
    open("/app/tests/browser_sync/results_unsaved_concurrency.md", "w").write(f"# Area C unsaved work + concurrency ({T})\n\n" + table() + "\n")

asyncio.run(main())
