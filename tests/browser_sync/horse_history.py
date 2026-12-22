# Area G: build a full history on one fixture horse (via the same APIs the chat/portal UIs call) and list what Henry's horse page shows
import asyncio
import json
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
sys.path.insert(0, "/app/audit")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import DB, call, ctx_for, goto, structured, today, SHOTS  # noqa: E402

HORSE = "Minella Machine"
TAG = f"G{int(time.time()) % 100000}"
LOG = []


def log(step, r):
    s = getattr(r, "status_code", r)
    LOG.append((step, s, (r.text[:160] if hasattr(r, "text") and s != 200 else "")))
    print(step, s, LOG[-1][2], flush=True)


def row(kind, user, h, T):
    rows = [x for x in call(user, "GET", f"/api/portal/{kind}?date={T}").json()["rows"] if h["name"] in x["horses"] and not x.get("done")]
    return rows[-1] if rows else None


def build(h, T):
    hid = h["id"]
    if "--nobuild" in sys.argv:
        return
    if "--trips-only" in sys.argv:
        return trips(h, T)
    log("temperature (structured Temperatures)", structured("demo_barn_a", "temperatures", [{"horse_id": hid, "temperature": 38.2}]))
    log("weight (structured Weights: Record weight)", structured("demo_barn_a", "weights", [{"horse_id": hid, "values": {"mode": "Record weight", "kg": "493", "date": T}}]))
    log("feeding (structured Left their oats behind)", structured("demo_barn_a", "oats_left", [{"horse_id": hid, "note": f"AUDIT {TAG} feeding obs"}]))
    log("trot-up result (structured)", structured("demo_trainer", "trot_up", [{"horse_id": hid, "note": f"AUDIT {TAG} trot", "values": {"mode": "Result", "result": "Sound", "date": T}}]))
    # professional jobs: Henry requests, professional completes in portal
    jobs = [("vet", "audit_visiting_vet", "vet_board", {"procedure": "Bloods", "status": "Requested", "date": T}),
            ("farrier", "audit_farrier", "farrier", {"activity": "Front shoes", "status": "Requested", "date": T}),
            ("clipping", "audit_clipper", "clipping", {"status": "Needs clipping", "clip": "Hunter", "date": T}),
            ("chiropractor", "audit_chiropractor", "chiropractor", {"status": "Requested", "date": T}),
            ("physio", "audit_physio", "physio", {"status": "Requested", "date": T})]
    for kind, user, form, vals in jobs:
        log(f"{kind} request", structured("demo_trainer", form, [{"horse_id": hid, "note": f"AUDIT {TAG} {kind} request", "values": vals}]))
        rw = None
        for _ in range(15):
            rw = row(kind, user, h, T)
            if rw:
                break
            time.sleep(1)
        if not rw:
            log(f"{kind} portal row", "MISSING"); continue
        body = {"date": T, "row_id": rw["row_id"], "done": True, "notes": f"AUDIT {TAG} {kind} notes"}
        if kind == "vet":
            body["result"] = f"AUDIT {TAG} bloods result: CK normal"
        log(f"{kind} done in portal", call(user, "POST", f"/api/portal/{kind}/done", json=body))
    trips(h, T)


def trips(h, T):
    hid = h["id"]
    # racing trip ticked as went
    DB.hri_declarations.update_one({"key": f"{T}|Thurles|{h['name'].casefold()}"}, {"$set": {"date": T, "racecourse": "Thurles", "race": "1", "off_time": "1:00PM",
                                    "race_name": "Fictional Race", "horse_name": h["name"], "horse_id": h["id"], "active": True, "fixture": "audit"}}, upsert=True)
    log("going_racing", structured("demo_trainer", "going_racing", [{"horse_id": hid, "race_date": T, "racecourse": "Thurles"}], channel="Racing"))
    time.sleep(2)
    tr = [t for t in call("audit_driver", "GET", f"/api/portal/transport?date={T}").json()["trips"] if t["racecourse"] == "Thurles" and any(x.get("id") == hid or x.get("horse_id") == hid for x in t.get("horses", []))]
    if tr:
        log("racing trip tick went", call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": T, "racecourse": "Thurles", "trip_id": tr[0]["id"], "kind": "horse", "id": hid, "went": True}))
    else:
        log("racing trip tick went", "TRIP NOT FOUND")
    dest = f"AUDIT {TAG} Vet clinic"
    r = call("audit_driver", "POST", "/api/portal/transport/custom", json={"date": T, "destination": dest, "horse_ids": [hid], "staff_ids": [], "notes": "", "client_id": f"trip-{TAG}"})
    log("custom trip create", r)
    t2 = next((t for t in r.json().get("trips", []) if t["racecourse"] == dest), None) if r.status_code == 200 else None
    if t2:
        log("custom trip tick went", call("audit_driver", "POST", "/api/portal/transport/tick", json={"date": T, "racecourse": dest, "trip_id": t2["id"], "kind": "horse", "id": hid, "went": True}))
        log("custom trip complete", call("audit_driver", "POST", "/api/portal/transport/custom/action", json={"date": T, "trip_id": t2["id"], "action": "complete"}))


async def main():
    T = today()
    h = DB.horses.find_one({"name": HORSE}, {"_id": 0, "id": 1, "name": 1})
    build(h, T)
    out = {"horse": h, "tag": TAG, "build": LOG}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        hc, pg = await ctx_for(b, "demo_trainer")
        await goto(pg, f"/horses/{h['id']}")
        await pg.wait_for_selector('[data-testid="horse-sections"]', timeout=20000)
        await pg.wait_for_timeout(1500)
        txt = lambda sel: pg.evaluate("(s) => [...document.querySelectorAll(s)].map(e => e.innerText)", sel)  # noqa: E731
        out["summary"] = await txt('[data-testid="horse-summary"] [data-testid^="horse-card-"]')
        out["sections"] = await txt('[data-testid="horse-sections"] > *')
        out["recent"] = await txt('[data-testid="horse-recent"] > *')
        await pg.screenshot(path=f"{SHOTS}/g_overview.png")
        for s in ["medication", "health", "veterinary", "training", "care", "racing", "history"]:
            await goto(pg, f"/horses/{h['id']}?s={s}")
            await pg.wait_for_selector(f'[data-testid="horse-view-{s}"]', timeout=15000)
            await pg.wait_for_timeout(800)
            out[f"view_{s}"] = (await pg.locator(f'[data-testid="horse-view-{s}"] > div.pt-4').inner_text())[:3000]
            await pg.screenshot(path=f"{SHOTS}/g_{s}.png")
        await b.close()
    json.dump(out, open(f"/tmp/g_out.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps(out, indent=1, ensure_ascii=False)[:12000])

if __name__ == "__main__":
    asyncio.run(main())
