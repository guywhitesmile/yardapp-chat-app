# Live-sync journeys for the job portals (vet, farrier, clipping, chiropractor, physio) with separate signed-in contexts:
# Henry (demo_trainer) Dailies + horse page + Accounts, staff (demo_barn_a) Dailies, the professional's portal.
import asyncio
import json
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import (DB, RESULTS, call, click_and_t0, ctx_for, fresh_horse, goto, open_cards, rec, structured, table, today,  # noqa: E402
                      wait_both, wait_text, SHOTS)

JOBS = {  # kind: (pro user, structured form, values, Dailies group, services card)
    "vet": ("audit_visiting_vet", "vet_board", {"procedure": "Bloods", "status": "Requested"}, "veterinary", None),
    "farrier": ("audit_farrier", "farrier", {"activity": "Front shoes", "status": "Requested"}, "services", "farrier-card"),
    "clipping": ("audit_clipper", "clipping", {"status": "Needs clipping", "clip": "Hunter"}, "services", "clipping-card"),
    "chiropractor": ("audit_chiropractor", "chiropractor", {"status": "Requested"}, "services", "chiropractor-card"),
    "physio": ("audit_physio", "physio", {"status": "Requested"}, "services", "physio-card"),
}
ONLY = sys.argv[1:] or list(JOBS)


def portal_row(kind, user, h):
    rows = [r for r in call(user, "GET", f"/api/portal/{kind}?date={today()}").json()["rows"] if h["name"] in r["horses"]]
    return rows[-1] if rows else None


async def journey(browser, kind):
    pro_user, form, values, group, card = JOBS[kind]
    T = today()
    h = fresh_horse("A")
    tag = f"T{int(time.time()) % 100000}"
    cx = []
    try:
        hc, henry = await ctx_for(browser, "demo_trainer")
        sc, staff = await ctx_for(browser, "demo_barn_a")
        pc, pro = await ctx_for(browser, pro_user)
        cx += [hc, sc, pc]
        hp = await hc.new_page()
        ap = await hc.new_page()
        await asyncio.gather(goto(henry, f"/dailies/c/{group}"), goto(staff, f"/dailies/c/{group}"), goto(pro, "/"),
                             goto(hp, f"/horses/{h['id']}"), goto(ap, "/accounts/day"))
        if card:
            for pg in (henry, staff):
                await pg.wait_for_selector(f'[data-testid="{card}"]', timeout=20000)
                await open_cards(pg, [card])
        await ap.wait_for_selector('[data-testid^="acct-toggle-"]', timeout=20000)
        await ap.wait_for_timeout(1500)
        for l in await ap.locator('[data-testid^="acct-toggle-"]').all():
            await l.click()
        try:
            await pro.wait_for_selector(f'[data-testid="{kind}-portal"]', timeout=15000); ok_portal = True
        except Exception:
            ok_portal = False
        rec(kind, "0 professional sees own portal only", ok_portal, notes=f"horse {h['name']} (barn A)")
        # (1) Henry's structured instruction in Work chat
        note = f"AUDIT {tag} instruction"
        r = structured("demo_trainer", form, [{"horse_id": h["id"], "note": note, "values": {**values, "date": T}}])
        t0 = time.time()
        rec(kind, "1 Henry structured instruction (Work chat API, same call as UI)", r.status_code == 200, notes=f"HTTP {r.status_code}")
        # (2) appears in the already-open portal
        tp = await wait_text(pro, note, t0)
        rec(kind, "2 instruction appears in open portal", tp is not None, notes=f"portal latency {tp}s")
        th, ts = await wait_both([henry, staff], h["name"], t0)
        rec(kind, "2b instruction visible in Henry/staff Dailies", th is not None and ts is not None, th, ts)
        row = portal_row(kind, pro_user, h)
        rid = row["row_id"]
        tid = f"{kind}-{rid}"
        await pro.screenshot(path=f"{SHOTS}/portal_{kind}.png")
        result_txt, notes_txt = f"AUDIT {tag} result", f"AUDIT {tag} notes"
        has_result = await pro.locator(f'[data-testid="{tid}-result-input"]').count() > 0
        if row.get("result_required"):
            # results pending first
            await pro.fill(f'[data-testid="{tid}-notes-input"]', notes_txt)
            t0, st = await click_and_t0(pro, f'[data-testid="{tid}-pending-btn"]', f"/portal/{kind}/done")
            pend_txt = "results pending" if not card else "Results pending"
            th, ts = await wait_both([henry, staff], pend_txt, t0)
            rec(kind, "3a 'Performed — results pending' state reaches Dailies", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}")
            n1, n2 = await wait_both([henry, staff], notes_txt, time.time(), 3)
            pn = await wait_text(pro, notes_txt, time.time(), 3)
            rec(kind, "3a pending notes shown (portal / Dailies)", pn is not None and n1 is not None and n2 is not None, notes=f"portal={pn is not None} henry={n1 is not None} staff={n2 is not None}")
            disabled = await pro.locator(f'[data-testid="{kind}-tick-{rid}"]').is_disabled()
            rec(kind, "3b tick blocked without result", disabled)
        if has_result:
            await pro.fill(f'[data-testid="{tid}-result-input"]', result_txt)
        if not row.get("result_required"):
            await pro.fill(f'[data-testid="{tid}-notes-input"]', notes_txt)
        t0, st = await click_and_t0(pro, f'[data-testid="{kind}-tick-{rid}"]', f"/portal/{kind}/done")
        want = result_txt if has_result else notes_txt
        th, ts = await wait_both([henry, staff], want, t0)
        rec(kind, "3-5 completion reaches Henry + staff Dailies (no refresh)", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}; looked for '{want}'")
        if card:
            tl = await wait_text(henry, "Done by", time.time(), 5)
            rec(kind, "4b 'Done by' label shown", tl is not None)
        # (6) horse page (already open, polls 15 s)
        thp = None
        while time.time() - t0 < 35:
            rt = await hp.evaluate("() => (document.querySelector('[data-testid=horse-recent]') || {}).innerText || ''")
            if "Done" in rt:
                thp = round(time.time() - t0, 1); break
            await asyncio.sleep(0.4)
        body = await hp.evaluate("document.body.innerText")
        rec(kind, "6 open horse page 'Recent activity' turns Done", thp is not None, thp, None, f"result text on horse page={want in body}; summary still says Requested={'Requested' in body}")
        # (7) accounts by day
        acc = call("demo_trainer", "GET", f"/api/accounts/day?date={T}").json()
        hits = []
        for s in acc["sections"]:
            js = json.dumps(s)
            if h["id"] in js or h["name"] in js:
                hits.append(s["key"])
        amounts = [j.get("amount") for s in acc["sections"] for j in s.get("jobs", []) if j.get("source", {}).get("row_id") == rid]
        if kind == "farrier":
            rec(kind, "7 Accounts: farrier never listed", not hits, notes=f"sections mentioning horse: {hits}")
        else:
            rec(kind, "7 Accounts: evidence, no invented price", bool(hits) and all(a is None for a in amounts), notes=f"sections {hits}, amounts {amounts}")
            ta = await wait_text(ap, h["name"], t0, 35)
            opened = await ap.evaluate("() => [...document.querySelectorAll('[data-testid^=acct-toggle-]')].filter(b => b.getAttribute('aria-expanded') === 'true').map(b => b.dataset.testid)")
            rec(kind, "7b open Accounts-by-day screen shows it", ta is not None, ta, None, f"open sections {opened}")
        # (8) duplicates
        n_plans = DB.plans.count_documents({"horse_id": h["id"]})
        d = call("demo_trainer", "GET", f"/api/dailies2?date={T}").json()
        n_rows = sum(1 for g in d["groups"].values() for x in g if h["name"] in x.get("horses", []))
        n_portal = len([r for r in call(pro_user, "GET", f"/api/portal/{kind}?date={T}").json()["rows"] if h["name"] in r["horses"]])
        rec(kind, "8 no duplicates", n_plans == 1 and n_rows == 1 and n_portal == 1, notes=f"plans={n_plans} dailies rows={n_rows} portal rows={n_portal}")
        # correction: untick then re-tick
        t0, st = await click_and_t0(pro, f'[data-testid="{kind}-tick-{rid}"]', f"/portal/{kind}/done")
        th, ts = await wait_both([henry, staff], want, t0, gone=True)
        rec(kind, "C1 untick removes completion from Dailies", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}")
        draft_kept = await pro.locator(f'[data-testid="{tid}-result-input"], [data-testid="{tid}-notes-input"]').count()
        if has_result:
            await pro.fill(f'[data-testid="{tid}-result-input"]', result_txt + " v2")
        else:
            await pro.fill(f'[data-testid="{tid}-notes-input"]', notes_txt + " v2")
        t0, st = await click_and_t0(pro, f'[data-testid="{kind}-tick-{rid}"]', f"/portal/{kind}/done")
        th, ts = await wait_both([henry, staff], want + " v2", t0)
        rec(kind, "C2 re-tick with corrected text reaches Dailies", st == 200 and th is not None and ts is not None, th, ts, f"HTTP {st}; inputs after untick={draft_kept}")
        acc = call("demo_trainer", "GET", f"/api/accounts/day?date={T}").json()
        n_acc = sum(1 for s in acc["sections"] for j in s.get("jobs", []) if j.get("source", {}).get("row_id") == rid)
        ev = DB.events.count_documents({"ref.id": rid, "type": f"{'vet' if kind == 'vet' else kind}.done"})
        rec(kind, "C3 after untick/re-tick: one accounts row", (n_acc == 1) if kind != "farrier" else n_acc == 0, notes=f"accounts rows={n_acc}, done events={ev}")
        if kind == "vet":
            await henry.screenshot(path=f"{SHOTS}/dailies_henry.png")
            await ap.reload(wait_until="load"); await ap.wait_for_timeout(2500)
            await ap.screenshot(path=f"{SHOTS}/accounts_day.png")
            await pro.click('[data-testid="vet-tab-treatments"]'); await pro.wait_for_timeout(2500)
            await pro.screenshot(path=f"{SHOTS}/portal_vet_treatments.png")
    except Exception as e:
        rec(kind, "EXCEPTION", False, notes=repr(e)[:300])
    finally:
        for c in cx:
            await c.close()


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for k in ONLY:
            await journey(b, k)
        await b.close()
    print(table())
    open(f"/app/tests/browser_sync/results_jobs_{'_'.join(ONLY)}.md", "w").write(table())

asyncio.run(main())
