"""HRI race results (read-only): whether each horse that went racing actually ran, and where it finished.
Fetched every evening for today and yesterday, or on demand. Shown next to each horse in Racing / Transport (Dailies, Accounts)."""
import asyncio
import hmac
import os
from datetime import date as _date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import hri_sync
from hri_client import fetch_results, HRIError
from hri_declarations import _course, _key, _yard_horses, hri_routes_sync
from core import db, now_iso, find_all, require_perm, get_config, set_config, today_local, log, CURRENT_ENV

router = APIRouter(prefix="/api")
_tasks: set = set()
STATUS = "hri_results_status"
TRAINER = "bromhead"


async def refresh(trigger: str, day_from: str, day_to: str) -> dict:
    if hri_sync._lock.locked():
        return {"skipped": "HRI is busy with another sync"}
    async with hri_sync._lock:  # one HRI login at a time (HRI ends any other session on this account)
        started = now_iso()
        try:
            creds = await hri_routes_sync()._load_credentials()
            meetings = await asyncio.wait_for(fetch_results(creds, day_from, day_to), timeout=280)
        except (HRIError, asyncio.TimeoutError) as e:
            msg = str(e) or "HRI did not answer in time"
            await set_config(STATUS, {**(await get_config(STATUS, {})), "last_run_at": started, "trigger": trigger, "error": msg}, "hri")
            log.warning("HRI results failed: %s", msg)
            return {"error": msg}
        yard = await _yard_horses()
        gone = await _yard_horses(departed=True)  # a horse that ran here and has since left keeps its result
        n = 0
        for m in meetings:
            if not m["date"] or not m["racecourse"]:
                continue
            course = _course(m["racecourse"])
            races = [r for r in m["races"] if not r["cancelled"]]
            complete = bool(races) and all(r["runners"] for r in races)  # every race has its placings: a declared horse missing from them did not run
            await db.hri_result_meetings.update_one({"key": f"{m['date']}|{course}"}, {"$set": {"date": m["date"], "racecourse": course, "complete": complete, "fetched_at": started}}, upsert=True)
            for r in m["races"]:
                for x in r["runners"]:
                    h = yard.get(x["horse_name"].casefold()) or yard.get(_key(x["horse_name"])) or gone.get(x["horse_name"].casefold()) or gone.get(_key(x["horse_name"]))
                    if not h and TRAINER not in (x.get("trainer") or "").casefold():
                        continue
                    k = f"{m['date']}|{course}|{_key(x['horse_name'])}"
                    await db.hri_results.update_one({"key": k}, {"$set": {"key": k, "date": m["date"], "racecourse": course, "horse_name": x["horse_name"], "horse_id": h["id"] if h else None,
                                                                          "place": x["place"], "non_runner": x["non_runner"], "race": r["race"], "off_time": r["off_time"],
                                                                          "race_name": r["race_name"], "fetched_at": started}}, upsert=True)
                    n += 1
        st = {"last_run_at": started, "last_success_at": started, "trigger": trigger, "error": None, "meetings": len(meetings), "yard_runners": n, "from": day_from, "to": day_to}
        await set_config(STATUS, st, "hri")
        return st


async def ran_on(day: str):
    """A lookup (racecourse, horse name) -> {"ran": True/False/None, "place": ...}; None while HRI has no complete result for that meeting."""
    res = {r["key"]: r for r in await find_all("hri_results", {"date": day}, limit=1000)}
    done = {m["racecourse"] for m in await find_all("hri_result_meetings", {"date": day, "complete": True}, limit=100)}

    def look(course: str, name: str) -> Optional[dict]:
        r = res.get(f"{day}|{course}|{_key(name)}")
        if r:
            return {"ran": not r["non_runner"], "place": None if r["non_runner"] else r.get("place"), "race": r.get("race"), "off_time": r.get("off_time")}
        return {"ran": False, "place": None} if course in done else None
    return look


def _spawn(trigger: str, a: str, b: str):
    t = asyncio.create_task(refresh(trigger, a, b))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


class RefreshIn(BaseModel):
    date: Optional[str] = None


@router.post("/portal/results/refresh", status_code=202)
async def refresh_now(body: RefreshIn, member: dict = Depends(require_perm("racing.manage", "users.manage"))):
    day = body.date or today_local()
    try:
        _date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "Date is not valid")
    if day > today_local():
        raise HTTPException(422, "Results only exist once the racing has happened")
    if hri_sync._lock.locked():
        raise HTTPException(409, "HRI is busy with another sync — try again in a minute")
    _spawn("manual", day, day)
    return {"started": True}


@router.get("/portal/results/status")
async def status(member: dict = Depends(require_perm("chat.use"))):
    return await get_config(STATUS, {})


@router.post("/cron/hri-results", status_code=202)
async def cron(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    if not expected or not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")
    CURRENT_ENV.set("main")
    from core import ENV
    if ENV != "live":  # only the live app signs in to HRI on schedule (each HRI login ends any other session on the account)
        return {"accepted": True, "skipped": "preview"}
    run = request.headers.get("x-webhook-id") or today_local()
    if await db.hri_results_cron_runs.find_one({"run_id": run}):
        return {"accepted": True, "duplicate": True}
    await db.hri_results_cron_runs.insert_one({"run_id": run, "received_at": now_iso()})
    t = today_local()
    _spawn("scheduled", (_date.fromisoformat(t) - timedelta(days=1)).isoformat(), t)
    return {"accepted": True}
