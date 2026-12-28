"""Henry's Veterinary Dailies, rendered at 390px (fictional yardapp_audit data only): reschedule more than once, move back to the
original day, cancel with a reason, and cancel overdue work. Each step is checked where it lands: Veterinary Dailies (Henry and
staff), Changes to arrangements, the Vet Portal, the horse's history and Accounts. No duplicate work, no misleading outstanding
instruction, no charge. Exits 1 if any check fails. Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import sys
from datetime import date, timedelta

from playwright.async_api import async_playwright
from independent_browser import RESULT, TR, STAFF, context, go, req, day, horse, record
from independent_rendered_lifecycle import change, verify_history
from test_journeys import structured

VET = "audit_visiting_vet"


def D(n):
    return (date.fromisoformat(day()) + timedelta(days=n)).isoformat()


def ok(label, cond, info=""):
    record(label, bool(cond), str(info)[:400])


def henry_rows(h, d):
    return [r for g in req(TR, f"/api/dailies2?date={d}")["groups"].values() for r in g if h["id"] in r.get("horse_ids", [])]


def banner(h, d):
    return [c for g in req(TR, f"/api/dailies2?date={d}")["changes"].values() for c in g if h["name"] in c["horses"]]


def portal(h, d):
    return [r for r in req(VET, f"/api/portal/vet?date={d}")["rows"] if h["id"] in r["horse_ids"]]


async def show_day(p, d):
    await go(p, f"/dailies/c/veterinary?date={d}")
    await p.locator("[data-testid^=vet-daily-][data-testid$=-toggle], [data-testid=arrangement-changes], [data-testid$=-empty]").first.wait_for(timeout=15000)
    await p.wait_for_timeout(800)
    await p.evaluate("() => document.querySelectorAll('button[data-testid$=-toggle][aria-expanded=false], [data-testid=arrangement-changes-row][aria-expanded=false]').forEach(b=>b.click())")
    await p.wait_for_timeout(300)


async def shows_card(p, h, d):
    """Rendered: the horse's vet work is a card row on this day (not just in the banner)."""
    await show_day(p, d)
    return await p.locator("[data-testid^=vet-daily-][data-testid*=-row-]").filter(has_text=h["name"]).count()


async def banner_text(p, d):
    if not await p.get_by_test_id("arrangement-changes").count():
        return ""
    return await p.get_by_test_id("arrangement-changes").inner_text()


async def no_charge(p, h, d):
    await go(p, f"/accounts/day?date={d}"); await p.get_by_test_id("accounts-day").wait_for(timeout=15000)
    # Snapshot stable test IDs, not nth() locators in a shrinking list.
    ids = await p.locator('[data-testid^="acct-toggle-"]').evaluate_all("(els) => els.map(e=>e.getAttribute('data-testid'))")
    for tid in ids:
        t = p.get_by_test_id(tid)
        if await t.get_attribute('aria-expanded') == 'false':
            await t.click()
    return await p.get_by_text(h["name"], exact=True).count() == 0


async def moves(b):
    h = horse(); t = D(0)
    assert structured(TR, "vet_board", [{"horse_id": h["id"], "values": {"procedure": "Bloods", "date": t}}]).status_code == 200
    c, p = await context(b, TR); sc, sp = await context(b, STAFF)
    try:
        await change(p, h, "vet_board", t, "reschedule", "AUDIT first move vet away", D(1))
        ok("move 1: today's card gone, told in the banner", not await shows_card(p, h, t) and "AUDIT first move vet away" in await banner_text(p, t))
        ok("move 1: card on the new day", await shows_card(p, h, D(1)) == 1)
        await change(p, h, "vet_board", D(1), "reschedule", "AUDIT second move vet ill", D(2))
        ok("move 2: rescheduled a second time from the new day", await shows_card(p, h, D(2)) == 1 and not await shows_card(p, h, D(1)))
        ok("move 2: middle day shows only the banner", "AUDIT second move vet ill" in await banner_text(p, D(1)))
        await change(p, h, "vet_board", D(2), "reschedule", "AUDIT back to the original day", t)
        ok("move back: card on the original day again, exactly once", await shows_card(p, h, t) == 1)
        ok("move back: no work card left on the other days", not await shows_card(p, h, D(1)) and not await shows_card(p, h, D(2)))
        ok("move back: API has one piece of work for the horse on the original day", len(henry_rows(h, t)) == 1 and not henry_rows(h, D(1)) and not henry_rows(h, D(2)),
           [len(henry_rows(h, x)) for x in (t, D(1), D(2))])
        pr = portal(h, t)
        ok("vet portal: one outstanding row on the original day, tickable", len(pr) == 1 and not pr[0].get("moved_to") and pr[0]["state"] in ("planned", "rescheduled"), pr)
        ok("vet portal: other days carry no outstanding instruction", all(r.get("moved_to") or r["state"] == "cancelled" for x in (D(1), D(2)) for r in portal(h, x)),
           [(x, [(r["state"], bool(r.get("moved_to"))) for r in portal(h, x)]) for x in (D(1), D(2))])
        ok("staff Dailies: the work is back on the original day", await shows_card(sp, h, t) == 1)
        await change(p, h, "vet_board", t, "cancel", "AUDIT cancelled vet not needed")
        ok("cancel: no card left as outstanding work, reason in the banner", not await shows_card(p, h, t) and "AUDIT cancelled vet not needed" in await banner_text(p, t))
        ok("cancel: vet portal no longer lists it as work", not [r for r in portal(h, t) if r["state"] != "cancelled"] and not portal(h, t))
        ok("cancel: staff see the cancellation, not work", not await shows_card(sp, h, t) and "AUDIT cancelled vet not needed" in await banner_text(sp, t))
        for reason in ("AUDIT first move vet away", "AUDIT second move vet ill", "AUDIT back to the original day", "AUDIT cancelled vet not needed"):
            try:
                await verify_history(p, h, "vet_board", reason, "Bloods"); hit = True
            except Exception as e:
                hit = repr(e)[:200]
            ok(f"horse history keeps: {reason}", hit is True, hit)
        ok("accounts: no charge for the cancelled vet work", await no_charge(p, h, t))
    finally:
        await c.close(); await sc.close()


async def overdue(b):
    h = horse(); past = D(-2)
    assert structured(TR, "vet_board", [{"horse_id": h["id"], "values": {"procedure": "X-ray", "xray_of": "AUDIT near fore", "date": past}}]).status_code == 200
    c, p = await context(b, TR)
    try:
        ok("overdue: still outstanding (not confirmed) before cancelling", [r["state"] for r in henry_rows(h, past)] == ["unconfirmed"], [r["state"] for r in henry_rows(h, past)])
        await show_day(p, past); await p.screenshot(path="/tmp/overdue_before.png", full_page=True)
        await change(p, h, "vet_board", past, "cancel", "AUDIT overdue cancelled")
        ok("overdue cancel: the old day shows the banner only, no work card", not await shows_card(p, h, past) and "AUDIT overdue cancelled" in await banner_text(p, past))
        ok("overdue cancel: nothing outstanding today or on the old day", not henry_rows(h, past) and not henry_rows(h, D(0)))
        ok("overdue cancel: vet portal shows no outstanding work", not portal(h, past) and not portal(h, D(0)))
        try:
            await verify_history(p, h, "vet_board", "AUDIT overdue cancelled", "X-ray"); hit = True
        except Exception as e:
            hit = repr(e)[:200]
        ok("overdue cancel: horse history keeps the instruction and the cancellation", hit is True, hit)
        ok("overdue cancel: no charge", await no_charge(p, h, past))
    finally:
        await c.close()


async def main():
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for fn in (moves, overdue):
            try:
                await fn(b)
            except Exception as e:
                record(f"{fn.__name__} run", False, repr(e)[:600])
        await b.close()
    print("VET RESCHEDULE CHECKS", sum(x["pass"] for x in RESULT), "/", len(RESULT))
    return 0 if RESULT and all(x["pass"] for x in RESULT) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
