"""Who owned a horse on the day of an activity (dated shares from horse_owners) and whether that allocation is complete
enough to bill. Current HRI owner data is shown on the horse record only; it never decides who is billed for a past day."""
from decimal import Decimal, InvalidOperation

from core import find_all


async def owners_on(horse_id: str, day: str) -> list[dict]:
    return await find_all("horse_owners", {"horse_id": horse_id, "from": {"$lte": day}, "$or": [{"to": None}, {"to": {"$gte": day}}]})


def allocation(owners: list[dict]) -> dict:
    """complete = shares add up to 100% and every owner has a Yardman account; otherwise the activity is kept and the gap is named."""
    if not owners:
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
