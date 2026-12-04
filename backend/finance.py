"""One shared financial summary. Henry's Dailies and Heather's Accounts both use these status classes, this permission scope
and this arithmetic, so the two views always agree for the same selection. Every matching record is counted (no page limit)."""
from decimal import Decimal

from core import db, allowed_horse_ids, has_perm, money

CLASSES = {
    "outstanding": ["potential", "pending", "needs_information", "queried", "deferred"],
    "approved": ["approved"],
    "rejected": ["rejected"],
    "transferred": ["exported", "transfer_pending", "posted", "reconciled", "transfer_uncertain", "recorded_in_yardman_manual"],
    "closed_other": ["converted", "reversal_required", "reversed"],
}
OUTSTANDING = CLASSES["outstanding"]
TRANSFERRED = CLASSES["transferred"]
HELD_DUP = ("possible_duplicate", "duplicate_after_merge", "already_in_yardman")
YARDMAN = "not connected: Yardman is a MOCK adapter, so nothing is checked against, or posted to, the real Yardman"
DEFINITIONS = {
    "outstanding": "Waiting for a decision: potential (flagged from chat), pending, needs information, queried, deferred",
    "held": "Outstanding but held for investigation: queried, possible or confirmed duplicate, not yet linked to its activity, or changed since review",
    "approved": "Approved and not yet transferred",
    "rejected": "Declined (kept with its reason and history)",
    "transferred": "Exported, posting, posted, reconciled, uncertain transfer, or entered in Yardman by hand (MOCK adapter; not connected)",
    "closed_other": "Replaced by a real charge, reversal required, or reversed",
    "known_value": "Sum of charges with a known amount only; charges without an amount are counted separately and never valued",
}
PROJ = {"_id": 0, "id": 1, "status": 1, "service_date": 1, "amount": 1, "dup_status": 1, "changed_since_review": 1, "ready": 1}


def class_of(status: str) -> str:
    return next((k for k, v in CLASSES.items() if status in v), "closed_other")


def is_held(r: dict) -> bool:
    return r["status"] == "queried" or r.get("dup_status") in HELD_DUP or r.get("ready") is False or bool(r.get("changed_since_review"))


async def scope(member: dict) -> dict:
    """Object-level permission for every financial read and decision: the caller's horses only."""
    allowed = await allowed_horse_ids(member)
    return {} if allowed is None else {"horse_id": {"$in": list(allowed)}}


async def may_access(member: dict, c: dict) -> bool:
    allowed = await allowed_horse_ids(member)
    return allowed is None or c.get("horse_id") in allowed


class Bucket:
    def __init__(self):
        self.count, self.known_count, self.value, self.ids = 0, 0, Decimal("0"), []

    def add(self, r: dict, keep_ids: bool):
        self.count += 1
        if r.get("amount") is not None:
            self.known_count += 1
            self.value += Decimal(str(r["amount"]))
        if keep_ids:
            self.ids.append(r["id"])

    def out(self, show_money: bool) -> dict:
        return {"count": self.count, "known_count": self.known_count, "unknown_count": self.count - self.known_count,
                "known_value": money(self.value) if show_money else None}


async def totals_for(member: dict, q: dict) -> dict:
    """Exact totals for any selection (Heather's queue tabs, reports, Ask), always within the caller's scope."""
    b = Bucket()
    async for r in db.charge_candidates.find({"$and": [await scope(member), q]}, PROJ):
        b.add(r, False)
    return b.out(has_perm(member, "rates.view"))


async def summary(member: dict, date: str | None = None, keep_ids: bool = False) -> dict:
    """All-date totals per status class, plus the outstanding charges split relative to `date` (on, before, after, held)."""
    cls = {k: Bucket() for k in CLASSES}
    split = {k: Bucket() for k in ("on_date", "before_date", "after_date", "held")}
    on_date_any = Bucket()
    async for r in db.charge_candidates.find(await scope(member), PROJ):
        c = class_of(r["status"])
        cls[c].add(r, False)
        if date and r.get("service_date") == date:
            on_date_any.add(r, False)
        if c != "outstanding":
            continue
        sd = r.get("service_date") or ""
        k = "held" if is_held(r) else "on_date" if (date and sd == date) else "before_date" if (not date or sd < date) else "after_date"
        split[k].add(r, keep_ids)
    show = has_perm(member, "rates.view")
    res = {"scope": "all dates, every record you may see", "date": date,
           "classes": {k: b.out(show) for k, b in cls.items()},
           "outstanding_split": {k: b.out(show) for k, b in split.items()},
           "service_date_total": on_date_any.out(show) if date else None,
           "definitions": DEFINITIONS, "yardman": YARDMAN}
    if keep_ids:
        res["ids"] = {k: b.ids for k, b in split.items()}
    return res
