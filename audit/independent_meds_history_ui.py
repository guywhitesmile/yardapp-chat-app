"""Historical medication courses in the horse profile, rendered at 390px and 820px (fictional yardapp_audit data only).
Peptizole, Antepsin and Other Medication: upcoming, running, finished, cancelled, needs-clarification and several courses of the
same medication, with confirmed (and not-given) administrations. Checks every card and dose list starts closed, each course shows
its own dates, status and confirmed count, and the opened day list shows the real administrations with dates, tubes, who and when.
Exits 1 if any check fails. Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import sys
import uuid
from datetime import date, timedelta

import requests
from playwright.async_api import async_playwright
from independent_browser import BE, DB, RESULT, TR, STAFF, context, go, day, horse, record
from test_journeys import structured


def D(n):
    return (date.fromisoformat(day()) + timedelta(days=n)).isoformat()


def dm(iso):
    d = date.fromisoformat(iso[:10]); return f"{d.day} {d.strftime('%b')}"


def dmy(iso):
    d = date.fromisoformat(iso[:10]); return f"{d.day}/{d.month}/{d.year}"


def api(user, method, path, **kw):
    r = requests.request(method, BE + path, headers={"X-Audit-User": user}, timeout=30, **kw)
    assert r.status_code == 200, (path, r.status_code, r.text[:300])
    return r.json()


def course(h, start, typ=None, product=None):
    q = {"horse_id": h["id"], "start_date": start, "withdrawn": {"$ne": True}}
    if typ:
        q["course.type"] = typ
    if product:
        q["product"] = product
    return DB.treatment_instructions.find_one(q, {"_id": 0})


def give(ins, d, status="given", **kw):
    return api(STAFF, "POST", "/api/meds/confirm", json={"client_id": f"med-{uuid.uuid4()}", "instruction_id": ins["id"], "date": d, "status": status,
                                                        "administered_at": f"{d}T08:30:00+00:00", **({"reason": "AUDIT horse off feed"} if status == "not_given" else {}), **kw})


def seed():
    h = horse()
    s = lambda kind, **e: structured(TR, kind, [{"horse_id": h["id"], **e}])
    for a, b in ((-12, -6), (-1, 3), (5, 8)):
        assert s("peptizole", start_date=D(a), last_date=D(b)).status_code == 200
    for a, b in ((-2, 2), (10, 13)):
        assert s("antepsin", start_date=D(a), last_date=D(b)).status_code == 200
    assert s("other_medication", values={"product": "AUDIT Danilon", "start": D(-1), "last": D(1), "frequency": "twice daily", "dose": "1 sachet", "status": "Started"}).status_code == 200
    assert s("other_medication", values={"product": "AUDIT Bute", "start": D(0), "last": D(4), "frequency": "when needed", "status": "Instructed"}).status_code == 200
    pf, pr, pu = (course(h, D(a), "peptizole") for a in (-12, -1, 5))
    ar, ac = (course(h, D(a), "antepsin") for a in (-2, 10))
    dn, bu = course(h, D(-1), product="AUDIT Danilon"), course(h, D(0), product="AUDIT Bute")
    log = {}
    for d in (D(-12), D(-11), D(-10)):
        give(pf, d, tubes=1)
    give(pf, D(-9), status="not_given")
    give(pr, D(-1), tubes=2)
    give(ar, D(-2)); give(ar, D(-1))
    give(dn, D(-1), dose=1); give(dn, D(-1), dose=2)
    api(TR, "POST", f"/api/meds/courses/{ac['id']}/cancel", json={"reason": "AUDIT vet stopped antepsin"})
    log.update(pf=pf, pr=pr, pu=pu, ar=ar, ac=ac, dn=dn, bu=bu)
    return h, log


async def card(p, name):
    t = p.locator("#root [data-testid^=rec-card-][data-testid$=-toggle]").filter(has_text=name).first
    return t, (await t.get_attribute("data-testid"))[:-7]


async def open_card(p, tid):
    t = p.get_by_test_id(f"{tid}-toggle")
    if await t.get_attribute("aria-expanded") != "true":
        await t.click(); await p.wait_for_timeout(250)
    return p.get_by_test_id(f"{tid}-body")


async def course_text(p, ins_id):
    return (await p.get_by_test_id(f"rec-med-{ins_id}").inner_text()).replace("\n", " | ")


async def days_shown(p, ins_id):
    return await p.locator(f"[data-testid^=course-day-{ins_id}-]").count()


async def check_width(b, h, c, w):
    ctx, p = await context(b, TR)
    await p.set_viewport_size({"width": w, "height": 900})
    await go(p, f"/horses/{h['id']}?s=medication"); await p.locator("#root").get_by_test_id("horse-view-medication").wait_for(timeout=20000); await p.wait_for_timeout(1500)
    toggles = p.locator("#root [data-testid^=rec-card-][data-testid$=-toggle]")
    names = [(await toggles.nth(i).inner_text()).split("\n")[0] for i in range(await toggles.count())]
    states = [await toggles.nth(i).get_attribute("aria-expanded") for i in range(await toggles.count())]
    record(f"{w}px cards for Peptizole, Antepsin and each other medication", {"Peptizole", "Antepsin", "AUDIT Danilon", "AUDIT Bute"} <= set(names), str(names))
    record(f"{w}px every card closed on entry", states and all(s == "false" for s in states), str(states))
    record(f"{w}px running medication listed first", set(names[:2]) <= {"Peptizole", "Antepsin", "AUDIT Danilon"}, str(names))
    _, pt = await card(p, "Peptizole"); head = await p.get_by_test_id(f"{pt}-toggle").inner_text()
    record(f"{w}px Peptizole card: 3 courses, flagged Running", "3 records" in head and "Running" in head, head.replace("\n", " | "))
    await open_card(p, pt)
    record(f"{w}px Peptizole day lists all closed when the card opens", sum([await days_shown(p, c[k]["id"]) for k in ("pf", "pr", "pu")]) == 0)
    for k, a, b_, pill, conf in (("pf", -12, -6, "Course finished", "3/7 confirmed"), ("pr", -1, 3, "Course in progress", "1/5 confirmed"), ("pu", 5, 8, "Treatment scheduled", "0/4 confirmed")):
        t = await course_text(p, c[k]["id"])
        record(f"{w}px Peptizole {pill.lower()}: own dates, status and confirmed count", f"Dose {dmy(D(a))} to {dmy(D(b_))}" in t and pill in t and conf in t, t[:260])
    await p.get_by_test_id(f"course-expand-{c['pf']['id']}").click(); await p.wait_for_timeout(250)
    lg = (await p.get_by_test_id(f"course-log-{c['pf']['id']}").inner_text()).replace("\n", " | ")
    record(f"{w}px finished Peptizole: confirmed days with tubes, who and time", all(f"{dm(D(x))} | Administration confirmed · 1 tube · Aoife Murphy 08:30" in lg for x in (-12, -11, -10)), lg[:400])
    record(f"{w}px finished Peptizole: not-given day and unconfirmed days shown as such", f"{dm(D(-9))} | Reported not given" in lg and "Administration not confirmed" in lg, lg[:400])
    record(f"{w}px finished Peptizole: one line per course day (7)", await days_shown(p, c["pf"]["id"]) == 7)
    await p.get_by_test_id(f"course-expand-{c['pr']['id']}").click(); await p.wait_for_timeout(250)
    lr = (await p.get_by_test_id(f"course-log-{c['pr']['id']}").inner_text()).replace("\n", " | ")
    record(f"{w}px running Peptizole: yesterday 2 tubes confirmed, today due, later scheduled", "Administration confirmed · 2 tubes" in lr and "Due today" in lr and "Scheduled" in lr, lr[:400])
    _, at = await card(p, "Antepsin"); await open_card(p, at)
    t = await course_text(p, c["ar"]["id"])
    record(f"{w}px Antepsin running course: 2/5 confirmed", "2/5 confirmed" in t and "Course in progress" in t, t[:220])
    t = await course_text(p, c["ac"]["id"])
    record(f"{w}px Antepsin cancelled course shown as cancelled with its dates", "Treatment cancelled" in t and f"Dose {dmy(D(10))} to {dmy(D(13))}" in t, t[:220])
    await p.get_by_test_id(f"course-expand-{c['ac']['id']}").click(); await p.wait_for_timeout(250)
    lc = await p.get_by_test_id(f"course-log-{c['ac']['id']}").inner_text()
    record(f"{w}px Antepsin cancellation reason and who in the course log", "Cancelled by Henry (demo trainer): AUDIT vet stopped antepsin" in lc, lc.replace("\n", " | ")[:300])
    _, dt = await card(p, "AUDIT Danilon"); await open_card(p, dt)
    t = await course_text(p, c["dn"]["id"])
    record(f"{w}px other medication twice daily: dose, frequency and 2/6 confirmed", "2/6 confirmed" in t and "twice daily" in t.lower(), t[:260])
    await p.get_by_test_id(f"course-expand-{c['dn']['id']}").click(); await p.wait_for_timeout(250)
    record(f"{w}px other medication: each dose of the day listed", await p.get_by_test_id(f"course-day-{c['dn']['id']}-{D(-1)}-1").count() == 1
           and await p.get_by_test_id(f"course-day-{c['dn']['id']}-{D(-1)}-2").count() == 1)
    _, bt = await card(p, "AUDIT Bute"); await open_card(p, bt)
    t = await course_text(p, c["bu"]["id"])
    record(f"{w}px unclear frequency: Needs clarification, no daily doses invented", "Needs clarification" in t, t[:220])
    await p.get_by_test_id(f"course-expand-{c['bu']['id']}").click(); await p.wait_for_timeout(250)
    record(f"{w}px unclear frequency: log says it is not scheduled", await p.get_by_test_id(f"course-unclear-{c['bu']['id']}").count() == 1 and await days_shown(p, c["bu"]["id"]) == 0)
    record(f"{w}px no sideways scrolling", await p.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
    await p.screenshot(path=f"/app/audit/t1_shots/meds-history-{w}.png", full_page=True)
    await ctx.close()


async def main():
    h, c = seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for w in (390, 820):
            try:
                await check_width(b, h, c, w)
            except Exception as e:
                record(f"{w}px run", False, repr(e)[:600])
        await b.close()
    print("MEDICATION HISTORY CHECKS", sum(x["pass"] for x in RESULT), "/", len(RESULT))
    return 0 if RESULT and all(x["pass"] for x in RESULT) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
