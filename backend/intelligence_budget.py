"""Atomic AI spending ledger for the intelligence engine, in integer microdollars (ported from the reference engine at 29a2ad0).
A request is reserved BEFORE it is sent, counting every in-flight reservation; it is settled afterwards with the provider-reported usage.
A request that overran its reservation, or one interrupted with unknown billing, puts spending on hold until an admin reviews it."""
import math
from datetime import datetime, timedelta, timezone

from pymongo.errors import DuplicateKeyError

from core import db, uid

ID = "intelligence"


class BudgetExhausted(Exception):
    pass


def periods():
    day = datetime.now(timezone.utc).date().isoformat()
    return day, day[:7]


def units(usd: float) -> int:
    return math.ceil(usd * 1_000_000)


async def snapshot():
    return await db.intelligence_budget.find_one({"_id": ID}) or {}


async def initialise():
    try:
        await db.intelligence_budget.update_one({"_id": ID}, {"$setOnInsert": {"version": 0}}, upsert=True)
    except DuplicateKeyError:
        pass


def interrupted(row, minutes: int = 20):
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    return any(entry.get("started_at", "") < cutoff for entry in (row.get("pending") or {}).values())


async def reserve(amount_usd: float, kind: str, attempt: str | None, caps: dict) -> str:
    """caps: {"daily_usd", "monthly_usd"}. Optimistic concurrency on a version number: two reservations can never both fit in the same headroom."""
    if not math.isfinite(amount_usd) or amount_usd <= 0:
        raise BudgetExhausted("Invalid AI reservation")
    want = units(amount_usd)
    key = uid()
    await initialise()
    for _ in range(20):
        row = await snapshot()
        daily, monthly = periods()
        pending = sum(e["units"] for e in (row.get("pending") or {}).values())
        if row.get("hold") or interrupted(row) or (attempt and attempt in (row.get("attempts") or [])):
            raise BudgetExhausted("A previous provider request needs review before spending resumes")
        if ((row.get("daily") or {}).get(daily, 0) + pending + want > units(caps["daily_usd"])
                or (row.get("monthly") or {}).get(monthly, 0) + pending + want > units(caps["monthly_usd"])):
            raise BudgetExhausted("Daily or monthly AI spending limit reached")
        patch = {"$set": {f"pending.{key}": {"day": daily, "month": monthly, "units": want, "kind": kind,
                                             "started_at": datetime.now(timezone.utc).isoformat()}}, "$inc": {"version": 1}}
        if attempt:
            patch["$addToSet"] = {"attempts": attempt}
        if (await db.intelligence_budget.update_one({"_id": ID, "version": row["version"]}, patch)).modified_count:
            return key
    raise BudgetExhausted("Concurrent AI reservations are busy")


async def settle(key: str, spent_usd: float | None):
    """Actual usage replaces the reservation. Unknown usage is charged at the full reservation; an overrun holds further spending."""
    row = await snapshot()
    entry = (row.get("pending") or {}).get(key)
    if entry is None:
        return
    spent = units(spent_usd) if spent_usd is not None and math.isfinite(spent_usd) and spent_usd >= 0 else entry["units"]
    patch = {"$inc": {"version": 1, f"daily.{entry['day']}": spent, f"monthly.{entry['month']}": spent}, "$unset": {f"pending.{key}": ""}}
    if spent > entry["units"]:
        patch["$set"] = {"hold": True, "hold_reason": "A request cost more than its reservation"}
    await db.intelligence_budget.update_one({"_id": ID, f"pending.{key}": entry}, patch)


async def release_hold(by: str):
    await db.intelligence_budget.update_one({"_id": ID}, {"$set": {"hold": False, "hold_released_by": by, "attempts": []}, "$unset": {"hold_reason": ""}, "$inc": {"version": 1}})


async def summary(caps: dict):
    row = await snapshot()
    day, month = periods()
    return {"day_usd": (row.get("daily") or {}).get(day, 0) / 1e6, "month_usd": (row.get("monthly") or {}).get(month, 0) / 1e6,
            "reserved_usd": sum(x["units"] for x in (row.get("pending") or {}).values()) / 1e6,
            "hold": bool(row.get("hold")) or interrupted(row), "hold_reason": row.get("hold_reason"), "limits": caps}
