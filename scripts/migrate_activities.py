"""Additive upgrade of earlier chat 'instruction' / plan records into V1 activities. Keeps every original field; never deletes."""
import asyncio
import sys

sys.path.insert(0, "/app/backend")
from core import db, local_date, today_local, now_iso  # noqa: E402
from activities import category_for  # noqa: E402
from safety import require_preview  # noqa: E402

require_preview("migrate_activities")

STATUS = {"planned": "planned", "reported_done": "reported_completed", "cancelled": "cancelled"}


async def main():
    n = 0
    async for p in db.plans.find({"subtype": {"$in": ["instruction", "exercise_plan", "feed_change", "movement"]}, "upgraded_to_activity": {"$ne": True}}, {"_id": 0}):
        hids = p.get("horse_ids") or ([p["horse_id"]] if p.get("horse_id") else [])
        pd = local_date(p["planned_for"]) if p.get("planned_for") else None
        timed = bool(p.get("planned_for")) and not p["planned_for"].endswith("T00:00:00+00:00")
        src = {**(p.get("source") or {}), "author_id": p.get("created_by"), "at": p.get("created_at")}
        await db.plans.update_one({"id": p["id"]}, {"$set": {
            "legacy_subtype": p["subtype"], "subtype": "activity", "upgraded_to_activity": True, "origin_type": p["subtype"],
            "category": category_for({"type": p["subtype"], "title": p.get("text"), "notes": p.get("notes")}), "horse_ids": hids,
            "status": STATUS.get(p.get("status"), p.get("status")), "planned_date": pd, "time_specified": timed,
            "planned_for": p.get("planned_for") if timed else None, "verification": "source_reported", "source": src,
            "day_keys": sorted({d for d in (pd, local_date(p.get("created_at")) or today_local()) if d}), "updated_at": now_iso()}})
        n += 1
    print("upgraded", n)


asyncio.run(main())
