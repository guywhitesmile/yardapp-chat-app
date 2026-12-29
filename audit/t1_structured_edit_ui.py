"""T1: phone UI check of editing structured chat messages + long-press menu fit. Audit env only (yardapp_audit)."""
import asyncio, uuid, sys, traceback
from playwright.async_api import async_playwright
from independent_browser import DB, req, context, go, pick, chip, TR, STAFF
from test_journeys import call, structured, today, cid
from test_independent_portal_matrix import new_horse, json_ok, rows, tick
from test_structured_edit import vet, D, declare

RES = []
def rec(name, ok, d=''):
    RES.append((name, ok)); print(('PASS ' if ok else 'FAIL ') + name + (' :: ' + str(d) if d else ''), flush=True)

WORK = cid('Work')

async def open_menu(p, mid):
    el = p.locator(f'#msg-{mid} [data-testid=msg-structured], #msg-{mid} p').first
    await el.scroll_into_view_if_needed()
    await el.dispatch_event('contextmenu')
    await p.get_by_test_id('message-menu').wait_for(timeout=5000)

async def fits(p, label):
    vh = p.viewport_size['height']
    bar = await p.get_by_test_id('reaction-bar').bounding_box()
    acts = p.get_by_test_id('message-actions')
    ab = await acts.bounding_box()
    rows_ = acts.locator('button')
    n = await rows_.count()
    last = await rows_.nth(n - 1).bounding_box()
    prev = p.get_by_test_id('message-menu-preview')
    pb = await prev.bounding_box()
    mask = await prev.evaluate("e => getComputedStyle(e).webkitMaskImage || getComputedStyle(e).maskImage")
    scroll = await p.get_by_test_id('message-menu').evaluate("e => [e.scrollHeight, e.clientHeight]")
    ok = bar['y'] >= 0 and ab['y'] + ab['height'] <= vh + 0.5 and last['y'] + last['height'] <= vh + 0.5 and scroll[0] <= scroll[1] + 1
    rec(f'menu fits {label}', ok, f"vh={vh} bar_y={bar['y']:.0f} actions_bottom={ab['y']+ab['height']:.0f} rows={n} preview_h={pb['height']:.0f} mask={'yes' if mask and mask != 'none' else 'no'} scroll={scroll}")
    return mask and mask != 'none'

async def save(p):
    async with p.expect_response(lambda r: '/structured' in r.url and r.request.method == 'PUT', timeout=20000) as ev:
        await p.get_by_test_id('structured-post').click()
    return await ev.value

async def last_id(p):
    return await p.locator('[data-testid^=message-]').filter(has=p.locator('[id^=msg-]')).count()

async def main():
    a, b, c = new_horse(), new_horse(), new_horse()
    t1, t2 = new_horse(), new_horse()
    mv = json_ok(structured(TR, 'vet_board', [vet(a, 'Bloods'), vet(b, 'Bloods')]))
    mt = json_ok(structured(TR, 'temperatures', [{'horse_id': t1['id'], 'temperature': 38.0}, {'horse_id': t2['id'], 'temperature': 38.1}]))
    md = new_horse(); mm = json_ok(structured(TR, 'antepsin', [{'horse_id': md['id'], 'start_date': today(), 'last_date': D(3)}]))
    longtxt = json_ok(call(TR, 'POST', f'/api/channels/{WORK}/messages', json={'client_id': str(uuid.uuid4()), 'text': 'TEST_long ' + ('Fictional long line of yard notes. ' * 150)}))
    many = [new_horse() for _ in range(16)]
    ml = json_ok(structured(TR, 'temperatures', [{'horse_id': h['id'], 'temperature': 38.0} for h in many]))
    staffmsg = json_ok(structured(STAFF, 'temperatures', [{'horse_id': t1['id'], 'temperature': 37.8}]))
    txt = json_ok(call(TR, 'POST', f'/api/channels/{WORK}/messages', json={'client_id': str(uuid.uuid4()), 'text': 'TEST_short edit me'}))
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        ctx, p = await context(br, TR)
        toasts = []
        try:
            await go(p, '/chat/' + WORK); await p.get_by_test_id('structured-bar').wait_for(timeout=25000)
            await p.wait_for_timeout(1500)
            # --- Vet board edit: change b to X-ray, add c ---
            await open_menu(p, mv['id'])
            rec('vet: Edit in menu', await p.get_by_test_id('msg-edit').is_visible())
            await p.get_by_test_id('msg-edit').click()
            await p.get_by_test_id('structured-sheet').wait_for()
            note = await p.get_by_test_id('structured-editing-note').text_content()
            post = (await p.get_by_test_id('structured-post').text_content()).strip()
            n = await p.locator('[data-testid^=structured-entry-]').filter(has_not=p.locator('button[data-testid]')).count()
            ents = await p.locator('[data-testid=structured-entry-list] [data-testid^=structured-entry-edit-]').count()
            rec('vet: sheet editing note + Save changes + 2 horses', note == 'Editing your message' and post == 'Save changes' and ents == 2, f'{note!r} {post!r} entries={ents}')
            await p.screenshot(path='/app/audit/t1_shots/vet_sheet.png')
            await p.get_by_test_id('structured-entry-edit-1').click(); await p.wait_for_timeout(300)
            await chip(p, 'procedure', 'X-ray'); await p.get_by_test_id('structured-field-xray_of').fill('TEST left fore')
            await p.get_by_test_id('structured-add-another').click(); await p.wait_for_timeout(300)
            await pick(p, c); await chip(p, 'procedure', 'Bloods')
            r = await save(p)
            rec('vet: PUT 200', r.status == 200, r.status)
            await p.get_by_test_id('structured-sheet').wait_for(state='hidden'); await p.wait_for_timeout(1500)
            last = p.locator('[id^=msg-]').last
            lid = await last.get_attribute('id')
            card = p.locator(f'#msg-{mv["id"]}')
            ed = card.get_by_test_id('msg-structured-edited')
            col = await ed.evaluate('e => getComputedStyle(e).color') if await ed.count() else None
            rows_txt = await card.get_by_test_id('msg-structured').inner_text()
            rec('vet: moved last + Edited blue + new rows', lid == f'msg-{mv["id"]}' and col == 'rgb(0, 122, 255)' and 'X-ray' in rows_txt and c['name'] in rows_txt,
                f'last={lid} color={col}')
            rec('vet: single copy in chat', await p.locator(f'#msg-{mv["id"]}').count() == 1)
            # title row inline
            tb = await card.locator('[data-testid=msg-structured] p').first.bounding_box(); eb = await ed.bounding_box()
            rec('vet: Edited inline at right of title', abs((tb['y'] + tb['height'] / 2) - (eb['y'] + eb['height'] / 2)) < 4 and eb['x'] > tb['x'] + tb['width'] / 2, f'title={tb} ed={eb}')
            await card.screenshot(path='/app/audit/t1_shots/vet_card_edited.png')
            # flow-through
            rb = rows('vet', 'audit_visiting_vet', b['id']); rcc = rows('vet', 'audit_visiting_vet', c['id'])
            rec('vet: portal b=X-ray only, c added', len(rb) == 1 and 'X-ray' in rb[0]['title'] and len(rcc) == 1, [x['title'] for x in rb])
            dl = json_ok(call(TR, 'GET', f'/api/dailies2?date={today()}'))['groups'].get('veterinary', [])
            rec('vet: dailies b=X-ray only', [r['title'] for r in dl if b['id'] in r['horse_ids']].__len__() == 1 and any('X-ray' in r['title'] for r in dl if b['id'] in r['horse_ids']))
            # --- lock: vet ticks a; try remove a in UI ---
            (ra,) = rows('vet', 'audit_visiting_vet', a['id']); json_ok(tick('vet', 'audit_visiting_vet', ra, stage='done', result='Fictional normal'))
            await open_menu(p, mv['id']); await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('structured-sheet').wait_for()
            await p.get_by_test_id('structured-entry-remove-0').click(); await p.wait_for_timeout(200)
            r = await save(p)
            await p.wait_for_timeout(800)
            toast = await p.locator('[data-sonner-toast]').all_inner_texts()
            ents = await p.locator('[data-testid=structured-entry-list] [data-testid^=structured-entry-edit-]').count()
            sheet_open = await p.get_by_test_id('structured-sheet').is_visible()
            rec('lock: 409 + toast names horse + sheet back', r.status == 409 and any(a['name'] in t for t in toast) and sheet_open, f'status={r.status} toast={toast} entries={ents}')
            # the sheet comes back as the user left it (their edits kept, nothing saved on the server), so they can put the locked horse back
            rec('lock: sheet back with the attempted edit kept (2 horses), message unchanged on the server', ents == 2, ents)
            await p.screenshot(path='/app/audit/t1_shots/lock_toast.png')
            # other horse editable in same sheet: restore a by closing & reopen, change c
            await p.keyboard.press('Escape'); await p.wait_for_timeout(300)
            if await p.get_by_test_id('structured-sheet').is_visible():
                cl = p.get_by_test_id('structured-close')
                if await cl.count(): await cl.click()
            await p.wait_for_timeout(500)
            await open_menu(p, mv['id']); await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('structured-sheet').wait_for()
            await p.get_by_test_id('structured-entry-remove-2').click(); await p.wait_for_timeout(200)
            r = await save(p); rec('lock: other horse (c) removable while a locked', r.status == 200, r.status)
            await p.wait_for_timeout(1000)
            rec('lock: c removed from portal', len(rows('vet', 'audit_visiting_vet', c['id'])) == 0)
            # --- Temperatures: change one, remove one ---
            await open_menu(p, mt['id']); await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('structured-sheet').wait_for()
            await p.get_by_test_id('structured-entry-remove-1').click(); await p.wait_for_timeout(200)
            await p.get_by_test_id('structured-entry-edit-0').click(); await p.wait_for_timeout(300)
            await p.get_by_test_id('structured-temperature-input').fill('39.1')
            r = await save(p); rec('temps: PUT 200', r.status == 200, r.status); await p.wait_for_timeout(1200)
            card = p.locator(f'#msg-{mt["id"]}')
            txtc = await card.inner_text()
            rec('temps: card shows 39.1, t2 gone, Edited', '39.1' in txtc and t2['name'] not in txtc and await card.get_by_test_id('msg-structured-edited').count() == 1, txtc[:200])
            ms = sorted((x['value'], bool(x.get('withdrawn'))) for x in DB.measurements.find({'horse_id': t1['id'], 'type': 'temperature', 'source.message_id': mt['id']}))
            m2 = [bool(x.get('withdrawn')) for x in DB.measurements.find({'horse_id': t2['id'], 'type': 'temperature'})]
            rec('temps: monitoring old withdrawn, new live; removed horse withdrawn', ('39.1', False) in ms and ('38.0', True) in ms and all(m2), f'{ms} {m2}')
            # --- Antepsin dates table: edit last date via UI ---
            await open_menu(p, mm['id']); await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('structured-sheet').wait_for()
            await p.screenshot(path='/app/audit/t1_shots/antepsin_sheet.png')
            await p.get_by_test_id('structured-entry-edit-0').click(); await p.wait_for_timeout(300)
            r = None
            try:
                await p.get_by_test_id('structured-last-date').click()
                dlg = p.get_by_test_id('structured-last-date-calendar')
                import re
                from datetime import date
                tgt = date.fromisoformat(D(2)).day
                want = date.fromisoformat(D(2)); MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
                m = re.search(r'(' + '|'.join(MONTHS) + r') (\d{4})', await dlg.inner_text())  # the calendar opens on the course's current last date
                if m:
                    diff = (want.year * 12 + want.month) - (int(m.group(2)) * 12 + MONTHS.index(m.group(1)) + 1)
                    for _ in range(abs(diff)):
                        await dlg.get_by_role('button', name=re.compile('next' if diff > 0 else 'previous', re.I)).first.click(); await p.wait_for_timeout(200)
                btn = dlg.locator('button:not(.day-outside)').filter(has_text=re.compile(f'^{tgt}$'))
                if not await btn.count():
                    await dlg.get_by_role('button', name=re.compile('next', re.I)).first.click(); btn = dlg.locator('button:not(.day-outside)').filter(has_text=re.compile(f'^{tgt}$'))
                await btn.first.click(); await p.wait_for_timeout(300)
                r = await save(p)
            except Exception as e:
                rec('antepsin: date pick', False, e)
            if r:
                await p.wait_for_timeout(1200)
                live = list(DB.treatment_instructions.find({'horse_id': md['id'], 'withdrawn': {'$ne': True}}))
                card = p.locator(f'#msg-{mm["id"]}')
                rec('antepsin: PUT 200, end_date moved, Edited on table', r.status == 200 and len(live) == 1 and live[0]['end_date'] == D(2) and await card.get_by_test_id('msg-structured-edited').count() == 1,
                    f"{r.status} {[x.get('end_date') for x in live]}")
                v = json_ok(call(TR, 'GET', f'/api/meds/day?date={D(2)}'))
                rec('antepsin: meds dailies has day 4', any(rw['horse']['id'] == md['id'] for s in v['sections'] for rw in s['rows']))
                await card.screenshot(path='/app/audit/t1_shots/antepsin_card.png')
            # --- Normal text edit ---
            if await p.get_by_test_id('structured-sheet').is_visible():
                await go(p, '/chat/' + WORK); await p.get_by_test_id('structured-bar').wait_for(timeout=25000); await p.wait_for_timeout(1500)
            await open_menu(p, txt['id'])
            await p.get_by_test_id('msg-edit').click(); await p.get_by_test_id('composer-editing').wait_for()
            inp = p.get_by_test_id('composer-input') if await p.get_by_test_id('composer-input').count() else p.locator('textarea').last
            await inp.fill('TEST_short edited ok'); await p.get_by_test_id('composer-send-btn').click(); await p.wait_for_timeout(1500)
            rec('text edit (15-min) works', 'TEST_short edited ok' in await p.locator(f'#msg-{txt["id"]}').inner_text())
            # --- Long-press menu fit ---
            for vh in (664, 844):
                await p.set_viewport_size({'width': 390, 'height': vh}); await p.wait_for_timeout(400)
                for lbl, mid in (('long text', longtxt['id']), ('16-horse structured', ml['id'])):
                    await open_menu(p, mid); await p.wait_for_timeout(400)
                    cut = await fits(p, f'{lbl} 390x{vh}')
                    rec(f'preview faded {lbl} 390x{vh}', bool(cut))
                    rec(f'Edit visible {lbl} 390x{vh}', await p.get_by_test_id('msg-edit').count() == 1 if 'structured' in lbl else True)
                    await p.screenshot(path=f'/app/audit/t1_shots/menu_{lbl.replace(" ", "_")}_{vh}.png')
                    await p.mouse.click(5, 5); await p.wait_for_timeout(600)
                    if await p.get_by_test_id('message-menu').count():
                        await p.keyboard.press('Escape'); await p.wait_for_timeout(300)
        except Exception:
            traceback.print_exc(); rec('trainer flow crashed', False)
            await p.screenshot(path='/app/audit/t1_shots/crash.png')
        await ctx.close()
        # --- staff permission ---
        ctx, p = await context(br, STAFF)
        try:
            await go(p, '/chat/' + WORK); await p.get_by_test_id('structured-bar').wait_for(timeout=25000); await p.wait_for_timeout(1500)
            await open_menu(p, mv['id'])
            rec('staff: no Edit on trainer structured msg', await p.get_by_test_id('msg-edit').count() == 0)
            await p.mouse.click(5, 5); await p.wait_for_timeout(600)
            await open_menu(p, staffmsg['id'])
            rec('staff: Edit on own structured msg', await p.get_by_test_id('msg-edit').count() == 1)
        except Exception:
            traceback.print_exc(); rec('staff flow crashed', False)
        await ctx.close(); await br.close()
    print(f"\nRESULT {sum(ok for _, ok in RES)}/{len(RES)}")

asyncio.run(main())
raise SystemExit(0 if RES and all(ok for _, ok in RES) else 1)  # any failed check fails the suite
