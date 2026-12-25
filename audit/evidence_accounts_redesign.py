"""Phone-sized screenshots of the redesigned Accounts (summary rows + detail sheets) on fictional data (yardapp_audit only).
Run after `audit_env.py setup && audit_ui.py start`. Prints a CHECK line per acceptance point."""
import asyncio
import uuid
from pathlib import Path

from playwright.async_api import async_playwright
from independent_browser import DB, FE, TR, DR, req, day
from test_journeys import structured

OUT = Path(__file__).parent / "evidence-accounts-redesign"
OUT.mkdir(exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]
CHECKS = []


def check(name, ok, info=""):
    CHECKS.append(ok)
    print("CHECK", "PASS" if ok else "FAIL", name, info, flush=True)


def H(name):
    return req(ADMIN, "/api/horses", method="post", json={"name": name, "barn_id": "A"})


def obs(h, owner, on, account="AUD01"):
    DB.hri_owner_observations.insert_one({"horse_id": h["id"], "observed_on": on, "owner_key": owner.casefold(), "owner_name": owner,
                                          "owner_account": account, "owner_verified": True, "source": "hri_sync", "created_at": on})


def done(portal, user, t, horse, **kw):
    rows = req(user, f"/api/portal/{portal}?date={t}")["rows"]
    r = next(r for r in rows if horse["name"] in r["horses"] and not r.get("done"))
    req(user, f"/api/portal/{portal}/done", method="post", json={"date": t, "row_id": r["row_id"], "done": True, **kw})


def dose(t, h, med):
    ins = DB.treatment_instructions.find_one({"horse_id": h["id"], "course.type": med, "withdrawn": {"$ne": True}})
    req(TR, "/api/meds/confirm", method="post", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins["id"], "date": t, "tubes": 1})


def seed():
    t = day()
    mm, bo, ak = H("AUDIT Minella Machine"), H("AUDIT Bob Olinger"), H("AUDIT Akenathon (FR)")
    mx, jj = H("AUDIT Maxminelli"), H("AUDIT Jukebox Johnny")
    lng = H("AUDIT Ballyhannon Princess Of The Morning Mist (IRE)")
    nobody = H("AUDIT Ex-Alicia's Charm")  # no owner on record: a genuine warning
    for h, o, a in ((mm, "AUDIT Robcour", "18WX1"), (bo, "AUDIT Robcour", "18WX1"), (ak, "AUDIT Anthony N. Durkan", "22FB4"), (mx, "AUDIT Robert Finnegan", "AUD02"),
                    (jj, "AUDIT Anthony N. Durkan", "22FB4"), (lng, "AUDIT The Very Long Syndicate Name Partnership Limited & Friends", "AUD03")):
        obs(h, o, t, a)
    # medication: known prices (Peptizole, Antepsin), several horses, one horse with two treatments
    for h in (mm, bo):
        assert structured(TR, "peptizole", [{"horse_id": h["id"], "start_date": t, "last_date": t}]).status_code == 200
        dose(t, h, "peptizole")
    assert structured(TR, "antepsin", [{"horse_id": bo["id"], "start_date": t, "last_date": t}]).status_code == 200
    dose(t, bo, "antepsin")
    # veterinary: done with a result and a long note; scope; two horses
    long_note = "AUDIT Bloods taken at 7.10 before exercise; repeat in ten days if the white cell count stays high, and keep him in the lower field until then."
    for h, proc in ((ak, "Bloods"), (nobody, "Bloods")):
        assert structured(TR, "vet_board", [{"horse_id": h["id"], "values": {"procedure": proc, "status": "Requested", "date": t}}]).status_code == 200
    assert structured(TR, "stomach_scope", [{"horse_id": mx["id"], "values": {"mode": "Request scope", "date": t}}]).status_code == 200
    done("vet", "audit_visiting_vet", t, ak, result="AUDIT normal bloods", notes=long_note)
    done("vet", "audit_visiting_vet", t, nobody, result="AUDIT slightly raised WBC")
    done("vet", "audit_visiting_vet", t, mx, result="AUDIT grade 1 ulcers")
    # clipping and chiropractor
    for h, clip in ((mm, "Full"), (bo, "Trace")):
        assert structured(TR, "clipping", [{"horse_id": h["id"], "values": {"status": "Needs clipping", "clip": clip, "date": t}}]).status_code == 200
        done("clipping", "audit_clipper", t, h)
    assert structured(TR, "chiropractor", [{"horse_id": jj["id"], "values": {"status": "Requested", "date": t}}]).status_code == 200
    done("chiropractor", "audit_chiropractor", t, jj, result="AUDIT pelvis realigned")
    # transport: two custom trips to the same destination, one elsewhere, and a racing trip
    for hs, km, dest in (([jj, mx, nobody], 100, "AUDIT Fethard"), ([lng], 104, "AUDIT Fethard"), ([ak], 60, "AUDIT Monksgrange")):
        body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": t, "destination": dest, "horse_ids": [h["id"] for h in hs], "total_km": km, **({"notes": "AUDIT collect the X-rays from reception on the way back"} if km == 100 else {})}
        trip = next(x for x in req(DR, "/api/portal/transport/custom", method="post", json=body)["trips"] if {h["id"] for h in x["horses"]} == {h["id"] for h in hs})
        for h in hs:
            req(DR, "/api/portal/transport/tick", method="post", json={"date": t, "racecourse": trip["racecourse"], "trip_id": trip["id"], "kind": "horse", "id": h["id"], "went": True, "weight_kg": 524})
        req(DR, "/api/portal/transport/custom/action", method="post", json={"date": t, "trip_id": trip["id"], "action": "complete"})
    rc = [mm, bo]
    for h in rc:
        DB.hri_declarations.insert_one({"key": f"{t}|Roscommon|{h['name'].casefold()}", "date": t, "racecourse": "Roscommon", "horse_id": h["id"], "horse_name": h["name"],
                                        "active": True, "fixture": "audit", "race": "1", "off_time": "1:00PM"})
    r = structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": t, "racecourse": "Roscommon", "note": "AUDIT leave by 9"} for h in rc], channel="Racing")
    assert r.status_code == 200, r.text
    trip = next(x for x in req(DR, f"/api/portal/transport?date={t}")["trips"] if x["racecourse"] == "Roscommon")
    for h, kg in zip(rc, (498, 512)):
        req(DR, "/api/portal/transport/tick", method="post", json={"date": t, "racecourse": "Roscommon", "trip_id": trip["id"], "kind": "horse", "id": h["id"], "went": True, "weight_kg": kg})
    req(DR, "/api/portal/transport/action", method="post", json={"date": t, "trip_id": trip["id"], "action": "complete"})  # racing journeys reach Accounts once confirmed
    return t


async def ctx(b, user, w):
    c = await b.new_context(viewport={"width": w, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-IE", timezone_id="Europe/Dublin", service_workers="block")

    async def route(r):
        await r.continue_(headers={**r.request.headers, "X-Audit-User": user})
    await c.route("http://localhost:8030/**", route)
    return c, await c.new_page()


async def shot(p, name, w, full=False):
    await p.wait_for_timeout(700)
    await p.screenshot(path=str(OUT / f"{w}-{name}.png"), full_page=full)


async def sheet(p, row, sid, name, w):
    """Open a row, capture its sheet, close it; the page must keep its place and its open sections."""
    y = await p.evaluate("() => window.scrollY")
    await p.get_by_test_id(row).click()
    await p.get_by_test_id(sid).wait_for(timeout=8000)
    await shot(p, name, w)
    p._sheet_text = await p.get_by_test_id(sid).inner_text()
    locked = await p.evaluate("() => document.documentElement.style.overflow") == "hidden"
    await p.get_by_test_id(f"{sid}-close").click()
    await p.get_by_test_id(sid).wait_for(state="detached", timeout=5000)
    same = abs(await p.evaluate("() => window.scrollY") - y) < 2
    return locked, same


async def main():
    t = seed()
    data = req(TR, f"/api/accounts/day?date={t}")
    secs = {s["key"]: s for s in data["sections"]}
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for w in (360, 390, 430):
            c, p = await ctx(b, TR, w)
            fetches = []
            p.on("request", lambda r: fetches.append(r.url) if "/api/accounts/day" in r.url else None)
            await p.goto(FE + f"/accounts/day?date={t}"); await p.get_by_test_id("accounts-day").wait_for(timeout=20000)
            await p.get_by_test_id("acct-toggle-treatments").wait_for(timeout=20000)
            await shot(p, "01-main", w)
            for k in ("racing_transport", "clipping", "veterinary", "treatments", "chiropractor"):
                await p.get_by_test_id(f"acct-toggle-{k}").click()
            await p.get_by_test_id("acct-section-racing_transport").scroll_into_view_if_needed(); await shot(p, "02-racing-transport-expanded", w)
            await p.get_by_test_id("acct-section-clipping").scroll_into_view_if_needed(); await shot(p, "05-clipping-expanded", w)
            await p.get_by_test_id("acct-section-veterinary").scroll_into_view_if_needed(); await shot(p, "06-veterinary-expanded", w)
            await p.get_by_test_id("acct-section-treatments").scroll_into_view_if_needed(); await shot(p, "07-treatments-expanded", w)
            await shot(p, "00-everything-expanded", w, full=True)
            trips = secs["racing_transport"]["trips"]
            ci = next(i for i, x in enumerate(trips) if x["kind"] == "custom" and len(x["horses"]) == 3)
            ri = next(i for i, x in enumerate(trips) if x["kind"] != "custom")
            await p.get_by_test_id(f"acct-trip-{ci}").scroll_into_view_if_needed()
            n0 = len(fetches)
            locked, same = await sheet(p, f"acct-trip-{ci}", "acct-trip-sheet", "03-custom-trip-sheet", w)
            check(f"{w}px custom trip sheet locks the page and returns to the same place", locked and same)
            check(f"{w}px custom trip sheet shows its note", "AUDIT collect the X-rays from reception on the way back" in p._sheet_text)
            row = await p.get_by_test_id(f"acct-trip-{ci}").inner_text()
            check(f"{w}px trip with an unresolved owner shows 'Owner to check'", "Owner to check" in row, row.replace(chr(10), " | "))
            clean = [i for i, x in enumerate(trips) if not any(h.get("owner_status", {}).get("warning") for h in x["horses"])]
            rows_clean = [await p.get_by_test_id(f"acct-trip-{i}").inner_text() for i in clean]
            check(f"{w}px trips with known owners show no owner line", all("Owner to check" not in r for r in rows_clean) and len(clean) >= 2)
            await sheet(p, f"acct-trip-{ri}", "acct-trip-sheet", "04-racing-trip-sheet", w)
            check(f"{w}px racing trip sheet shows the Going Racing note", "AUDIT leave by 9" in p._sheet_text)
            vi = next(i for i, j in enumerate(secs["veterinary"]["jobs"]) if j.get("notes"))
            await p.get_by_test_id(f"acct-veterinary-{vi}").scroll_into_view_if_needed()
            await p.get_by_test_id(f"acct-veterinary-{vi}").click(); await p.get_by_test_id("acct-job-sheet").wait_for()
            body = await p.get_by_test_id("acct-job-sheet").inner_text()
            j = secs["veterinary"]["jobs"][vi]
            check(f"{w}px vet sheet shows result, long note, owner and done-by", all(x in body for x in (j["result"], j["notes"], "AUDIT Anthony N. Durkan", j["by"] or "")))
            await shot(p, "08-vet-activity-sheet", w)
            await p.get_by_test_id("acct-job-sheet-close").click()
            await p.get_by_test_id("acct-med-1-0").scroll_into_view_if_needed()
            await sheet(p, "acct-med-1-0", "acct-med-sheet", "09-medication-sheet", w)
            check(f"{w}px opening/closing sheets fetches nothing", len(fetches) == n0, f"{len(fetches) - n0} fetches")
            opened = await p.evaluate("() => [...document.querySelectorAll('[data-testid^=acct-toggle-]')].filter(b => b.getAttribute('aria-expanded') === 'true').length")
            check(f"{w}px expanded sections stay expanded", opened == 5, opened)
            txt = await p.get_by_test_id("accounts-day").inner_text()
            check(f"{w}px no pricing banners on the main screen", "Charging rule to be agreed" not in txt and "No agreed price yet" not in txt)
            check(f"{w}px every horse and trip is listed", all(h["horse"]["name"] in txt for h in secs["treatments"]["horses"]) and all(x["racecourse"] in txt for x in trips)
                  and all(n in txt for k in ("veterinary", "clipping", "chiropractor") for jj in secs[k]["jobs"] for n in jj["horses"][:2]))
            check(f"{w}px 'Custom Trip' wording, no 'Own trip'", "Custom Trip" in txt and "Own trip" not in txt)
            scroll_w = await p.evaluate("() => document.documentElement.scrollWidth")
            check(f"{w}px no horizontal overflow", scroll_w <= w, scroll_w)
            await c.close()
        await b.close()
    print("ACCOUNTS REDESIGN CHECKS", sum(CHECKS), "/", len(CHECKS))
    return 0 if all(CHECKS) else 1


raise SystemExit(asyncio.run(main()))
