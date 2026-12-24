"""Who owned a horse on the day of an activity. Two separate sources, never merged:
- horse_owners: verified dated shares with Yardman accounts (the only basis for billing allocation);
- hri_owner_observations: the HRI owner seen on each sync date (identity only: no shares, no billing account).
"""
from decimal import Decimal, InvalidOperation

from core import TZ, db, find_all, now_iso
from hri_matching import norm


async def owners_on(horse_id: str, day: str) -> list[dict]:
    return await find_all("horse_owners", {"horse_id": horse_id, "from": {"$lte": day}, "$or": [{"to": None}, {"to": {"$gte": day}}]})


async def shares_on(horse_id: str, day: str) -> list[dict]:
    """Verified dated shares with each owner's account name and Yardman reference."""
    rows = await owners_on(horse_id, day) if horse_id else []
    accts = {a["id"]: a for a in await find_all("accounts", {"id": {"$in": [o.get("account_id") for o in rows]}}, proj={"_id": 0, "id": 1, "name": 1, "external_ref": 1})} if rows else {}
    return [{"account_id": o.get("account_id"), "name": (accts.get(o.get("account_id")) or {}).get("name"), "share": o.get("share"),
             "yardman_ref": (accts.get(o.get("account_id")) or {}).get("external_ref")} for o in rows]


PLACEHOLDERS = {"owner not registered", "owner type unavailable until horse named"}  # HRI text, not an owner


async def observe(horse_id: str, h: dict, on: str, source: str, run_id: str | None = None) -> None:
    """One observation per horse, date and owner; earlier observations are never changed."""
    if not (h.get("owner") or "").strip() or norm(h["owner"]) in PLACEHOLDERS:
        return
    key = {"horse_id": horse_id, "observed_on": on, "owner_key": norm(h["owner"])}
    await db.hri_owner_observations.update_one(key, {"$setOnInsert": {
        **key, "hri_id": h.get("hri_id"), "owner_name": h["owner"].strip(), "owner_account": h.get("owner_account"),
        "owner_review_reason": h.get("owner_review_reason"), "source": source, "run_id": run_id, "created_at": now_iso()},
        "$max": {"owner_verified": bool(h.get("owner_account") or h.get("owner_verified"))}}, upsert=True)


async def backfill_from_snapshots() -> int:
    """Dated observations from every stored HRI snapshot (its insert time is the date it was observed)."""
    reg = {x["hri_id"]: x["id"] for x in await find_all("horses", {"hri_id": {"$ne": None}}, proj={"_id": 0, "id": 1, "hri_id": 1}, limit=20000)}
    n = 0
    async for s in db.hri_horses.find({"hri_id": {"$in": list(reg)}}):
        on = s.get("observed_on") or s["_id"].generation_time.astimezone(TZ).date().isoformat()
        if "owner_verified" not in s:  # older snapshots kept no account id; their colours were only verified after a unique owner match
            s["owner_verified"] = bool(s.get("verified"))
        await observe(reg[s["hri_id"]], s, on, "hri_snapshot", s.get("run_id"))
        n += 1
    return n


def _view(o: dict, basis: str, account: str | None = None) -> dict:
    return {"name": o["owner_name"], "account": o.get("owner_account") or account, "verified": bool(o.get("owner_verified")),
            "observed_on": o["observed_on"], "basis": basis, "source": "HRI"}


async def _account_of(o: dict | None) -> str | None:
    """The HRI account number identifies the owner, not the date: older snapshots kept none, so it comes from any sync that matched the same owner."""
    if not o or o.get("owner_account") or not o.get("owner_verified"):
        return None
    x = await db.hri_owner_observations.find_one({"owner_key": o["owner_key"], "owner_account": {"$ne": None}}, {"_id": 0, "owner_account": 1}, sort=[("observed_on", -1)])
    return (x or {}).get("owner_account")


async def hri_owner_on(horse_id: str, day: str) -> dict | None:
    """The HRI owner for that day: seen that day, else last seen before it, else (labelled) only a later observation."""
    if not horse_id:
        return None
    real = {"$nin": list(PLACEHOLDERS)}
    before = await db.hri_owner_observations.find_one({"horse_id": horse_id, "owner_key": real, "observed_on": {"$lte": day}}, {"_id": 0}, sort=[("observed_on", -1), ("created_at", -1)])
    if before:
        return _view(before, "observed_on_date" if before["observed_on"] == day else "last_observed_before", await _account_of(before))
    later = await db.hri_owner_observations.find_one({"horse_id": horse_id, "owner_key": real, "observed_on": {"$gt": day}}, {"_id": 0}, sort=[("observed_on", 1)])
    return _view(later, "later_observation_only", await _account_of(later)) if later else None


def allocation(owners: list[dict], hri: dict | None = None) -> dict:
    """complete = shares add up to 100% and every owner has a Yardman account; otherwise the activity is kept and the gap is named."""
    if not owners:
        if hri:
            return {"status": "unresolved", "reason": "Yardman account mapping required" if hri["verified"] else "HRI owner not verified · Yardman account mapping required"}
        return {"status": "unresolved", "reason": "No owner on record for this date"}
    try:
        total = sum(Decimal(str(o.get("share") or "0")) for o in owners)
    except InvalidOperation:
        return {"status": "unresolved", "reason": "An ownership share is not a number"}
    if total != 1:
        return {"status": "unresolved", "reason": f"Ownership shares add up to {total * 100:g}%, not 100%"}
    if any(not o.get("yardman_ref") for o in owners):
        return {"status": "unresolved", "reason": "An owner has no Yardman billing account"}
    return {"status": "complete", "reason": None}

