# Unsaved-work protection + connection loss/recovery in the vet portal while Henry keeps adding instructions
import asyncio
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import call, ctx_for, fresh_horse, goto, rec, structured, table, today, wait_text, RESULTS  # noqa: E402

VET = "audit_visiting_vet"


def add(h, proc="Bloods", note=None):
    r = structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "note": note, "values": {"procedure": proc, "status": "Requested", "date": today()}}])
    assert r.status_code == 200, r.text
    rows = [x for x in call(VET, "GET", f"/api/portal/vet?date={today()}").json()["rows"] if h["name"] in x["horses"]]
    return rows[-1]["row_id"], time.time()


async def val(pg, rid, f="result"):
    loc = pg.locator(f'[data-testid="vet-{rid}-{f}-input"]')
    return await loc.input_value() if await loc.count() else None


async def main():
    W = "drafts"
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pc, pro = await ctx_for(b, VET)
        A, B = fresh_horse("A"), fresh_horse("A")
        ra, _ = add(A, "Bloods", "AUDIT draft A")
        rb, _ = add(B, "X-ray", "AUDIT draft B")
        await goto(pro, "/")
        await pro.wait_for_selector(f'[data-testid="vet-{rb}-result-input"]', timeout=20000)
        sel = f'[data-testid="vet-{ra}-result-input"]'
        await pro.click(sel)
        await pro.keyboard.type("AUDIT typed ")
        C = fresh_horse("A")
        rc, t0 = add(C, "Tracheal wash", "AUDIT draft C")
        typed = "AUDIT typed "
        appeared = None
        while time.time() - t0 < 30:  # keep typing while the portal refreshes underneath
            await pro.keyboard.type("x")
            typed += "x"
            if await pro.locator(f'[data-testid="vet-row-{rc}"]').count():
                appeared = round(time.time() - t0, 1)
                break
            await asyncio.sleep(0.8)
        for _ in range(3):
            await pro.keyboard.type("y"); typed += "y"; await asyncio.sleep(0.3)
        va, vb, vc = await val(pro, ra), await val(pro, rb), await val(pro, rc)
        focus = await pro.evaluate("document.activeElement && document.activeElement.dataset.testid")
        rec(W, "new instruction auto-appears while vet types", appeared is not None, notes=f"{appeared}s")
        rec(W, "typed text intact on same row through auto-refresh", va == typed and not vb and not vc, notes=f"A='{va}' expected='{typed}' B='{vb}' C='{vc}'")
        rec(W, "focus kept in the textarea", focus == f"vet-{ra}-result-input", notes=f"active={focus}")
        await pro.fill(f'[data-testid="vet-{rb}-notes-input"]', "AUDIT B notes draft")
        # reload: drafts come back on the same rows
        await pro.reload(wait_until="load")
        early = await val(pro, ra)
        await pro.wait_for_selector(sel, timeout=20000)
        await pro.wait_for_timeout(3000)
        va2, vb2n, vc2 = await val(pro, ra), await val(pro, rb, "notes"), await val(pro, rc)
        rec(W, "drafts survive reload on same rows", va2 == typed and vb2n == "AUDIT B notes draft" and not vc2, notes=f"A='{va2}' Bnotes='{vb2n}' C='{vc2}' (immediately after reload A={early!r})")
        keys = await pro.evaluate("Object.keys(localStorage).filter(k => k.startsWith('ya_draft:'))")
        rec(W, "draft keys scoped per user+role+day+row", all(k.startswith(f"ya_draft:{VET}:") for k in keys) and len(keys) == 2, notes=str(keys))
        if "switch" in sys.argv:
            # another user in the same browser must not see them
            await pc.unroute("http://localhost:8030/**")

            async def as_henry(r):
                await r.continue_(headers={**r.request.headers, "x-audit-user": "demo_trainer"})
            await pc.route("http://localhost:8030/**", as_henry)
            hp = await pc.new_page()
            await goto(hp, "/portal/vet")
            try:
                await hp.wait_for_selector(f'[data-testid="vet-row-{ra}"]', timeout=15000)
                ha = await val(hp, ra)
                rec(W, "different user (Henry, same browser) does not get vet's draft", not ha, notes=f"Henry sees A result box='{ha}'")
            except Exception as e:
                rec(W, "different user (Henry, same browser) does not get vet's draft", False, notes=f"Henry /portal/vet not reachable: {str(e)[:80]}")
            await hp.close()
            await pc.unroute("http://localhost:8030/**")

            async def as_vet(r):
                await r.continue_(headers={**r.request.headers, "x-audit-user": VET})
            await pc.route("http://localhost:8030/**", as_vet)
        # connection loss and recovery
        await pro.reload(wait_until="load")
        await pro.wait_for_selector(sel, timeout=20000)
        await pc.set_offline(True)
        Dh = fresh_horse("A")
        rd, t0 = add(Dh, "Bloods", "AUDIT offline D")
        await pro.wait_for_timeout(12000)
        seen_offline = await pro.locator(f'[data-testid="vet-row-{rd}"]').count()
        await pro.click(sel); await pro.keyboard.type(" off")
        typed += " off"
        err = await pro.evaluate("() => Array.from(document.querySelectorAll('.error, [class*=\"error\"], [id*=\"error\"]')).map(e => e.textContent).join(' | ')")
        await pc.set_offline(False)
        t1 = time.time()
        back = await wait_text(pro, "AUDIT offline D", t1, 30)
        va3 = await val(pro, ra)
        rec(W, "offline: no new data, no crash", seen_offline == 0, notes=f"error text while offline: '{err[:120]}'")
        rec(W, "reconnect: catches up without manual refresh", back is not None, notes=f"{back}s after set_offline(False)")
        rec(W, "reconnect: typed text intact", va3 == typed, notes=f"'{va3}'")
        # complete with the draft and confirm the draft is cleared
        await pro.fill(f'[data-testid="vet-{ra}-result-input"]', "AUDIT final A")
        await pro.click(f'[data-testid="vet-tick-{ra}"]')
        await pro.wait_for_timeout(2500)
        keys = await pro.evaluate("Object.keys(localStorage).filter(k => k.startsWith('ya_draft:'))")
        rec(W, "draft cleared after completion", not any(ra in k for k in keys), notes=str(keys))
        # optimistic tick vs in-flight poll: re-read after 11 s, the row must still be done
        await pro.wait_for_timeout(11000)
        rec(W, "completed row stays done across next poll", await pro.locator(f'[data-testid="vet-done-{ra}"]').count() == 1)
        await b.close()
    print(table())
    open("/app/tests/browser_sync/results_drafts.md", "w").write(table())

asyncio.run(main())
