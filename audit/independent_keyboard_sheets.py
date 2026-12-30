"""iPhone-style keyboard check for the structured sheets (fictional yardapp_audit data only).
The phone keyboard covers the bottom of the screen without resizing the page (as on iOS): simulated by a stand-in
visualViewport that shrinks by the keyboard's height while a text field is focused, animated, and optionally pans the page
like iOS does. Checks the field being typed in, and the name choices under it, are fully visible above the keyboard and the
sheet's buttons: Going Racing (driver, staff, note) with several horses, and Temperatures adding 4 horses in a row.
Exits 1 if any check fails. Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import os
import sys
from playwright.async_api import async_playwright
from independent_browser import DB, day, req, context, go, choose, pick_date

COURSE = "Gowran Park"
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
R = []
KB = """(() => {
  const fake = new EventTarget(); const H = () => window.innerHeight;
  Object.assign(fake, { offsetTop: 0, offsetLeft: 0, pageTop: 0, pageLeft: 0, width: window.innerWidth, height: H(), scale: 1 });
  Object.defineProperty(window, 'visualViewport', { get: () => fake, configurable: true });
  let target = H(), anim = 0, PAN = false;
  const fire = (t) => fake.dispatchEvent(new Event(t));
  const slide = (to) => { target = to; clearInterval(anim); let n = 0; const from = fake.height;
    anim = setInterval(() => { n++; fake.height = Math.round(from + (to - from) * n / 6); fire('resize'); if (n >= 6) { clearInterval(anim); pan(); } }, 50); };
  const pan = () => { if (!PAN || target === H()) { if (fake.offsetTop) { fake.offsetTop = 0; fire('scroll'); } return; }
    const e = document.activeElement; if (!e) return; const r = e.getBoundingClientRect();
    if (r.bottom > fake.offsetTop + fake.height) { fake.offsetTop = Math.min(H() - fake.height, Math.round(r.bottom - fake.height + 16)); fire('scroll'); } };
  const typing = (e) => e && e.matches && e.matches('input:not([type=checkbox]):not([type=radio]):not([type=button]), textarea');
  document.addEventListener('focusin', (e) => { if (typing(e.target)) setTimeout(() => slide(H() - window.__kbh), 30); });
  document.addEventListener('focusout', () => setTimeout(() => { if (!typing(document.activeElement)) slide(H()); }, 30));
  window.__pan = (v) => { PAN = v; };
})();"""
VIS = """(sel) => { const vv = window.visualViewport, top = vv.offsetTop, bottom = vv.offsetTop + vv.height;
  const panel = document.querySelector('[data-testid=structured-sheet] [data-testid=structured-panel]').getBoundingClientRect();
  const lo = Math.max(top, panel.top), hi = Math.min(bottom, panel.bottom);
  const els = [...document.querySelectorAll(sel)]; if (!els.length) return {n: 0, ok: false};
  const bad = els.filter(e => { const r = e.getBoundingClientRect(); return r.top < lo - 1 || r.bottom > hi + 1; });
  return {n: els.length, ok: bad.length === 0, hidden: bad.length, focused: els.includes(document.activeElement) || els.some(e => e.contains(document.activeElement)), kb: Math.round(vv.height), lo: Math.round(lo), hi: Math.round(hi)}; }"""


# the field (with the label just above it) sits at the top of the sheet's content, straight under the heading, and is fully visible
VIST = """(sel) => { const e = document.querySelector(sel); if (!e) return {ok: false, missing: sel};
  const panel = document.querySelector('[data-testid=structured-sheet] [data-testid=structured-panel]'), p = panel.getBoundingClientRect(), r = e.getBoundingClientRect();
  const vv = window.visualViewport, hi = Math.min(vv.offsetTop + vv.height, p.bottom);
  const lab = [...panel.querySelectorAll('[data-ya-label], label')].filter(l => { const t = l.getBoundingClientRect().top; return t <= r.top && r.top - t < 90; }).pop();
  const top = lab ? lab.getBoundingClientRect().top : r.top;
  const ok = top >= p.top - 1 && top - p.top <= 30 && r.bottom <= hi + 1;
  return {ok, fromTop: Math.round(top - p.top), bottom: Math.round(r.bottom), visibleTo: Math.round(hi), focused: document.activeElement === e}; }"""


def check(name, v):
    ok = bool(v and v.get("ok"))
    R.append(ok); print("PASS" if ok else "FAIL", name, v, flush=True)


def seed():
    t = day()
    base = DB.users.find_one({"user_id": "demo_staff_a"}, {"_id": 0})
    for i, nm in enumerate(("Aidan Walsh", "Aoife Brennan", "Ciara Lyons", "Dara Keane", "Fiona Nolan", "Grainne Shea", "Liam Casey", "Maeve Daly", "Rachel Hogan", "Sarah Quinn")):
        uid = f"audit_kb_staff_{i}"  # a realistic number of staff, so a one-letter search fills the list
        DB.users.update_one({"user_id": uid}, {"$set": {**base, "user_id": uid, "id": uid, "name": f"{nm} (fictional)", "email": f"{uid}@example.invalid"}}, upsert=True)
    hs = [req(ADMIN, "/api/horses", method="post", json={"name": f"AUDIT Keyboard {n}", "barn_id": "A"}) for n in ("Alpha", "Bravo", "Charlie", "Delta", "Echo")]
    for h in hs:
        DB.hri_declarations.insert_one({"key": f"{t}|{COURSE}|{h['name'].casefold()}", "date": t, "racecourse": COURSE, "horse_id": h["id"],
                                        "horse_name": h["name"], "active": True, "fixture": "audit", "off_time": "14:15"})
    return hs


async def both(p, tag, what, tid):
    """The box and its whole list of choices on screen above the keyboard and buttons (a long list may scroll inside itself)."""
    check(f"racing ({tag}): {what} box still visible with its choices open", await p.evaluate(VIS, f"[data-testid={tid}-search]"))
    check(f"racing ({tag}): {what} choices list fully above the keyboard and buttons", await p.evaluate(VIS, f"[data-testid={tid}-options]"))
    check(f"racing ({tag}): {what} first choice visible", await p.evaluate(VIS, f"[data-testid^={tid}-option-] >> nth=0") if False else await p.evaluate("(t) => { const e = document.querySelector(`[data-testid^=${t}-option-]`); const l = e.parentElement.getBoundingClientRect(), r = e.getBoundingClientRect(); return {ok: r.top >= l.top - 1 && r.bottom <= l.bottom + 1}; }", tid))
    n, sh, ch = await p.evaluate("(t) => { const l = document.querySelector(`[data-testid=${t}-options]`); return [l.children.length, l.scrollHeight, l.clientHeight]; }", tid)
    print("   ", what, "choices:", n, "list scrolls inside:" , sh > ch + 1)


async def settle(p, ms=1300):
    await p.wait_for_timeout(ms)


# a field on its own full screen: fully visible above the keyboard, and where it is (to check it never moves while typing)
VISF = """(sel) => { const e = document.querySelector(sel); if (!e) return {ok: false, missing: sel}; const vv = window.visualViewport, r = e.getBoundingClientRect();
  return {ok: r.top >= vv.offsetTop - 1 && r.bottom <= vv.offsetTop + vv.height + 1, top: Math.round(r.top), bottom: Math.round(r.bottom), visibleTo: Math.round(vv.offsetTop + vv.height), focused: document.activeElement === e}; }"""


async def steady(p, tag, what, sel, text):
    """Types letter by letter; the box must stay exactly where it is and in view the whole time."""
    tops = []
    for ch in text:
        await p.keyboard.type(ch); await p.wait_for_timeout(150); tops.append((await p.evaluate(VISF, sel)))
    move = max(t["top"] for t in tops) - min(t["top"] for t in tops)
    check(f"racing ({tag}): {what} stays still and in view while typing '{text}'", {"ok": move <= 1 and all(t["ok"] and t["focused"] for t in tops), "moved": move, "last": tops[-1]})


async def racing(b, hs, pan, w, h, kbh):
    c, p = await context(b, "demo_racing")
    await p.add_init_script(f"window.__kbh = {kbh};" + KB); await p.set_viewport_size({"width": w, "height": h})
    await go(p, "/chat/" + DB.channels.find_one({"name": "Racing"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
    await p.evaluate(f"window.__pan({'true' if pan else 'false'})")
    tag = f"{w}x{h} {'panned' if pan else 'fixed'}"
    await choose(p, "going_racing"); await pick_date(p, "racing-date"); await p.get_by_test_id("racing-course").select_option(COURSE)
    for h in hs:
        await p.get_by_test_id(f"racing-horse-{h['id']}").click()
    await p.get_by_test_id("racing-driver-field").click(); await settle(p, 120)  # start typing straight away, while the keyboard is still sliding up
    check(f"racing ({tag}): Driver opens its own screen, cursor in the box", {"ok": await p.get_by_test_id("racing-people-screen-title").inner_text() == "Driver" and await p.evaluate("() => document.activeElement?.dataset?.testid") == "racing-driver-search"})
    await steady(p, tag, "Driver box", "[data-testid=racing-driver-search]", "ai"); await settle(p)
    check(f"racing ({tag}): Driver box above the keyboard once it is up", await p.evaluate(VISF, "[data-testid=racing-driver-search]"))
    check(f"racing ({tag}): first driver choice above the keyboard", await p.evaluate(VISF, "[data-testid^=racing-driver-option-]"))
    await p.keyboard.press("Backspace"); await p.keyboard.press("Backspace")
    await p.keyboard.type("a"); await settle(p, 300)
    await p.locator("[data-testid^=racing-driver-option-]").first.click(); await settle(p)
    check(f"racing ({tag}): picking the driver moves on to Staff, keyboard still up", {"ok": await p.get_by_test_id("racing-people-screen-title").inner_text() == "Staff going" and await p.evaluate("() => document.activeElement?.dataset?.testid") == "racing-staff-search"})
    await steady(p, tag, "Staff box", "[data-testid=racing-staff-search]", "ao")
    for _ in range(2): await p.keyboard.press("Backspace")
    for letter in ("a", "c"):
        await p.keyboard.type(letter); await settle(p, 300)
        await p.locator("[data-testid^=racing-staff-option-]").first.click(); await settle(p, 300)
    chips = await p.locator("[data-testid^=racing-staff-remove-]").count()
    check(f"racing ({tag}): two staff picked, cursor still in the box", {"ok": chips == 2 and await p.evaluate("() => document.activeElement?.dataset?.testid") == "racing-staff-search", "chips": chips})
    check(f"racing ({tag}): Staff box still above the keyboard", await p.evaluate(VISF, "[data-testid=racing-staff-search]"))
    await p.get_by_test_id("racing-people-screen-done").click(); await settle(p, 800)
    check(f"racing ({tag}): Done goes back to the sheet showing driver and staff", {"ok": await p.get_by_test_id("racing-people-screen").count() == 0 and bool(await p.get_by_test_id("racing-driver-selected").inner_text()) and "," in await p.get_by_test_id("racing-staff").inner_text()})
    check(f"racing ({tag}): Post to Work there", {"ok": await p.get_by_test_id("structured-sheet-actions").count() == 1})
    sel = await p.evaluate("() => [...document.querySelectorAll('[data-testid^=racing-horse-]')].filter(b => b.className.includes('bg-[#1f3a2e] text-white')).length")
    check(f"racing ({tag}): selected horses kept", {"ok": sel == len(hs), "selected": sel})
    await p.get_by_test_id("structured-add-note").click(); await settle(p, 120)
    check(f"racing ({tag}): Add note opens its own screen, cursor in the box", {"ok": await p.evaluate("() => document.activeElement?.dataset?.testid") == "structured-note-input"})
    await steady(p, tag, "note box", "[data-testid=structured-note-input]", "leave by 9"); await settle(p)
    check(f"racing ({tag}): note box above the keyboard", await p.evaluate(VISF, "[data-testid=structured-note-input]"))
    await p.screenshot(path=f"/tmp/kb-racing-note-{w}-{int(pan)}.png")
    await p.get_by_test_id("racing-note-screen-done").click(); await settle(p, 800)
    check(f"racing ({tag}): note shown on the sheet", {"ok": "leave by 9" in await p.get_by_test_id("racing-note-field").inner_text()})
    await p.get_by_test_id("racing-note-field").click(); await settle(p)
    check(f"racing ({tag}): tapping the note again reopens it with the cursor", {"ok": await p.evaluate("() => document.activeElement?.value") == "leave by 9"})
    await p.get_by_test_id("racing-note-screen-done").click(); await settle(p, 600)
    await p.screenshot(path=f"/tmp/kb-racing-{w}-{int(pan)}.png")
    await c.close()


async def temperatures(b, hs, pan, w, h, kbh):
    c, p = await context(b, "demo_trainer")
    await p.add_init_script(f"window.__kbh = {kbh};" + KB); await p.set_viewport_size({"width": w, "height": h})
    await go(p, "/chat/" + DB.channels.find_one({"name": "Work"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
    await p.evaluate(f"window.__pan({'true' if pan else 'false'})")
    tag = f"{w}x{h} {'panned' if pan else 'fixed'}"
    await choose(p, "temperatures")
    for i, h in enumerate(hs[:4]):
        hp = p.get_by_placeholder("Search horses")
        await hp.click(); await hp.press_sequentially(h["name"].split()[-1], delay=60); await settle(p, 700)
        await p.get_by_test_id(f"structured-horse-option-{h['id']}").click(); await settle(p)
        check(f"temperatures ({tag}) horse {i + 1}: cursor in the temperature box, visible above the keyboard",
              await p.evaluate(VIST, "[data-testid=structured-temperature-input]"))
        await p.get_by_test_id("structured-temperature-input").fill("38.1")
        await p.get_by_test_id("structured-add-another").click(); await settle(p)  # with the number pad still up
        check(f"temperatures ({tag}) after adding horse {i + 1}: horse box visible", await p.evaluate(VIS, "[data-testid=structured-panel] input[placeholder='Search horses']"))
    await p.screenshot(path=f"/tmp/kb-temps-{w}-{int(pan)}.png")
    await c.close()


async def all_sheets(b, hs, pan, w, h, kbh):
    """Every structured input category: each typing field (and Add note) in turn at the top under the heading, Post still there."""
    c, p = await context(b, "demo_trainer")
    await p.add_init_script(f"window.__kbh = {kbh};" + KB); await p.set_viewport_size({"width": w, "height": h})
    await go(p, "/chat/" + DB.channels.find_one({"name": "Work"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
    await p.evaluate(f"window.__pan({'true' if pan else 'false'})")
    tag = f"{w}x{h} {'panned' if pan else 'fixed'}"
    types = ["peptizole", "antepsin", "oats_left", "temperatures", "antibiotics", "leavers"] + list(req("demo_trainer", "/api/structured/types")["forms"].keys())
    done = 0
    for typ in types:
        if typ in ("going_racing",):
            continue  # covered above with real declarations
        try:
            await choose(p, typ); await settle(p, 900)
            hp = p.get_by_placeholder("Search horses")
            if await hp.count():
                await hp.first.click(); await hp.first.press_sequentially(hs[0]["name"].split()[-1], delay=40); await settle(p, 700)
                await p.get_by_test_id(f"structured-horse-option-{hs[0]['id']}").click(); await settle(p)
                await p.evaluate("() => document.activeElement && document.activeElement.blur()"); await settle(p, 700)
            if await p.get_by_test_id("structured-add-details").count():
                await p.get_by_test_id("structured-add-details").click(); await settle(p, 300)
            if await p.get_by_test_id("structured-add-note").count():
                await p.get_by_test_id("structured-add-note").click(); await settle(p)
                await p.evaluate("() => document.activeElement && document.activeElement.blur()"); await settle(p, 700)
            ids = await p.evaluate("""() => [...document.querySelectorAll('[data-testid=structured-sheet] [data-testid=structured-panel] input:not([type=checkbox]):not([type=radio]):not([type=hidden]), [data-testid=structured-sheet] [data-testid=structured-panel] textarea')]
                .filter(e => e.offsetParent && !e.disabled && !e.readOnly && e.placeholder !== 'Search horses').map(e => e.dataset.testid).filter(Boolean)""")
            for tid in ids:
                await p.get_by_test_id(tid).first.click(); await settle(p)
                v = await p.evaluate(VIST, f"[data-testid={tid}]")
                v["ok"] = v.get("ok") and await p.get_by_test_id("structured-sheet-actions").count() == 1
                check(f"{typ} ({tag}): {tid} with its label at the top under the heading, visible, Post still there", v)
                await p.evaluate("() => document.activeElement && document.activeElement.blur()"); await settle(p, 700)
            check(f"{typ} ({tag}): footer back after the keyboard closes", {"ok": await p.get_by_test_id("structured-sheet-actions").count() == 1, "fields": len(ids)})
            done += 1
        except Exception as e:
            check(f"{typ} ({tag}) run", {"ok": False, "err": repr(e)[:300]})
        await p.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('ya_draft_structured:')).forEach(k => localStorage.removeItem(k))")
        await go(p, "/chat/" + DB.channels.find_one({"name": "Work"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
        await p.evaluate(f"window.__pan({'true' if pan else 'false'})")
    print(f"   {tag}: {done} categories checked of {len(types)}")
    await c.close()


async def main():
    hs = seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for (w, h, kbh) in ((390, 844, 336), (375, 667, 291), (430, 932, 346)):  # phone screens with their keyboard (+ suggestion bar) heights
            for pan in (False, True):
                for fn in (racing, temperatures) + ((all_sheets,) if w != 430 and not os.environ.get("KB_FIRST") else ()):  # KB_FIRST=1: Going Racing + Temperatures only
                    try:
                        await fn(b, hs, pan, w, h, kbh)
                    except Exception as e:
                        R.append(False); print("FAIL", fn.__name__, w, h, pan, repr(e)[:400])
        await b.close()
    print(f"KEYBOARD CHECKS {sum(R)} / {len(R)}")
    return 0 if R and all(R) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
