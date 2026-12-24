"""Who owned a horse on the day of an activity. Two separate sources, never merged:
- horse_owners: dated ownership shares, where they have been recorded;
- hri_owner_observations: the registered HRI owner seen on each sync date (identity only).
An owner is shown whenever one is known; a warning appears only when the owner is unknown, ambiguous or uncertain for that date.
"""
from decimal import Decimal, InvalidOperation

from core import TZ, db, find_all, now_iso
from hri_matching import norm


async def owners_on(horse_id: str, day: str) -> list[dict]:
    return await find_all("horse_owners", {"horse_id": horse_id, "from": {"$lte": day}, "$or": [{"to": None}, {"to": {"$gte": day}}]})


async def shares_on(horse_id: str, day: str) -> list[dict]:
    """Dated shares with each owner's account name."""
    rows = await owners_on(horse_id, day) if horse_id else []
    accts = {a["id"]: a for a in await find_all("accounts", {"id": {"$in": [o.get("account_id") for o in rows]}}, proj={"_id": 0, "id": 1, "name": 1, "external_ref": 1})} if rows else {}
    return [{"account_id": o.get("account_id"), "name": (accts.get(o.get("account_id")) or {}).get("name"), "share": o.get("share"),
             "yardman_ref": (accts.get(o.get("account_id")) or {}).get("external_ref")} for o in rows]


PLACEHOLDERS = {"owner not registered", "owner type unavailable until horse named"}  # HRI text, not an owner


async def observe(horse_id: str, h: dict, on: str, source: str, run_id: str | None = None) -> None:
    """One observation per horse, date and owner; first sighting is never changed. last_seen_at orders same-day changes (A → B → A shows A)."""
    if not (h.get("owner") or "").strip() or norm(h["owner"]) in PLACEHOLDERS:
        return
    key = {"horse_id": horse_id, "observed_on": on, "owner_key": norm(h["owner"])}
    seen = now_iso()
    ins = {**key, "hri_id": h.get("hri_id"), "owner_name": h["owner"].strip(), "owner_account": h.get("owner_account"),
           "owner_review_reason": h.get("owner_review_reason"), "source": source, "run_id": run_id, "created_at": seen}
    op = {"$max": {"owner_verified": bool(h.get("owner_account") or h.get("owner_verified"))}}
    if source == "hri_snapshot":  # re-reading stored snapshots at start-up must not reorder what was seen
        ins["last_seen_at"] = seen
    else:
        op["$max"]["last_seen_at"] = seen
    await db.hri_owner_observations.update_one(key, {"$setOnInsert": ins, **op}, upsert=True)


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
    """Older snapshots kept no account number: use one only if every matched sighting of this owner name gave the same single account."""
    if not o or o.get("owner_account") or not o.get("owner_verified"):
        return None
    accts = await db.hri_owner_observations.distinct("owner_account", {"owner_key": o["owner_key"], "owner_account": {"$ne": None}})
    return accts[0] if len(accts) == 1 else None  # two accounts sharing a name: never guess


async def hri_owner_on(horse_id: str, day: str) -> dict | None:
    """The HRI owner for that day: seen that day, else last seen before it, else (labelled) only a later observation."""
    if not horse_id:
        return None
    real = {"$nin": list(PLACEHOLDERS)}
    before = await db.hri_owner_observations.find_one({"horse_id": horse_id, "owner_key": real, "observed_on": {"$lte": day}}, {"_id": 0}, sort=[("observed_on", -1), ("last_seen_at", -1), ("created_at", -1)])
    if before:
        return _view(before, "observed_on_date" if before["observed_on"] == day else "last_observed_before", await _account_of(before))
    later = await db.hri_owner_observations.find_one({"horse_id": horse_id, "owner_key": real, "observed_on": {"$gt": day}}, {"_id": 0}, sort=[("observed_on", 1), ("last_seen_at", 1)])
    return _view(later, "later_observation_only", await _account_of(later)) if later else None


def _shares_total(owners: list[dict]):
    try:
        return sum(Decimal(str(o.get("share") or "0")) for o in owners)
    except InvalidOperation:
        return None


def allocation(owners: list[dict], hri: dict | None = None) -> dict:
    """Whether recorded shares split the activity (complete = shares add up to 100%). Never invented; not needed to show the owner."""
    if not owners:
        return {"status": "unresolved", "reason": "No ownership shares recorded" if hri else "No owner on record for this date"}
    total = _shares_total(owners)
    if total is None:
        return {"status": "unresolved", "reason": "An ownership share is not a number"}
    if total != 1:
        return {"status": "unresolved", "reason": f"Ownership shares add up to {total * 100:g}%, not 100%"}
    return {"status": "complete", "reason": None}


def owner_status(owners: list[dict], hri: dict | None) -> dict:
    """known / ambiguous / uncertain / unknown, with a warning only when the owner genuinely is not established for that date."""
    if owners:
        total = _shares_total(owners)
        if total == 1:
            return {"state": "known", "warning": None}
        return {"state": "uncertain", "warning": "Ownership shares are not a valid number" if total is None else f"Ownership shares add up to {total * 100:g}%"}
    if not hri:
        return {"state": "unknown", "warning": "No owner on record for this date"}
    if not hri["verified"]:
        return {"state": "ambiguous", "warning": "Owner could not be confirmed in HRI"}
    if hri["basis"] == "later_observation_only":
        return {"state": "uncertain", "warning": "Owner first seen in HRI after this date"}
    return {"state": "known", "warning": None}

