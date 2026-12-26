"""Phone-sized screenshots of the redesigned supplier portals and Accounts on fictional data (yardapp_audit only).
Run after `audit_ui.py setup && audit_ui.py start`."""
import asyncio
import uuid
from pathlib import Path

from playwright.async_api import async_playwright
from independent_browser import DB, FE, TR, DR, req, day
from test_journeys import structured

OUT = Path(__file__).parent / "evidence-2026-12-24"
OUT.mkdir(exist_ok=True)
ADMIN = DB.users.find_one({"role": "admin", "active": True})["user_id"]


def H(name):
    return req(ADMIN, "/api/horses", method="post", json={"name": name, "barn_id": "A"})


def obs(h, owner, on, account="AUD01"):
    DB.hri_owner_observations.insert_one({"horse_id": h["id"], "observed_on": on, "owner_key": owner.casefold(), "owner_name": owner,
                                          "owner_account": account, "owner_verified": True, "source": "hri_sync", "created_at": on})


def seed():
    t = day()
    mm, ak = H("AUDIT Minella Machine"), H("AUDIT Akenathon (FR)")
    lng = H("AUDIT Ballyhannon Princess Of The Morning Mist (IRE)")
    obs(mm, "AUDIT Robcour", t, "18WX1"); obs(ak, "AUDIT Anthony N. Durkan", t, "22FB4")
    obs(lng, "AUDIT The Very Long Syndicate Name Partnership Limited & Friends", t)
    # vet work: several procedures, one done with a result, one results awaited
    v = [H(f"AUDIT Vet {i}") for i in range(4)]
    for h, proc in ((v[0], "Bloods"), (v[1], "Bloods"), (v[2], "X-ray"), (mm, "Tracheal wash")):
        r = structured(TR, "vet_board", [{"horse_id": h["id"], "values": {"procedure": proc, "status": "Requested", "date": t, **({"xray_of": "Near fore fetlock"} if proc == "X-ray" else {})}}])
        assert r.status_code == 200, r.text
    assert structured(TR, "stomach_scope", [{"horse_id": v[3]["id"], "values": {"mode": "Request scope", "date": t}}]).status_code == 200
    rows = req("audit_visiting_vet", f"/api/portal/vet?date={t}")["rows"]
    pick = lambda h: next(r for r in rows if h["name"] in r["horses"])
    req("audit_visiting_vet", "/api/portal/vet/done", method="post", json={"date": t, "row_id": pick(v[0])["row_id"], "done": True, "result": "AUDIT normal bloods"})
    req("audit_visiting_vet", "/api/portal/vet/done", method="post", json={"date": t, "row_id": pick(v[2])["row_id"], "done": True, "stage": "pending"})
    # medication: Peptizole starters, Antepsin continuers
    for h in (v[0], v[1]):
        assert structured(TR, "peptizole", [{"horse_id": h["id"], "start_date": t, "last_date": t[:8] + "28"}]).status_code == 200
    # farrier / clipping
    for h, a in ((v[1], "Front shoes"), (v[2], "Full set")):
        structured(TR, "farrier", [{"horse_id": h["id"], "values": {"activity": a, "status": "Requested", "date": t}}])
    structured(TR, "clipping", [{"horse_id": v[3]["id"], "values": {"status": "Needs clipping", "clip": "Hunter", "date": t}}])
    # transport: two own trips to the same destination (two lorries) and a long-named horse
    for hs, miles in (([mm, ak], 100), ([lng], 104)):
        body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": t, "destination": "AUDIT Fethard", "horse_ids": [h["id"] for h in hs], "total_miles": miles}
        trip = next(x for x in req(DR, "/api/portal/transport/custom", method="post", json=body)["trips"] if {h["id"] for h in x["horses"]} == {h["id"] for h in hs})
        for h in hs:
            req(DR, "/api/portal/transport/tick", method="post", json={"date": t, "racecourse": trip["racecourse"], "trip_id": trip["id"], "kind": "horse", "id": h["id"], "went": True, "weight_kg": 524})
        req(DR, "/api/portal/transport/custom/action", method="post", json={"date": t, "trip_id": trip["id"], "action": "complete"})
    return t


async def ctx(b, user, w):
    c = await b.new_context(viewport={"width": w, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-IE", timezone_id="Europe/Dublin", service_workers="block")

    async def route(r):
        await r.continue_(headers={**r.request.headers, "X-Audit-User": user})
    await c.route("http://localhost:8030/**", route)
    return c, await c.new_page()


async def shot(p, name, w):
    await p.wait_for_timeout(900)
    await p.screenshot(path=str(OUT / f"{name}-{w}.png"), full_page=True)
    print("SHOT", name, w)


async def main():
    t = seed()
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for w in (390, 360):
            for user, path, name in (("audit_visiting_vet", "/", "vet-work"), ("audit_farrier", "/", "farrier"), ("audit_clipper", "/", "clipping"),
                                     ("audit_chiropractor", "/", "chiropractor"), ("audit_physio", "/", "physio"), (DR, "/", "transport")):
                c, p = await ctx(b, user, w)
                await p.goto(FE + path + f"?date={t}"); await p.wait_for_timeout(2500)
                await shot(p, name, w)
                if name == "vet-work":
                    await p.get_by_test_id("vet-tab-treatments").click(); await shot(p, "vet-treatments", w)
                    await p.get_by_test_id("vet-med-toggle-peptizole").click()
                    await p.get_by_test_id("med-phase-peptizole_starters").click(); await shot(p, "vet-treatments-peptizole-starters", w)
                await c.close()
            c, p = await ctx(b, TR, w)
            await p.goto(FE + f"/accounts/day?date={t}"); await p.get_by_test_id("accounts-day").wait_for(timeout=20000)
            for k in ("racing_transport", "veterinary", "treatments"):
                await p.get_by_test_id(f"acct-toggle-{k}").click()
            await p.get_by_test_id("acct-notes-toggle").click()
            await shot(p, "accounts", w)
            await c.close()
        await b.close()


asyncio.run(main())
