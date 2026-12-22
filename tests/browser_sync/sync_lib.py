# Shared helpers for the multi-user live-sync browser audit (fictional yardapp_audit env: backend :8030, frontend :3010)
import asyncio
import os
import time
import uuid
from datetime import date, timedelta

import requests
from pymongo import MongoClient

BE = "http://localhost:8030"
FE = "http://localhost:3010"
SHOTS = "/app/audit/screenshots"
os.makedirs(SHOTS, exist_ok=True)
DB = MongoClient(os.environ["MONGO_URL"])["yardapp_audit"]
RESULTS = []  # (workflow, step, ok, henry_s, staff_s, notes)


def today():
    return requests.get(f"{BE}/api/portal/vet", headers={"X-Audit-User": "audit_visiting_vet"}).json()["today"]


def D(n):
    return (date.fromisoformat(today()) + timedelta(days=n)).isoformat()


def call(user, method, path, **kw):
    return requests.request(method, BE + path, headers={"X-Audit-User": user}, timeout=60, **kw)


def cid(name="Work"):
    return DB.channels.find_one({"name": name})["id"]


def structured(user, kind, entries, channel="Work"):
    return call(user, "POST", f"/api/channels/{cid(channel)}/structured", json={"client_id": f"AUDIT_{uuid.uuid4()}", "type": kind, "entries": entries})


_used = set()


def fresh_horse(barn="A"):
    """an active barn horse with no plans yet today (so rows are unambiguous)"""
    for h in DB.horses.find({"status": "active", "barn_id": barn}, {"_id": 0, "id": 1, "name": 1}).sort("name", 1):
        if h["id"] in _used:
            continue
        busy = (DB.plans.count_documents({"horse_id": h["id"]}) + DB.treatment_instructions.count_documents({"horse_id": h["id"]})
                + DB.hri_declarations.count_documents({"horse_id": h["id"]}) + DB.events.count_documents({"horse_ids": h["id"]}))
        if busy == 0:
            _used.add(h["id"])
            return h
    raise RuntimeError("no fresh horse in barn " + barn)


def rec(wf, step, ok, henry=None, staff=None, notes=""):
    RESULTS.append((wf, step, "PASS" if ok else "FAIL", henry, staff, notes))
    print(f"[{wf}] {step}: {'PASS' if ok else 'FAIL'} henry={henry} staff={staff} {notes}", flush=True)


async def ctx_for(browser, user, mobile=True):
    ctx = await browser.new_context(viewport={"width": 390, "height": 844} if mobile else {"width": 1280, "height": 900})

    async def route(r):
        await r.continue_(headers={**r.request.headers, "x-audit-user": user})
    await ctx.route("http://localhost:8030/**", route)
    page = await ctx.new_page()
    page.on("pageerror", lambda e: print(f"PAGEERROR[{user}]: {e}", flush=True))
    return ctx, page


async def goto(page, path):
    await page.goto(FE + path, wait_until="load")
    await page.wait_for_timeout(2500)


async def text_in(page, text):
    return await page.evaluate("(t) => document.body.innerText.includes(t)", text)


async def wait_text(page, text, t0, limit=40, gone=False):
    """seconds from t0 until `text` is visible (or gone) on page, None if never within limit"""
    while time.time() - t0 < limit:
        try:
            has = await text_in(page, text)
        except Exception:
            has = None
        if has is not None and has != gone:
            return round(time.time() - t0, 1)
        await asyncio.sleep(0.4)
    return None


async def wait_both(pages, text, t0, limit=40, gone=False):
    return await asyncio.gather(*[wait_text(p, text, t0, limit, gone) for p in pages])


async def open_cards(page, testids):
    for t in testids:
        loc = page.locator(f'[data-testid="{t}"] > button').first
        if await loc.count() and await loc.get_attribute("aria-expanded") == "false":
            await loc.click()
            await page.wait_for_timeout(200)


async def click_and_t0(page, selector, url_part):
    """click, wait for the POST response containing url_part, return response time (t0) and status"""
    async with page.expect_response(lambda r: url_part in r.url and r.request.method == "POST", timeout=20000) as ri:
        await page.click(selector)
    r = await ri.value
    return time.time(), r.status


def table():
    lines = ["| workflow | step | result | Henry (s) | Staff (s) | notes |", "|---|---|---|---|---|---|"]
    for w, s, ok, h, st, n in RESULTS:
        lines.append(f"| {w} | {s} | {ok} | {h if h is not None else '-'} | {st if st is not None else '-'} | {n} |")
    return "\n".join(lines)
