"""T1: vet edit visible in vet portal UI, Henry's Dailies UI and the horse profile UI. Audit env only."""
import asyncio, traceback
from playwright.async_api import async_playwright
from independent_browser import DB, context, go, TR
from test_journeys import structured, today
from test_independent_portal_matrix import new_horse, json_ok
from test_structured_edit import put, vet

RES = []
def rec(n, ok, d=''):
    RES.append(ok); print(('PASS ' if ok else 'FAIL ') + n + (' :: ' + str(d) if d else ''), flush=True)

async def main():
    b = new_horse()
    m = json_ok(structured(TR, 'vet_board', [vet(b, 'Tracheal wash')]))
    json_ok(put(m['id'], 'vet_board', [vet(b, 'Scope')]))
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        ctx, p = await context(br, 'audit_visiting_vet')
        try:
            await go(p, '/portal/vet'); await p.wait_for_timeout(4000)
            await p.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false]').forEach(b => b.click())"); await p.wait_for_timeout(500)  # cards start closed
            body = await p.locator('#root').inner_text()
            seg = [l for l in body.split('\n') if b['name'] in l]
            idx = body.find(b['name'])
            rec('vet portal lists horse', idx >= 0, seg[:2])
            rec('vet portal: no Tracheal wash for horse', 'Tracheal wash' not in body or b['name'] not in body[body.find('Tracheal wash'):body.find('Tracheal wash') + 400])
            await p.screenshot(path='/app/audit/t1_shots/vet_portal.png')
        except Exception:
            traceback.print_exc(); rec('vet portal crash', False)
        await ctx.close()
        ctx, p = await context(br, TR)
        try:
            await go(p, '/horses/' + b['id']); await p.wait_for_timeout(4000)
            body = await p.locator('#root').inner_text()
            rec('horse profile shows Scope, not Tracheal wash', 'Scope' in body and 'Tracheal wash' not in body)
            await p.screenshot(path='/app/audit/t1_shots/horse_profile.png')
            await go(p, '/dailies/c/veterinary'); await p.wait_for_timeout(4000)
            await p.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false]').forEach(b => b.click())"); await p.wait_for_timeout(500)  # vet cards start closed
            body = await p.locator('#root').inner_text()
            i = body.find(b['name'])
            rec('dailies veterinary lists horse', i >= 0)
            near = body[max(0, i - 300): i + 300]
            rec('dailies: Scope near horse, no Tracheal wash', 'Scope' in near and 'Tracheal wash' not in near, near.replace('\n', ' | ')[:300])
        except Exception:
            traceback.print_exc(); rec('trainer crash', False)
        await ctx.close(); await br.close()
    print(f'RESULT {sum(RES)}/{len(RES)}')

asyncio.run(main())
raise SystemExit(0 if RES and all(RES) else 1)  # any failed check fails the suite
