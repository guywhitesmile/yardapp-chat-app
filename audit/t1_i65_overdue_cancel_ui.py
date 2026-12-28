"""T1 iteration 65 UI: overdue supplier work cancelled -> banner only on its historical day; Henry reschedules/cancels vet work from Dailies. 390px, audit env."""
import asyncio, sys, json
sys.path.insert(0, '/app/audit')
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import DB, call, D, structured
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, PORTALS
from test_independent_post_corrections import outcome, dr, ch
R = []
SH = '/app/audit/t1_shots'
import os; os.makedirs(SH, exist_ok=True)
def check(n, ok, info=''):
    R.append(ok); print('PASS' if ok else 'FAIL', n, info, flush=True)

WHO = {'vet_board': 'vet', 'farrier': 'farrier', 'clipping': 'clipper', 'chiropractor': 'chiropractor', 'physio': 'physio'}
VAL = {'vet_board': {'procedure': 'Bloods'}, 'farrier': {'activity': 'Full set'}, 'clipping': {'clip': 'Trace'}, 'chiropractor': {}, 'physio': {}}
ST = {'clipping': 'Needs clipping'}

async def open_banner(p):
    ban = p.get_by_test_id('arrangement-changes')
    if not await ban.count(): return ''
    row = p.get_by_test_id('arrangement-changes-row')
    if await row.get_attribute('aria-expanded') == 'false': await row.click(); await p.wait_for_timeout(300)
    return await ban.inner_text()

async def expand_cards(p):
    await p.evaluate("() => document.querySelectorAll('[data-testid$=-toggle][aria-expanded=false]').forEach((b) => b.click())")
    await p.wait_for_timeout(500)

async def cards_text(p):
    return ' '.join(await p.locator('[data-testid^=vet-daily-], [data-testid$=-card], [data-testid^=category-section-]').all_inner_texts())

async def overflow(p):
    return await p.evaluate('() => document.documentElement.scrollWidth > window.innerWidth + 1')

async def main():
    seeded = {}
    for form in WHO:
        h = new_horse(); p_, u, _ = PORTALS[form]
        m = json_ok(structured(TRAINER, form, [{'horse_id': h['id'], 'values': {**VAL[form], 'status': ST.get(form, 'Requested'), 'date': D(-2)}}]))
        op = DB.operations.find_one({'horse_ids': h['id'], 'withdrawn': {'$ne': True}}, {'_id': 0})
        json_ok(outcome(op['id'], user=u, action='cancel', reason=f'AUDIT T1 {form} reason'))
        seeded[form] = (h, op, m, DB.users.find_one({'user_id': u}, {'_id': 0})['name'])
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TRAINER)
        for sec, forms in (('veterinary', ['vet_board']), ('services', ['farrier', 'clipping', 'chiropractor', 'physio'])):
            for d in (D(-2), D(0)):
                await go(p, f'/dailies/c/{sec}?date={d}'); await p.wait_for_timeout(3500)
                bt = await open_banner(p)
                await expand_cards(p)
                ct = await cards_text(p)
                for f in forms:
                    h, op, m, nm = seeded[f]
                    block = next((x for x in bt.split('\n\n') if h['name'] in x), '')
                    seg = bt[bt.find(h['name']):bt.find(h['name']) + 250] if h['name'] in bt else ''
                    want = f"Cancelled by {WHO[f]} · {nm} · AUDIT T1 {f} reason"
                    check(f'{sec} {d} {f}: banner lists cancellation', want in seg, seg.replace('\n', ' | ')[:200])
                    if d == D(0):
                        check(f'{sec} {d} {f}: banner says due date', 'due ' in seg, seg.replace('\n', ' | ')[:120])
                    check(f'{sec} {d} {f}: no work card for horse', h['name'] not in ct.replace(seg, ''))
                check(f'{sec} {d}: no horizontal overflow at 390', not await overflow(p))
                await p.screenshot(path=f'{SH}/i65_{sec}_{d}.png', quality=40, type='jpeg')
        # history preserved on horse profile
        for f, s in (('vet_board', 'veterinary'), ('farrier', 'care')):
            h, op, m, nm = seeded[f]
            await go(p, f"/horses/{h['id']}?s={s}"); await p.wait_for_timeout(3500)
            for tg in await p.locator('#root button[data-testid^=rec-card-][aria-expanded=false]').all():  # profile cards are closed by default
                await tg.click(); await p.wait_for_timeout(150)
            t = await p.locator('body').inner_text()
            check(f'profile {f}: original entry + cancellation reason shown', f'AUDIT T1 {f} reason' in t, t[:0])
            check(f'profile {f}: cancelled word shown', 'ancel' in t)
        await p.screenshot(path=f'{SH}/i65_profile_farrier.png', quality=40, type='jpeg')
        # Henry reschedules + cancels from his Veterinary Dailies (UI)
        h1, h2 = new_horse(), new_horse()
        structured(TRAINER, 'vet_board', [{'horse_id': x['id'], 'values': {'procedure': 'Bloods', 'status': 'Requested', 'date': D(0)}} for x in (h1, h2)])
        r1, = dr(h1, D(0)); r2, = dr(h2, D(0))
        await go(p, '/dailies/c/veterinary'); await p.wait_for_timeout(3500); await expand_cards(p)
        try:
            menu = p.get_by_test_id(f"vet-daily-bloods-{r1['row_id']}-menu")
            check('Henry vet row has OutcomeMenu', await menu.count() == 1)
            await menu.click(); await p.wait_for_timeout(300)
            await p.get_by_test_id(f"vet-daily-bloods-{r1['row_id']}-opt-reschedule").click(force=True)
            await p.get_by_test_id('outcome-dialog').wait_for()
            await p.get_by_test_id('outcome-date').fill(D(3))
            await p.get_by_test_id('outcome-reason').fill('AUDIT T1 Henry moved')
            await p.screenshot(path=f'{SH}/i65_resched_dialog.png', quality=40, type='jpeg')
            await p.get_by_test_id('outcome-save').click(); await p.wait_for_timeout(2500)
            menu2 = p.get_by_test_id(f"vet-daily-bloods-{r2['row_id']}-menu")
            await menu2.click(); await p.wait_for_timeout(300)
            await p.get_by_test_id(f"vet-daily-bloods-{r2['row_id']}-opt-cancel").click(force=True)
            await p.get_by_test_id('outcome-dialog').wait_for()
            await p.get_by_test_id('outcome-reason').fill('AUDIT T1 Henry cancelled')
            await p.get_by_test_id('outcome-save').click(); await p.wait_for_timeout(2500)
        except Exception as e:
            check('Henry UI outcome flow', False, str(e)[:200])
        await go(p, '/dailies/c/veterinary'); await p.wait_for_timeout(3500)
        bt = await open_banner(p); await expand_cards(p); ct = await cards_text(p)
        s1 = bt[bt.find(h1['name']):bt.find(h1['name']) + 200] if h1['name'] in bt else ''
        s2 = bt[bt.find(h2['name']):bt.find(h2['name']) + 200] if h2['name'] in bt else ''
        check('banner: rescheduled by Henry', 'Rescheduled to' in s1 and 'AUDIT T1 Henry moved' in s1 and 'by vet' not in s1, s1.replace('\n', ' | '))
        check('banner: cancelled by Henry', 'Cancelled by' in s2 and 'AUDIT T1 Henry cancelled' in s2 and 'by vet' not in s2, s2.replace('\n', ' | '))
        check('both leave today cards', h1['name'] not in ct.replace(s1, '').replace(s2, '') and h2['name'] not in ct.replace(s1, '').replace(s2, ''))
        check('today vet no overflow', not await overflow(p))
        await p.screenshot(path=f'{SH}/i65_vet_today_after_henry.png', quality=40, type='jpeg')
        await go(p, f'/dailies/c/veterinary?date={D(3)}'); await p.wait_for_timeout(3500); await expand_cards(p)
        check('rescheduled one appears on new date (Henry UI)', h1['name'] in await cards_text(p))
        check('cancelled one not on new date', h2['name'] not in await cards_text(p))
        pv = [x for x in json_ok(call('audit_visiting_vet', 'GET', f'/api/portal/vet?date={D(3)}'))['rows'] if h1['id'] in x['horse_ids']]
        check('vet portal API shows rescheduled one on new date', bool(pv))
        await c.close()
        c2, p2 = await context(b, 'audit_visiting_vet')
        await go(p2, f'/portal/vet?date={D(3)}'); await p2.wait_for_timeout(3500)
        await p2.evaluate("() => document.querySelectorAll('[aria-expanded=false]').forEach((b) => b.click())"); await p2.wait_for_timeout(500)
        check('vet portal UI shows rescheduled horse on new date', h1['name'] in await p2.locator('body').inner_text(), p2.url)
        await p2.screenshot(path=f'{SH}/i65_vet_portal_new_day.png', quality=40, type='jpeg')
        await c2.close(); await b.close()
    print(f'T1 I65 UI {sum(R)} / {len(R)}')

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
