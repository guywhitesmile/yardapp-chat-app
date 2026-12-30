"""T1: Going Racing edit in the phone UI + driver portal / dailies flow-through + locks. Audit env only."""
import asyncio, traceback
from playwright.async_api import async_playwright
from independent_browser import DB, context, go, TR
from test_journeys import call, structured, today, cid
from test_independent_portal_matrix import new_horse, json_ok
from test_structured_edit import declare

RES = []
def rec(n, ok, d=''):
    RES.append(ok); print(('PASS ' if ok else 'FAIL ') + n + (' :: ' + str(d) if d else ''), flush=True)

async def open_menu(p, mid):
    el = p.locator(f'#msg-{mid} [data-testid=msg-structured]').first
    await el.scroll_into_view_if_needed(); await el.dispatch_event('contextmenu')
    await p.get_by_test_id('message-menu').wait_for(timeout=5000)

async def save(p):
    async with p.expect_response(lambda r: '/structured' in r.url and r.request.method == 'PUT', timeout=20000) as ev:
        await p.get_by_test_id('structured-post').click()
    return await ev.value

def trip(hid):
    ts = json_ok(call(TR, 'GET', f'/api/portal/transport?date={today()}'))['trips']
    return next((t for t in ts if any(h['id'] == hid for h in t['horses'])), None)

async def main():
    a, b = new_horse(), new_horse()
    course = 'Fairyhouse'
    for h in (a, b): declare(h, course, today())
    staff = json_ok(call(TR, 'GET', '/api/portal/staff'))[:2]
    g = lambda h: {'horse_id': h['id'], 'race_date': today(), 'racecourse': course, 'staff_ids': [staff[0]['user_id']]}
    ch = cid('Racing') if DB.channels.find_one({'name': 'Racing'}) else cid('Work')
    m = json_ok(structured(TR, 'going_racing', [g(a), g(b)], channel='Racing' if DB.channels.find_one({'name': 'Racing'}) else 'Work'))
    json_ok(call('audit_driver', 'POST', '/api/portal/transport/tick', json={'date': today(), 'racecourse': course, 'kind': 'horse', 'id': a['id'], 'went': True}))
    async with async_playwright() as pw:
        br = await pw.chromium.launch(); ctx, p = await context(br, TR)
        try:
            await go(p, '/chat/' + ch); await p.get_by_test_id('structured-bar').wait_for(timeout=25000); await p.wait_for_timeout(1500)
            await open_menu(p, m['id']); await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('structured-sheet').wait_for(); await p.wait_for_timeout(1500)
            pa = await p.get_by_test_id(f'racing-horse-{a["id"]}').get_attribute('class'); pb = await p.get_by_test_id(f'racing-horse-{b["id"]}').get_attribute('class')
            rec('racing: sheet shows both horses selected', 'bg-[#1f3a2e]' in pa and 'bg-[#1f3a2e]' in pb)
            rec('racing: current staff shown', (staff[0].get('name') or '?') in await p.get_by_test_id('racing-staff').inner_text())
            await p.screenshot(path='/app/audit/t1_shots/racing_sheet.png')
            await p.get_by_test_id('racing-staff-field').click()
            await p.get_by_test_id('racing-staff-search').fill(staff[1]['name'][:4] if staff[1].get('name') else '')
            await p.get_by_test_id(f'racing-staff-option-{staff[1]["user_id"]}').click(); await p.wait_for_timeout(300)
            await p.get_by_test_id('racing-people-screen-done').click(); await p.wait_for_timeout(300)
            r = await save(p); rec('racing: staff edit PUT 200', r.status == 200, r.status)
            await p.wait_for_timeout(1500)
            card = p.locator(f'#msg-{m["id"]}')
            st = await card.get_by_test_id('msg-racing-staff').inner_text()
            rec('racing: card shows both staff + Edited', await card.get_by_test_id('msg-structured-edited').count() == 1 and all((s.get('name') or '').split(' ')[0] in st for s in staff), st)
            await card.screenshot(path='/app/audit/t1_shots/racing_card.png')
            t = trip(a['id'])
            rec('racing: driver portal staff updated, tick kept', t and {s['id'] for s in t['staff']} >= {s['user_id'] for s in staff} and next(h for h in t['horses'] if h['id'] == a['id']).get('went') is True,
                t and [s.get('name') for s in t['staff']])
            dd = json_ok(call(TR, 'GET', f'/api/dailies2?date={today()}'))
            hits = {t.get('racecourse'): [h.get('name') for h in t.get('horses') or [] if h.get('id') == a['id']] for t in dd.get('trips') or []}  # racing shows as trip cards
            hits = {k: v for k, v in hits.items() if v}
            rec('racing: dailies have horse a (racing/transport)', bool(hits), hits)
            # lock: remove ticked horse a
            await open_menu(p, m['id']); await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('structured-sheet').wait_for(); await p.wait_for_timeout(1200)
            await p.get_by_test_id(f'racing-horse-{a["id"]}').click(); await p.wait_for_timeout(200)
            r = await save(p); await p.wait_for_timeout(800)
            toast = await p.locator('[data-sonner-toast]').all_inner_texts()
            rec('racing lock: 409 + toast names horse', r.status == 409 and any(a['name'] in x for x in toast), toast)
        except Exception:
            traceback.print_exc(); rec('crash', False); await p.screenshot(path='/app/audit/t1_shots/racing_crash.png')
        # vet portal UI + horse profile quick look
        await ctx.close(); await br.close()
    print(f'RESULT {sum(RES)}/{len(RES)}')

asyncio.run(main())
raise SystemExit(0 if RES and all(RES) else 1)  # any failed check fails the suite
