"""HRI declarations (read-only): the trainer's declared runners, fetched once a day at 11:00 (declarations close 10:00
two days before racing) or on demand. Going Racing only offers these horses, per day and racecourse."""
import asyncio
import hmac
import os
import re
from datetime import date as _date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request

import hri_sync
from hri_client import fetch_declarations, HRIError
from core import db, now_iso, find_all, require_perm, get_config, set_config, today_local, log, CURRENT_ENV

router = APIRouter(prefix="/api")
_tasks: set = set()
STATUS = "hri_declarations_status"


def _pick(r: dict, *keys):
    for k in keys:
        if r.get(k) not in (None, ""):
            return r[k]
    return None


def _course(name: str) -> str:
    from portals import IRISH_COURSES
    n = " ".join(str(name).split())
    return next((c for c in IRISH_COURSES if c.casefold() == n.casefold()), n.title())


def _key(name: str) -> str:
    return re.sub(r"\s*\([a-z]{2,3}\)\s*$", "", " ".join(str(name).split()).casefold())  # "Matin Midi Et Soir (FR)" matches with or without the country


async def _yard_horses(departed: bool = False) -> dict:
    """Name -> register horse for matching HRI names. A name shared by two register horses maps to None (never guessed).
    departed=True: only horses that have left (used for results, so a recent leaver keeps its race history)."""
    hs = await find_all("horses", {"status": "departed"} if departed else {"status": {"$ne": "departed"}}, proj={"_id": 0, "id": 1, "name": 1, "hri_name": 1}, limit=5000)
    out, seen = {}, {}
    for h in hs:
        for k in {h["name"].casefold(), _key(h["name"])}:
            if k in seen and seen[k] != h["id"]:
                out[k] = None
            elif k not in seen:
                seen[k], out[k] = h["id"], h
    return out


def _hhmm(v) -> str | None:
    """HRI scheduled off-time -> "13:10": racecard "13:10:00"/"13:10", race detail "1:10PM"/"11:45A"/"12:05P". Anything else is not a time."""
    s = str(v or "").strip().upper()
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*([AP])?M?$", s)
    if not m or int(m[2]) > 59:
        return None
    h = int(m[1])
    if m[3]:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if m[3] == "P" else 0)
    return f"{h:02d}:{m[2]}" if h < 24 else None


RESERVE = re.compile(r"\s*\|\s*R(\d+)\s*$", re.I)  # HRI lists a reserve as "Raglan Road  | R2"


def _reserve(r: dict, name: str) -> tuple[str, int | None]:
    """The horse's own name and, separately, its reserve number (None for a confirmed runner)."""
    m = RESERVE.search(name)
    clean = RESERVE.sub("", name) if m else name
    n = r.get("ReserveNumber") if r.get("IsReserve") else (int(m[1]) if m and r.get("IsReserve") is None else None)
    return " ".join(clean.split()), (int(n) if n else None)


def parse(rows: list) -> tuple[list, list]:
    """HRI rows -> declarations; rows that can't be read are returned separately (never guessed)."""
    good, bad = [], []
    for r in rows:
        name = _pick(r, "HorseName", "Horse")
        course = _pick(r, "RaceCourseName", "Venue", "RaceCourse", "Racecourse", "VenueName")
        day = str(_pick(r, "DateMeeting", "MeetingDate", "RaceMeetingDate", "RaceDate") or "")[:10]
        try:
            _date.fromisoformat(day)
        except ValueError:
            day = None
        if not (name and course and day):
            bad.append(sorted(r.keys()) if isinstance(r, dict) else str(type(r)))
            continue
        name, reserve = _reserve(r, str(name))
        g = {"horse_name": name, "racecourse": _course(course), "date": day, "reserve": reserve, "race_id": r.get("EncRaceID") or None,
             "race": _pick(r, "RaceNumber", "RaceNo", "Race", "RaceLetter"), "race_name": _pick(r, "RaceName"), "rider": _pick(r, "RiderDisplayName", "Rider", "RiderName")}
        rt = r.get("_race_time") or {"status": "unread", "reason": "racecard not read"}
        t = _hhmm(rt.get("raw")) if rt["status"] == "verified" else None
        if rt["status"] == "verified" and not t:
            rt = {"status": "unresolved", "reason": f"HRI off-time not a clock time: {rt.get('raw')!r}"}
        g["race_time_status"], g["race_time_reason"] = rt["status"], rt.get("reason")
        if t or rt["status"] == "cancelled":  # unresolved/unread: the refresh keeps a time already verified for this same race, never another's
            g["off_time"] = t
        good.append(g)
    return good, bad


async def refresh(trigger: str) -> dict:
    if hri_sync._lock.locked():
        return {"skipped": "HRI is busy with another sync"}
    async with hri_sync._lock:  # one HRI login at a time (HRI ends any other session on this account)
        started = now_iso()
        try:
            creds = await hri_routes_sync()._load_credentials()
            rows = await asyncio.wait_for(fetch_declarations(creds), timeout=240)
        except (HRIError, asyncio.TimeoutError) as e:
            msg = str(e) or "HRI did not answer in time"
            await set_config(STATUS, {**(await get_config(STATUS, {})), "last_run_at": started, "trigger": trigger, "error": msg}, "hri")
            log.warning("HRI declarations failed: %s", msg)
            return {"error": msg}
        good, bad = parse(rows)
        yard = await _yard_horses()
        seen = []
        for g in good:
            h = yard.get(g["horse_name"].casefold()) or yard.get(_key(g["horse_name"]))
            k = f"{g['date']}|{g['racecourse']}|{_key(g['horse_name'])}"
            seen.append(k)
            if "off_time" not in g:
                old = await db.hri_declarations.find_one({"key": k}, {"_id": 0, "race_id": 1, "off_time": 1})
                if old and old.get("off_time") and old.get("race_id") != g["race_id"]:
                    g["off_time"] = None  # a different race now: its old time is not carried across
            await db.hri_declarations.update_one({"key": k}, {"$set": {**g, "key": k, "horse_id": h["id"] if h else None, "active": True, "fetched_at": started},
                                                              "$setOnInsert": {"first_seen_at": started}}, upsert=True)
        # declared horses that HRI no longer lists (withdrawn) stay as a record, just not offered; never when HRI's answer couldn't be fully read
        if rows and not bad:
            await db.hri_declarations.update_many({"date": {"$gte": today_local()}, "key": {"$nin": seen}, "active": True}, {"$set": {"active": False, "withdrawn_seen_at": started}})
        st = {"last_run_at": started, "last_success_at": started, "trigger": trigger, "error": None, "count": len(good),
              "unmatched": sorted({g["horse_name"] for g in good if not (yard.get(g["horse_name"].casefold()) or yard.get(_key(g["horse_name"])))}),
              "unreadable_rows": len(bad), "unreadable_keys": bad[:1],
              "race_times": {s: sum(g["race_time_status"] == s for g in good) for s in ("verified", "cancelled", "unresolved", "unread")},
              "race_time_issues": [f"{g['horse_name']} ({g['date']} {g['racecourse']}): {g['race_time_reason']}" for g in good if g["race_time_status"] != "verified"][:20]}
        if st["race_time_issues"]:
            log.warning("HRI race times not verified: %s", "; ".join(st["race_time_issues"]))
        await set_config(STATUS, st, "hri")
        return st


def hri_routes_sync():
    import hri_routes
    return hri_routes.sync


def _spawn(trigger: str, run: str | None = None):
    t = asyncio.create_task(_scheduled(run) if run else refresh(trigger))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


RETRY_WAIT = 300


async def _scheduled(run: str):
    """A scheduled check, retried quietly up to 3 more times 5 minutes apart when HRI fails or is busy; the outcome is kept on the cron-run record."""
    for attempt in range(1, 5):
        try:
            res = await refresh("scheduled")
        except Exception as e:
            log.exception("HRI declarations scheduled check crashed")
            res = {"error": str(e) or type(e).__name__}
        ok = not (res.get("error") or res.get("skipped"))
        await db.hri_decl_cron_runs.update_one({"run_id": run}, {"$set": {"attempts": attempt, "finished_at": now_iso(), "ok": ok,
                                                                    "outcome": res.get("error") or res.get("skipped") or f"{res.get('count', 0)} declarations"}})
        if ok or attempt == 4:
            return res
        await asyncio.sleep(RETRY_WAIT)


@router.get("/portal/declarations")
async def declarations(date: str, member: dict = Depends(require_perm("chat.use"))):
    try:
        _date.fromisoformat(date)
    except ValueError:
        raise HTTPException(422, "Date is not valid")
    rows = await find_all("hri_declarations", {"date": date, "active": True}, sort=[("racecourse", 1), ("off_time", 1), ("horse_name", 1)], limit=500)
    meetings = {}
    for r in rows:
        meetings.setdefault(r["racecourse"], []).append({"horse_id": r.get("horse_id"), "name": r["horse_name"], "race": r.get("race"), "race_name": r.get("race_name"), "off_time": r.get("off_time"),
                                                     "reserve": r.get("reserve")})
    st = await get_config(STATUS, {})
    return {"date": date, "meetings": [{"racecourse": c, "horses": hs} for c, hs in meetings.items()],
            "last_success_at": st.get("last_success_at"), "error": st.get("error")}


@router.post("/portal/declarations/refresh", status_code=202)
async def refresh_now(member: dict = Depends(require_perm("racing.manage", "users.manage"))):
    if hri_sync._lock.locked():
        raise HTTPException(409, "HRI is busy with another sync — try again in a minute")
    _spawn("manual")
    return {"started": True}


@router.post("/cron/hri-declarations", status_code=202)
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
    run = request.headers.get("x-webhook-id") or f"{today_local()}|{datetime.now(ZoneInfo('Europe/Dublin')):%H}"
    if await db.hri_decl_cron_runs.find_one({"run_id": run}):
        return {"accepted": True, "duplicate": True}
    await db.hri_decl_cron_runs.insert_one({"run_id": run, "received_at": now_iso()})
    _spawn("scheduled", run)
    return {"accepted": True}
