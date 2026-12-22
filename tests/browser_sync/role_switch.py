# Area B: identity switch in ONE browser context (vet -> farrier -> yard staff), stale drafts/outbox, live role change, revoke
import asyncio
import json
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import BE, DB, FE, call, cid, fresh_horse, rec, structured, table, today, SHOTS  # noqa: E402

WHO = {"u": "audit_visiting_vet"}


async def ls(page):
    return await page.evaluate("Object.keys(localStorage)")


async def body(page):
    return await page.evaluate("document.body.innerText")


async def reload(page, path="/"):
    await page.goto(FE + path, wait_until="load")
    await page.wait_for_timeout(5000)  # /me check + possible location.replace


async def main():
    T = today()
    h = fresh_horse("A")
    r = structured("demo_trainer", "vet_board", [{"horse_id": h["id"], "note": "AUDIT_B vet row", "values": {"procedure": "Bloods", "status": "Requested", "date": T}}])
    rid = [x for x in call("audit_visiting_vet", "GET", f"/api/portal/vet?date={T}").json()["rows"] if h["name"] in x["horses"]][-1]["row_id"]
    draft = f"AUDIT_B_DRAFT_{int(time.time())}"
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 390, "height": 844})

        async def route(rt):
            await rt.continue_(headers={**rt.request.headers, "x-audit-user": WHO["u"]})
        await ctx.route(f"{BE}/**", route)
        pg = await ctx.new_page()
        try:
            await reload(pg)
            await pg.wait_for_selector('[data-testid="vet-portal"]', timeout=20000)
            sel = f'[data-testid="vet-{rid}-result-input"]'
            await pg.fill(sel, draft)
            await pg.wait_for_timeout(1500)
            keys = [k for k in await ls(pg) if k.startswith("ya_draft")]
            rec("B", "B1 vet types unsaved result (draft kept locally)", bool(keys), notes=f"draft keys {keys[:2]}")
            # switch identity -> farrier
            WHO["u"] = "audit_farrier"
            await reload(pg)
            bt = await body(pg)
            far = await pg.locator('[data-testid="farrier-portal"]').count()
            vet = await pg.locator('[data-testid="vet-portal"]').count()
            keys2 = await ls(pg)
            rec("B", "B2 same context -> farrier: only farrier portal, no vet data/draft", far and not vet and draft not in bt and "AUDIT_B vet row" not in bt,
                notes=f"farrier-portal={far} vet-portal={vet} draft visible={draft in bt}; vet draft keys left in storage={[k for k in keys2 if 'audit_visiting_vet' in k]}")
            await reload(pg, "/portal/vet")
            bt = await body(pg)
            rec("B", "B2b farrier deep-links /portal/vet", not await pg.locator('[data-testid="vet-portal"]').count() and draft not in bt, notes=f"url={pg.url.replace(FE, '')}; vet-portal={await pg.locator('[data-testid=vet-portal]').count()}")
            # switch -> yard staff
            WHO["u"] = "demo_staff_a"
            await reload(pg)
            bt = await body(pg)
            portals = await pg.evaluate("[...document.querySelectorAll('[data-testid$=-portal]')].map(e=>e.dataset.testid)")
            rec("B", "B3 -> demo_staff_a: no portal, no draft, no Accounts", not portals and draft not in bt and "Accounts" not in bt, notes=f"portals={portals}; 'Accounts' in page={'Accounts' in bt}")
            await reload(pg, "/accounts/day")
            bt = await body(pg)
            api_acc = call("demo_staff_a", "GET", f"/api/accounts/day?date={T}").status_code
            rec("B", "B3b staff_a deep-links /accounts/day", api_acc == 403 and not await pg.locator('[data-testid^="acct-toggle-"]').count(), notes=f"API {api_acc}; page text '{bt[:100]!r}'")
            # outbox leak: barn_a queues offline, then the phone switches to staff_a
            WHO["u"] = "demo_barn_a"
            await reload(pg)  # account switch redirects to /
            await reload(pg, f"/chat/{cid('Work')}")
            await pg.wait_for_selector('[data-testid="composer-input"]', timeout=20000)
            q = f"AUDIT_B_QUEUED_{int(time.time())}"
            await ctx.set_offline(True)
            await pg.fill('[data-testid="composer-input"]', q)
            await pg.click('[data-testid="composer-send-btn"]')
            await pg.wait_for_timeout(1000)
            ob = await pg.evaluate("localStorage.getItem('ya_outbox')") or ""
            WHO["u"] = "demo_staff_a"
            await ctx.set_offline(False)
            await reload(pg)
            await pg.wait_for_timeout(6000)
            m = DB.messages.find_one({"text": q}, {"_id": 0, "author_id": 1})
            ob2 = await pg.evaluate("localStorage.getItem('ya_outbox')") or ""
            rec("B", "B4 queued offline msg of barn_a is NOT sent as staff_a after account switch", not (m and m.get("author_id") == "demo_staff_a"),
                notes=f"queued={q in ob}; after switch: DB author={m and m.get('author_id')}; still in outbox={q in ob2}")
            # role change while open (audit_clipper -> farrier -> back)
            WHO["u"] = "audit_clipper"
            await reload(pg)
            before = await pg.evaluate("[...document.querySelectorAll('[data-testid$=-portal]')].map(e=>e.dataset.testid)")
            rr = call("demo_admin_demo", "PATCH", "/api/users/audit_clipper/role", json={"role": "farrier"})
            await pg.wait_for_timeout(20000)
            mid = await pg.evaluate("[...document.querySelectorAll('[data-testid$=-portal]')].map(e=>e.dataset.testid)")
            await pg.evaluate("Object.defineProperty(document,'visibilityState',{value:'hidden',configurable:true});document.dispatchEvent(new Event('visibilitychange'));")
            await pg.evaluate("Object.defineProperty(document,'visibilityState',{value:'visible',configurable:true});document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'))")
            await pg.wait_for_timeout(5000)
            foc = await pg.evaluate("[...document.querySelectorAll('[data-testid$=-portal]')].map(e=>e.dataset.testid)")
            await reload(pg)
            aft = await pg.evaluate("[...document.querySelectorAll('[data-testid$=-portal]')].map(e=>e.dataset.testid)")
            rec("B", "B5 live role change clipper->farrier", rr.status_code == 200 and aft == ["farrier-portal"], notes=f"PATCH {rr.status_code}; before={before} after 20s idle={mid} after refocus={foc} after reload={aft}")
            call("demo_admin_demo", "PATCH", "/api/users/audit_clipper/role", json={"role": "clipper"})
            # revoke
            WHO["u"] = "audit_physio"
            await reload(pg)
            rv = call("demo_admin_demo", "PATCH", "/api/users/audit_physio", json={"active": False})
            api = call("audit_physio", "GET", f"/api/portal/physio?date={T}")
            await pg.wait_for_timeout(16000)
            live = await body(pg)
            await reload(pg)
            bt = await body(pg)
            await pg.screenshot(path=f"{SHOTS}/revoked.png")
            rec("B", "B6 revoke -> next API 403 'Account revoked', UI blocks", rv.status_code == 200 and api.status_code == 403 and "revoked" in api.text.lower() and not await pg.locator('[data-testid="physio-portal"]').count(),
                notes=f"API {api.status_code} {api.text[:60]}; open page after 16s still shows portal={'physio' in live.lower()}; after reload '{bt[:120]!r}'")
            rs = call("demo_admin_demo", "PATCH", "/api/users/audit_physio", json={"active": True})
            ok = call("audit_physio", "GET", f"/api/portal/physio?date={T}").status_code
            rec("B", "B7 restore", rs.status_code == 200 and ok == 200, notes=f"after restore API {ok}")
        except Exception as e:
            rec("B", "EXCEPTION", False, notes=repr(e)[:300])
            await pg.screenshot(path=f"{SHOTS}/b_exc.png")
        finally:
            call("demo_admin_demo", "PATCH", "/api/users/audit_clipper/role", json={"role": "clipper"})
            call("demo_admin_demo", "PATCH", "/api/users/audit_physio", json={"active": True})
        await b.close()
    print(table())
    open("/app/tests/browser_sync/results_role_switch.md", "w").write(f"# Area B role/account switch ({T})\n\n" + table() + "\n")

asyncio.run(main())
