"""Rendered race times from the genuine live HRI declarations (read from the preview database after a real read-only HRI
refresh), mirrored into the fictional yardapp_audit database with fictional horse records of the same names.
Going Racing at 360/390/430 px shows "Race Time: <official off-time>" (plus "Reserve n" for reserves) and never a race
letter, number or TBC; the posted chat message, Dailies, Driver Portal and Accounts show no race letters/TBC.
Run after `audit_env.py setup && audit_ui.py start`."""
import asyncio
import os
import re
from datetime import date
from pathlib import Path

from playwright.async_api import async_playwright
from pymongo import MongoClient
from independent_browser import DB, TR, req, day, context, go, choose, open_all

OUT = Path(__file__).parent / "evidence-race-times"
OUT.mkdir(exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
LIVE = MongoClient(os.environ["MONGO_URL"])[os.environ.get("LIVE_DB_NAME", "test_database")]  # read only
CHECKS = []
BAD = re.compile(r"\bRace [A-Z0-9]\b|\bTBC\b")


def check(name, ok, info=""):
    CHECKS.append(ok)
    print("CHECK", "PASS" if ok else "FAIL", name, info, flush=True)


def shown(t):
    h = int(t[:2])
    return f"Race Time: {h % 12 or 12}.{t[3:]}{'am' if h < 12 else 'pm'}"


def seed():
    live = list(LIVE.hri_declarations.find({"active": True, "date": {"$gte": day()}}, {"_id": 0}).sort([("date", 1), ("racecourse", 1), ("off_time", 1)]))
    rows = []
    for d in live:
        h = req(ADMIN, "/api/horses", method="post", json={"name": d["horse_name"], "barn_id": "A"})
        DB.hri_declarations.insert_one({**{k: d.get(k) for k in ("date", "racecourse", "horse_name", "race", "race_id", "off_time", "reserve", "race_name")},
                                        "key": f"{d['date']}|{d['racecourse']}|{d['horse_name'].casefold()}", "horse_id": h["id"], "active": True, "fixture": "audit-live-mirror"})
        rows.append({**d, "horse_id": h["id"]})
    h = req(ADMIN, "/api/horses", method="post", json={"name": "AUDIT No Published Time", "barn_id": "A"})
    DB.hri_declarations.insert_one({"date": day(), "racecourse": "Leopardstown", "horse_name": h["name"], "race": "G", "off_time": None, "key": f"{day()}|Leopardstown|x",
                                    "horse_id": h["id"], "active": True, "fixture": "audit"})
    return rows, h


async def pick(p, iso):
    await p.get_by_test_id("racing-date").click()
    dlg = p.get_by_test_id("racing-date-calendar")
    await dlg.locator("button:not([disabled]):not(.day-outside)").filter(has_text=re.compile(f"^{date.fromisoformat(iso).day}$")).first.click()  # not last month's 30th in the first row
    await p.wait_for_timeout(500)


async def main():
    rows, none_h = seed()
    check(f"live declarations mirrored: {len(rows)}, all with a verified time", len(rows) > 0 and all(r.get("off_time") for r in rows))
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, "demo_racing")
        await go(p, "/chat/" + DB.channels.find_one({"name": "Racing"})["id"]); await p.get_by_test_id("structured-bar").wait_for(timeout=25000)
        await choose(p, "going_racing")
        for width in (360, 390, 430):
            await p.set_viewport_size({"width": width, "height": 860})
            for d_, course in sorted({(r["date"], r["racecourse"]) for r in rows}):
                await pick(p, d_)
                await p.get_by_test_id("racing-course").select_option(course)
                want = [r for r in rows if r["date"] == d_ and r["racecourse"] == course]
                await p.get_by_test_id(f"racing-horse-{want[0]['horse_id']}").wait_for(timeout=15000)
                got = {r["horse_name"]: await p.get_by_test_id(f"racing-horse-time-{r['horse_id']}").inner_text() for r in want}
                exp = {r["horse_name"]: shown(r["off_time"]) + (f" · Reserve {r['reserve']}" if r.get("reserve") else "") for r in want}
                body = await p.get_by_test_id("racing-declared").inner_text()
                check(f"{width}px {d_} {course}: every horse shows its official off-time, no race letter/TBC", got == exp and not BAD.search(body),
                      "" if got == exp else {k: (got[k], exp[k]) for k in got if got[k] != exp[k]})
                if width == 390:
                    await p.screenshot(path=str(OUT / f"going-racing-{d_}-{course.replace(' ', '-')}.png"), full_page=True)
        await p.set_viewport_size({"width": 390, "height": 860})
        await pick(p, day()); await p.get_by_test_id("racing-course").select_option("Leopardstown")
        await p.get_by_test_id(f"racing-horse-{none_h['id']}").wait_for()
        check("no verified time: horse name only, no empty second line", await p.get_by_test_id(f"racing-horse-time-{none_h['id']}").count() == 0
              and (await p.get_by_test_id(f"racing-horse-{none_h['id']}").inner_text()).strip() == none_h["name"])
        post = [r for r in rows if r["date"] == day() and r["racecourse"] == "Leopardstown"][:2]
        for r in post + [{"horse_id": none_h["id"]}]:
            await p.get_by_test_id(f"racing-horse-{r['horse_id']}").click()
        await p.get_by_test_id("structured-post").click(); await p.get_by_test_id("structured-sheet").wait_for(state="hidden"); await p.wait_for_timeout(1500)
        lines = {r["horse_name"]: await p.locator(f"[data-testid=msg-racing-race-{r['horse_id']}]").last.inner_text() for r in post}
        check("posted chat message shows only the official off-time", lines == {r["horse_name"]: shown(r["off_time"]) for r in post}, lines)
        check("posted chat message: no time line for the horse without a verified time", await p.locator(f"[data-testid=msg-racing-race-{none_h['id']}]").count() == 0)
        await p.screenshot(path=str(OUT / "chat-message.png"))
        await c.close()
        for user, path, tid in (("audit_driver", "/", "transport-portal"), (TR, f"/dailies/c/racing_movements?date={day()}", None), (TR, f"/accounts/day?date={day()}", None)):
            c, p = await context(b, user)
            await go(p, path); await p.wait_for_timeout(6000)
            if tid:
                await open_all(p)
                for w in (360, 390):
                    await p.set_viewport_size({"width": w, "height": 860})
                    got = {r["horse_name"]: (await p.get_by_test_id(f"trip-race-time-{r['horse_id']}").inner_text()) if await p.get_by_test_id(f"trip-race-time-{r['horse_id']}").count() else None for r in post}
                    check(f"Driver Portal {w}px: small race time under each horse's name", got == {r["horse_name"]: shown(r["off_time"]) + (f" · Reserve {r['reserve']}" if r.get("reserve") else "") for r in post}, got)
                    await p.screenshot(path=str(OUT / f"driver-portal-race-times-{w}.png"), full_page=True)
                check("Driver Portal: no time line for the horse without a verified time", await p.get_by_test_id(f"trip-race-time-{none_h['id']}").count() == 0)
            txt = await p.locator("body").inner_text()
            check(f"{path}: no race letter/number or TBC visible", not BAD.search(txt), (BAD.search(txt) or [""])[0])
            await p.screenshot(path=str(OUT / f"screen-{path.strip('/').split('?')[0].replace('/', '-') or 'driver-portal'}.png"))
            await c.close()
        await b.close()
    print("RACE TIME CHECKS", sum(CHECKS), "/", len(CHECKS))
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
