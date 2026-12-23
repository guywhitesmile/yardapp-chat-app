"""When I Work (read-only): the yard's active staff roster, synced daily and on demand. Staff without a YardApp login can
still be picked for Going Racing; anyone who also has a YardApp login (same email or phone) is linked to it."""
import asyncio
import hmac
import os
import re
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, now_iso, find_all, require_perm, get_config, set_config, log, CURRENT_ENV, today_local, TZ

router = APIRouter(prefix="/api")
LOGIN = "https://api.login.wheniwork.com/login"
API = "https://api.wheniwork.com/2"
STATUS = "wheniwork_status"
_tasks: set = set()
_SHIFTS = None


class WIWError(Exception):
    pass


def _digits(p):
    d = re.sub(r"\D", "", p or "")
    return d[-9:] if len(d) >= 9 else None  # compare the last 9 digits (085 123 4567 == +353 85 123 4567)


async def fetch_staff() -> list[dict]:
    email, pw = os.environ.get("WIW_EMAIL"), os.environ.get("WIW_PASSWORD")
    if not email or not pw:
        raise WIWError("When I Work login is not set up")
    hdr = {"Content-Type": "application/json", **({"W-Key": os.environ["WIW_W_KEY"]} if os.environ.get("WIW_W_KEY") else {})}
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(LOGIN, headers=hdr, json={"email": email, "password": pw})
        if r.status_code in (400, 401, 403):
            raise WIWError("When I Work refused the login — check the email and password")
        if r.status_code >= 300:
            raise WIWError(f"When I Work login failed (HTTP {r.status_code})")
        tok = r.json().get("token")
        if not tok:
            raise WIWError("When I Work login returned no token")
        ctx = await c.get(f"{API}/login", headers={"W-Token": tok})
        users = (ctx.json() or {}).get("users") or [] if ctx.status_code == 200 else []
        if not users:
            raise WIWError("No When I Work workplace found for this login")
        H = {"W-Token": tok, "W-UserId": str(users[0]["id"])}
        ru = await c.get(f"{API}/users", headers=H)
        rp = await c.get(f"{API}/positions", headers=H)
        if ru.status_code == 429:
            raise WIWError("When I Work is busy — try again in a few minutes")
        if ru.status_code != 200:
            raise WIWError(f"When I Work staff list failed (HTTP {ru.status_code})")
        pos = {p["id"]: p.get("name") for p in (rp.json().get("positions") or [])} if rp.status_code == 200 else {}
        global _SHIFTS
        _SHIFTS = None
        try:  # today's and tomorrow's shifts, when the workplace publishes them (read-only)
            d0 = today_local()
            d1 = (date.fromisoformat(d0) + timedelta(days=2)).isoformat()
            rs = await c.get(f"{API}/shifts", headers=H, params={"start": d0, "end": d1})
            if rs.status_code == 200 and isinstance(rs.json().get("shifts"), list):
                _SHIFTS = rs.json()["shifts"]
        except (httpx.HTTPError, ValueError):
            _SHIFTS = None
        out = []
        for u in ru.json().get("users") or []:
            name = " ".join(x for x in [u.get("first_name"), u.get("last_name")] if x).strip()
            if not name:
                continue
            out.append({"wiw_id": u["id"], "name": name, "email": (u.get("email") or "").strip().lower() or None, "phone": u.get("phone_number") or None,
                        "positions": [pos.get(i) for i in (u.get("positions") or []) if pos.get(i)],
                        "active": bool(u.get("is_active", True)) and not u.get("is_deleted") and not u.get("terminated_at")})
        return out


async def sync(trigger: str) -> dict:
    started = now_iso()
    try:
        staff = await fetch_staff()
    except (WIWError, httpx.HTTPError) as e:
        msg = str(e) if isinstance(e, WIWError) else "When I Work did not answer"
        await set_config(STATUS, {**(await get_config(STATUS, {})), "last_run_at": started, "trigger": trigger, "error": msg}, "wheniwork")
        log.warning("When I Work sync failed: %s", msg)
        return {"error": msg}
    users = await find_all("users", {"role": {"$ne": "pending"}}, proj={"_id": 0, "user_id": 1, "email": 1, "phone": 1}, limit=5000)
    by_email = {(u.get("email") or "").lower(): u["user_id"] for u in users if u.get("email")}
    by_phone = {_digits(u.get("phone")): u["user_id"] for u in users if _digits(u.get("phone"))}
    seen = []
    for s in staff:
        uid = by_email.get(s["email"] or "") or by_phone.get(_digits(s["phone"]))
        did = f"wiw:{s['wiw_id']}"
        seen.append(did)
        await db.staff_directory.update_one({"id": did}, {"$set": {**s, "id": did, "source": "wheniwork", "user_id": uid, "synced_at": started},
                                                          "$setOnInsert": {"created_at": started}}, upsert=True)
    if staff:  # people When I Work no longer lists are kept, just not offered
        await db.staff_directory.update_many({"source": "wheniwork", "id": {"$nin": seen}, "active": True}, {"$set": {"active": False, "removed_seen_at": started}})
    st = {"last_run_at": started, "last_success_at": started, "trigger": trigger, "error": None,
          "count": sum(1 for s in staff if s["active"]), "linked": await db.staff_directory.count_documents({"source": "wheniwork", "active": True, "user_id": {"$ne": None}})}
    if _SHIFTS is not None:
        link = {s["wiw_id"]: (by_email.get(s["email"] or "") or by_phone.get(_digits(s["phone"]))) for s in staff}
        days = {}
        for sh in _SHIFTS:
            d = str(sh.get("start_time") or "")
            try:
                d = parsedate_to_datetime(d).astimezone(TZ).date().isoformat() if not d[:4].isdigit() else d[:10]
            except (TypeError, ValueError):
                continue
            days.setdefault(d, set()).add(link.get(sh.get("user_id")))
        for d, us in days.items():  # each sync's reading is kept; the latest one for a day is the one used
            await db.wiw_shifts.insert_many([{"date": d, "user_id": u, "synced_at": started} for u in us if u] or [{"date": d, "user_id": None, "synced_at": started}])
        st["shift_days"] = sorted(days)
        st["shifts"] = len(_SHIFTS)
    await set_config(STATUS, st, "wheniwork")
    return st


def _spawn(trigger: str):
    t = asyncio.create_task(sync(trigger))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


@router.get("/admin/wheniwork")
async def status(member: dict = Depends(require_perm("users.manage"))):
    return {**(await get_config(STATUS, {})), "configured": bool(os.environ.get("WIW_EMAIL") and os.environ.get("WIW_PASSWORD"))}


@router.post("/admin/wheniwork/sync")
async def sync_now(member: dict = Depends(require_perm("users.manage"))):
    return await sync("manual")


@router.post("/cron/wheniwork-sync", status_code=202)
async def cron(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    if not expected or not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")
    CURRENT_ENV.set("main")
    _spawn("scheduled")
    return {"accepted": True}
