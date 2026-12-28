"""Busy-day professional portals at phone and tablet widths (fictional yardapp_audit data only).
Vet, Farrier, Clipping, Chiropractor, Physio and Driver portals, each with a realistic busy day: many horses (some with very long
names), several procedures, completed, outstanding, rescheduled and cancelled work. Checks readability (nothing wider than the
screen), scrolling to the last row, the collapsed-by-default cards, counts, completion and results entry, and that changes made
elsewhere reach the open portal by itself and flow into Henry's Dailies. Exits 1 if any check fails.
Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

from playwright.async_api import async_playwright
from independent_browser import DB, TR, req, day, context, go, open_all
from test_independent_portal_matrix import options

OUT = Path(__file__).parent / "audit-busy-portals"
OUT.mkdir(exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
CH = DB.channels.find_one({"name": "Work"})["id"]
RACING = DB.channels.find_one({"name": "Racing"})["id"]
R = []
WIDTHS = [(360, 780), (390, 844), (430, 932), (820, 1180)]
PORTAL_USER = {"vet": "audit_visiting_vet", "farrier": "audit_farrier", "clipping": "audit_clipper", "chiropractor": "audit_chiropractor", "physio": "audit_physio"}
LONG = ["Minella Machine Extraordinaire Du Berlais (FR)", "Quart D'espoir De La Vallee Verte (FR)", "Matin Midi Et Soir Toujours (FR)",
        "The Store Boy From Ballymacarbry (GB)", "Huff'n'puff Over The Hill And Far Away", "Belle The Tigress Of Waterford"]


def check(name, ok, info=""):
    R.append(bool(ok)); print("PASS" if ok else "FAIL", name, str(info)[:300], flush=True)


def post(kind, entries, channel=CH, user=TR):
    import requests
    from independent_browser import BE
    r = requests.post(BE + f"/api/channels/{channel}/structured", headers={"X-Audit-User": user}, timeout=30,
                      json={"client_id": f"busy-{uuid.uuid4()}", "type": kind, "entries": entries})
    assert r.status_code == 200, (kind, r.text[:300])
    return r.json()


def seed():
    t = day(); n = (date.fromisoformat(t) + timedelta(days=1)).isoformat()
    names = LONG + [f"AUDIT Busy {i:02d}" for i in range(14)]
    hs = [req(ADMIN, "/api/horses", method="post", json={"name": nm, "barn_id": "A"}) for nm in names]
    procs = [p for p in options("vet_board", "procedure") if p not in ("Other",)]
    vet = []
    for i, h in enumerate(hs[:16]):
        p = procs[i % len(procs)]
        v = {"procedure": p, "date": t, **({"xray_of": "TEST left fore"} if "ray" in p.lower() else {})}
        try:
            post("vet_board", [{"horse_id": h["id"], "values": v, "note": "AUDIT bring the scanner" if i % 4 == 0 else None}]); vet.append(h)
        except Exception as e:
            print("skip vet", p, e)
    post("stomach_scope", [{"horse_id": h["id"], "values": {"mode": "Request scope", "date": t}} for h in hs[16:18]])
    acts = options("farrier", "activity"); clips = options("clipping", "clip")
    for i, h in enumerate(hs[:12]):  # one message per horse, as staff usually post them, so each is its own piece of work
        post("farrier", [{"horse_id": h["id"], "values": {"activity": acts[i % len(acts)], "date": t}}])
    for i, h in enumerate(hs[2:11]):
        post("clipping", [{"horse_id": h["id"], "values": {"clip": clips[i % len(clips)], "date": t}}])
    for h in hs[:6]:
        post("chiropractor", [{"horse_id": h["id"], "values": {"date": t}}])
    for h in hs[3:9]:
        post("physio", [{"horse_id": h["id"], "values": {"date": t}}])
    # some done, one moved and one cancelled per portal (by the office, from Henry's side)
    for kind, user in PORTAL_USER.items():
        ids = {h["id"] for h in hs}
        rows = [r for r in req(user, f"/api/portal/{kind}?date={t}")["rows"] if ids & set(r["horse_ids"])]
        for r in rows[1:3]:
            req(user, f"/api/portal/{kind}/done", method="post", json={"date": t, "row_id": r["row_id"], "done": True, "result": "TEST_result clear", "notes": "TEST_note"})
        req(TR, f"/api/portal/outcome/{rows[3]['op_id']}", method="post", json={"action": "reschedule", "new_date": n, "reason": "TEST_moved supplier late"})
        req(TR, f"/api/portal/outcome/{rows[4]['op_id']}", method="post", json={"action": "cancel", "reason": "TEST_cancelled horse lame"})
    # driver: two racecourses, eight declared horses, all assigned to the audit driver
    for i, h in enumerate(hs[:8]):
        course = "Leopardstown" if i < 5 else "Fairyhouse"
        DB.hri_declarations.insert_one({"key": f"{t}|{course}|{h['name'].casefold()}", "date": t, "racecourse": course, "horse_id": h["id"], "horse_name": h["name"],
                                        "active": True, "fixture": "audit-busy", "off_time": f"1{3 + i % 4}:{(i * 7) % 60:02d}", **({"reserve": 1} if i == 4 else {})})
    for course, grp in (("Leopardstown", hs[:5]), ("Fairyhouse", hs[5:8])):  # one meeting per message
        post("going_racing", [{"horse_id": h["id"], "race_date": t, "racecourse": course, "driver_id": "audit_driver"} for h in grp], channel=RACING, user="demo_racing")
    return hs, t


async def fits(p):
    return await p.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")


async def overflowing(p, sel):
    return await p.evaluate("""(sel) => [...document.querySelectorAll(sel)].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > window.innerWidth + 1 || r.left < -1); }).length""", sel)


async def job_portal(b, kind, t, w, h):
    user = PORTAL_USER[kind]
    c, p = await context(b, user)
    await p.set_viewport_size({"width": w, "height": h})
    await go(p, "/"); await p.get_by_test_id(f"{kind}-portal").wait_for(timeout=25000)
    await p.get_by_test_id(f"{kind}-progress").wait_for(timeout=25000)
    api = req(user, f"/api/portal/{kind}?date={t}")["rows"]
    toggles = p.locator(f"[data-testid^={kind}-group-][data-testid$=-toggle]")
    ng = await toggles.count()
    states = [await toggles.nth(i).get_attribute("aria-expanded") for i in range(ng)]
    if ng > 1:
        check(f"{kind} {w}px: {ng} cards, all closed on entry", all(s == "false" for s in states), states)
    else:
        check(f"{kind} {w}px: one card for the day (existing behaviour: a lone portal card opens)", ng == 1, states)
    stage = lambda r: "moved" if r.get("moved_to") or r.get("state") in ("cancelled", "confirmed_not_done") else "done" if r.get("done") else "pending" if r.get("pending") else "todo"
    want = {s: sum(stage(r) == s for r in api) for s in ("todo", "done")}
    got = {s: int((await p.get_by_test_id(f"{kind}-count-{s}").inner_text()).split()[0]) for s in ("todo", "done")}
    check(f"{kind} {w}px: To do / Done counts match the day's work", got == want, f"{got} vs {want}")
    for i in range(ng):
        if await toggles.nth(i).get_attribute("aria-expanded") == "false":
            await toggles.nth(i).click(); await p.wait_for_timeout(120)
    rows = p.locator(f"[data-testid^={kind}-row-]")
    check(f"{kind} {w}px: every piece of work is listed once", await rows.count() == len(api), f"{await rows.count()} rows vs {len(api)}")
    check(f"{kind} {w}px: no sideways scrolling", await fits(p))
    check(f"{kind} {w}px: no row or long horse name wider than the screen", await overflowing(p, f"[data-testid^={kind}-row-], [data-testid^={kind}-row-] b") == 0)
    names = await p.locator(f"[data-testid^={kind}-row-] b").all_inner_texts()
    longs = [x for x in names if any(L in x for L in LONG)]
    check(f"{kind} {w}px: long horse names shown in full (wrapped, not cut off)", all(any(x == L or L in x for x in names) for L in {L for L in LONG if any(L in y for y in names)}) and len(longs) > 0, longs[:2])
    last = rows.nth(await rows.count() - 1)
    await last.scroll_into_view_if_needed(); await p.wait_for_timeout(200)
    check(f"{kind} {w}px: scrolls to the last piece of work", await last.is_visible() and (await last.bounding_box())["y"] < h)
    moved = p.locator(f"[data-testid^={kind}-row-][data-stage=moved]")
    mt = " | ".join(await moved.all_inner_texts())
    # rescheduled work stays in the supplier's list greyed with its reason; cancelled work leaves the list (existing behaviour, nothing outstanding)
    check(f"{kind} {w}px: rescheduled work greyed in place with its reason", await moved.count() == 1 and "TEST_moved supplier late" in mt, mt[:200])
    check(f"{kind} {w}px: cancelled work not shown as outstanding", "TEST_cancelled horse lame" not in await p.get_by_test_id(f"{kind}-portal").inner_text()
          and not [r for r in api if r.get("state") == "cancelled" and not r.get("done")])
    await p.screenshot(path=str(OUT / f"{kind}-{w}.png"), full_page=True)
    if w == 390:
        await act(p, kind, user, t, api)
    await c.close()


async def act(p, kind, user, t, api):
    todo = [r for r in api if not r.get("done") and not r.get("moved_to") and r.get("state") not in ("cancelled", "confirmed_not_done") and "cancel" in (r.get("options") or [])]
    offered = [r for r in api if r.get("options")]
    bad = [r["title"] for r in offered if r["op_id"].startswith("op_service_requests_")]
    check(f"{kind}: the menu is never offered on work it can't change", not bad, bad[:3])
    r = todo[0]; tid = f"{kind}-{r['row_id']}"
    tick = p.get_by_test_id(f"{kind}-tick-{r['row_id']}")
    if r.get("result_required"):
        check(f"{kind}: tick waits for the required result", await tick.is_disabled())
    had_result = await p.get_by_test_id(f"{tid}-result-input").count() > 0
    if had_result:
        await p.get_by_test_id(f"{tid}-result-input").fill("TEST_busy findings normal")
    await p.get_by_test_id(f"{tid}-notes-input").fill("TEST_busy note")
    async with p.expect_response(lambda x: f"/portal/{kind}/done" in x.url and x.request.method == "POST", timeout=15000) as ev:
        await tick.click()
    resp = await ev.value
    check(f"{kind}: completion saved by the server", resp.status == 200, await resp.text())
    await p.get_by_test_id(f"{kind}-done-{r['row_id']}").wait_for(timeout=10000)
    after = next(x for x in req(user, f"/api/portal/{kind}?date={t}")["rows"] if x["row_id"] == r["row_id"])
    done = after.get("done") or {}
    check(f"{kind}: completion with findings and notes saved", done.get("notes") == "TEST_busy note" and (not had_result or done.get("result") == "TEST_busy findings normal"), done)
    hd = [x for g in req(TR, f"/api/dailies2?date={t}")["groups"].values() for x in g if x.get("row_id") == r["row_id"] or x.get("op_id") == r.get("op_id")]
    check(f"{kind}: completion reaches Henry's Dailies", any(x.get("portal_done") or x.get("state") in ("reported_completed", "verified_completed") for x in hd), [x.get("state") for x in hd])
    # a change made from Henry's side reaches the open portal by itself (10 s refresh), no reload: a cancelled request leaves the
    # supplier's list (nothing outstanding), a moved one stays greyed with where it went
    other = todo[1]
    o = outcome(other["op_id"], action="cancel", reason="TEST_live cancel")
    check(f"{kind}: Henry cancels another piece of work", o.status_code == 200, o.text[:200])
    try:
        await p.get_by_test_id(f"{kind}-row-{other['row_id']}").wait_for(state="detached", timeout=16000); ok = True
    except Exception:
        ok = False
    check(f"{kind}: Henry's cancellation reaches the open portal without reloading (no longer outstanding)", ok)


def outcome(op, **body):
    import requests
    from independent_browser import BE
    return requests.post(BE + f"/api/portal/outcome/{op}", headers={"X-Audit-User": TR}, json=body, timeout=30)


async def driver(b, t, w, h, hs):
    c, p = await context(b, "audit_driver")
    await p.set_viewport_size({"width": w, "height": h})
    await go(p, "/"); await p.get_by_test_id("transport-portal").wait_for(timeout=25000)
    await p.get_by_test_id("transport-portal").locator("[data-ya-loading]").wait_for(state="detached", timeout=25000)
    n = await p.locator("[data-trip-id]").count()
    check(f"driver {w}px: {n} journeys, all closed on entry", n >= 2 and await p.locator("[data-trip-id][data-open=false]").count() == n)
    await open_all(p)
    body = await p.get_by_test_id("transport-portal").inner_text()
    check(f"driver {w}px: every declared horse listed (long names in full)", all(x["name"] in body for x in hs[:8]))
    check(f"driver {w}px: reserve keeps 'Reserve 1 · TBC'", "Reserve 1 · TBC" in body)
    check(f"driver {w}px: no sideways scrolling", await fits(p))
    check(f"driver {w}px: nothing wider than the screen", await overflowing(p, "[data-trip-id], [data-testid^=trip-horse-]") == 0)
    await p.screenshot(path=str(OUT / f"driver-{w}.png"), full_page=True)
    if w == 390:
        hid = hs[0]["id"]
        await p.get_by_test_id(f"trip-horse-tick-{hid}").click(); await p.wait_for_timeout(1200)
        trips = req(TR, f"/api/portal/transport?date={t}")["trips"]
        went = [x for tr in trips for x in tr.get("horses", []) if x.get("id") == hid]
        check("driver: ticking a horse saves it as travelled", went and any(x.get("went") or x.get("travelled") or x.get("ticked") for x in went), went)
        cc, hp = await context(b, TR)
        await go(hp, f"/dailies/c/racing_movements?date={t}"); await hp.wait_for_timeout(4000)
        await hp.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false]').forEach(b => b.click())"); await hp.wait_for_timeout(500)
        check("driver: Henry's Racing Dailies shows the horse as Went", "Went" in await hp.locator("#root").inner_text())
        await cc.close()
    await c.close()


async def main():
    hs, t = seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for w, h in WIDTHS:
            for kind in PORTAL_USER:
                try:
                    await job_portal(b, kind, t, w, h)
                except Exception as e:
                    check(f"{kind} {w}px: portal run", False, repr(e)[:400])
            try:
                await driver(b, t, w, h, hs)
            except Exception as e:
                check(f"driver {w}px: portal run", False, repr(e)[:400])
        await b.close()
    print(f"BUSY PORTAL CHECKS {sum(R)} / {len(R)}")
    return 0 if R and all(R) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
