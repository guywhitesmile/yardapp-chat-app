"""Managing an existing piece of work from Dailies or a supplier portal: reschedule, cancel, not done, correct a completion.
Always the SAME activity (its plan and operation); per horse when one instruction covers several; reasons and people kept in history."""
from datetime import date as _date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, uid, now_iso, active_member, has_perm, record_event, today_local, find_all, audit

router = APIRouter()
CAT_PERM = {"vet": "portal.vet", "farriery": "portal.farrier", "clipping": "portal.clipping", "chiropractor": "portal.chiropractor", "physio": "portal.physio"}
CAT_KIND = {"vet": "vet", "farriery": "farrier", "clipping": "clipping", "chiropractor": "chiropractor", "physio": "physio"}
ACTIONS = {"reschedule": ("planned",), "cancel": ("planned",), "not_done": ("planned",), "reopen": ("reported_completed", "cancelled", "not_done")}
WORD = {"reschedule": "Rescheduled", "cancel": "Cancelled", "not_done": "Not done", "reopen": "Completion corrected (reopened)"}
SUPPLIER = {"visiting_vet": "vet", "farrier": "farrier", "clipper": "clipper", "chiropractor": "chiropractor", "physio": "physio"}  # who moved it, as Dailies shows it


class OutcomeIn(BaseModel):
    action: str
    reason: str
    horse_ids: Optional[list[str]] = None
    new_date: Optional[str] = None
    expected_version: Optional[int] = None


def can_manage(member: dict, category: str) -> bool:
    return has_perm(member, "tasks.manage_all") or (category in CAT_PERM and has_perm(member, CAT_PERM[category]))


async def _plans_of(op: dict) -> list:
    ids = [l["id"] for l in op.get("links") or [] if l["collection"] == "plans"]
    return await find_all("plans", {"id": {"$in": ids}, "withdrawn": {"$ne": True}}, limit=100) if ids else []


async def _untick(op_id: str, horse_ids: set, member: dict, reason: str):
    """A completion ticked in a portal is kept as history but no longer counts (and so is no longer charged)."""
    import portals
    for kind, (coll, *_r) in portals.JOBS.items():
        for j in await find_all(coll, {"op_id": op_id, "done": True}, limit=50):
            if set(j.get("horse_ids") or []) & horse_ids:
                await db[coll].update_one({"date": j["date"], "row_id": j["row_id"], "done": True},
                                          {"$set": {"done": False, "undone_by": member["user_id"], "undone_by_name": member.get("name"), "undone_at": now_iso(), "undone_reason": reason}})
                await record_event(member["user_id"], f"{kind}.undone", j.get("horse_ids") or [], now_iso(), f"{j['title']}: completion corrected — {reason} ({member.get('name')})",
                                   ref={"collection": coll, "id": j["row_id"]}, status="observed")


@router.post("/portal/outcome/{op_id}")
@router.post("/operations/{op_id}/outcome")
async def outcome(op_id: str, body: OutcomeIn, member: dict = Depends(active_member)):
    import ledger
    if body.action not in ACTIONS:
        raise HTTPException(422, "Unknown action")
    reason = (body.reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(422, "Give a short reason")
    op = await db.operations.find_one({"id": op_id, "merged_into": None}, {"_id": 0})
    if not op:
        raise HTTPException(404, "Not found")
    if not can_manage(member, op.get("category")):
        raise HTTPException(403, "You can't change this work")
    if not (op.get("category") in CAT_PERM and has_perm(member, CAT_PERM[op["category"]])):
        await ledger.get_visible(member, op_id)  # managers: their usual horse / chat visibility applies
    if body.expected_version is not None and op.get("version") != body.expected_version:
        raise HTTPException(409, "This work changed since you opened it — reload and try again")
    new_date = None
    if body.action == "reschedule":
        try:
            new_date = _date.fromisoformat(body.new_date or "").isoformat()
        except ValueError:
            raise HTTPException(422, "Choose the new date")
        if new_date < today_local():
            raise HTTPException(422, "The new date can't be in the past")
        if new_date == (op.get("occurred_date") or ""):
            raise HTTPException(422, "Choose a different date")
    plans = await _plans_of(op)
    if not plans:
        raise HTTPException(409, "This work can't be changed here")
    want = set(body.horse_ids or op.get("horse_ids") or [])
    if not want <= set(op.get("horse_ids") or []):
        raise HTTPException(422, "Horse not part of this work")
    frm = ACTIONS[body.action]
    touched = []
    for p in plans:
        mine = set(p.get("horse_ids") or []) & want
        if not mine:
            continue
        if p.get("status") not in frm:
            who = next((h.get("by_name") for h in reversed(p.get("history") or []) if h.get("to") == p.get("status")), None)
            raise HTTPException(409, f"Already {p.get('status', '').replace('_', ' ')}" + (f" by {who}" if who else "") + " — reload to see the latest")
        target = p
        if mine != set(p.get("horse_ids") or []):  # one horse of several: its own record joins the same activity, the others are untouched
            rest = [h for h in p["horse_ids"] if h not in mine]
            target = {**{k: v for k, v in p.items() if k not in ("_id", "op_id")}, "id": uid(), "horse_ids": sorted(mine), "horse_id": sorted(mine)[0], "split_from": p["id"],
                      "history": [*(p.get("history") or []), {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "split_from": p["id"]}], "version": 1}
            r = await db.plans.update_one({"id": p["id"], "status": p["status"], "version": p.get("version")},
                                          {"$set": {"horse_ids": rest, "horse_id": rest[0], "updated_at": now_iso()}, "$inc": {"version": 1},
                                           "$push": {"history": {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "split_to": target["id"], "horses": sorted(mine)}}})
            if not r.modified_count:
                raise HTTPException(409, "This work changed at the same time — reload and try again")
            await db.plans.insert_one(target)
            target = await db.plans.find_one({"id": target["id"]}, {"_id": 0})
        h = {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "from": target["status"], "reason": reason, "action": body.action}
        if body.action == "reschedule":
            st = {"planned_date": new_date, "planned_for": new_date, "occurred_date": new_date}
            h.update({"to": "planned", "from_date": target.get("planned_date"), "to_date": new_date})
        elif body.action == "cancel":
            st, h["to"] = {"status": "cancelled", "cancel_reason": reason}, "cancelled"
        elif body.action == "not_done":
            st, h["to"] = {"status": "not_done", "not_done_reason": reason}, "not_done"
        else:
            st, h["to"] = {"status": "planned", "results_pending": False}, "planned"
        r = await db.plans.update_one({"id": target["id"], "status": target["status"], "version": target.get("version")},
                                      {"$set": {**st, "updated_at": now_iso()}, "$inc": {"version": 1}, "$push": {"history": h}})
        if not r.modified_count:
            raise HTTPException(409, "Someone else changed this work at the same time — reload to see the latest")
        if body.action == "reopen":
            await _untick(op_id, mine, member, reason)
        await ledger.sync(member["user_id"], "plans", await db.plans.find_one({"id": target["id"]}, {"_id": 0}), {"at": now_iso(), "author_id": member["user_id"]}, op_id=op_id,
                          role="outcome" if target["id"] != p["id"] else "record")
        touched.append(target["id"])
    entry = {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "action": body.action, "reason": reason, "horse_ids": sorted(want),
             **({"by_as": SUPPLIER[member["role"]]} if member.get("role") in SUPPLIER else {}),
             **({"from_date": next((p.get("planned_date") for p in plans if set(p.get("horse_ids") or []) & want), None), "to_date": new_date} if new_date else {})}
    await db.operations.update_one({"id": op_id}, {"$push": {"outcomes": entry}, **({"$addToSet": {"day_keys": new_date}} if new_date else {})})
    await record_event(member["user_id"], f"activity.{body.action}", sorted(want), now_iso(),
                       f"{op.get('title')}: {WORD[body.action]}" + (f" to {new_date}" if new_date else "") + f" — {reason} ({member.get('name')})",
                       ref={"collection": "operations", "id": op_id}, status="observed")
    await audit(member["user_id"], f"activity.{body.action}", "operations", op_id, entry)
    import notify_ops
    await notify_ops.work_changed(op_id, body.action, sorted(want), member, new_date)
    return {"ok": True, "plans": touched, "op": await db.operations.find_one({"id": op_id}, {"_id": 0, "history": 0, "evidence": 0})}


def day_changes(op: dict, day: str) -> list:
    """"Changes to arrangements" for a day: reschedules / cancellations made that day, or of work that was due that day."""
    from core import local_date
    out = []
    es = op.get("outcomes") or []
    for i, e in enumerate(es):
        if e.get("action") not in ("reschedule", "cancel"):
            continue
        if e["action"] == "cancel" and any(x.get("action") == "reopen" for x in es[i + 1:]):
            continue  # the cancellation was taken back
        made = local_date(e["at"]) == day if e.get("at") else False
        due = e.get("from_date") if e["action"] == "reschedule" else (e.get("from_date") or op.get("occurred_date"))
        if made or due == day:
            out.append({"action": e["action"], "from_date": due, "to_date": e.get("to_date"), "reason": e.get("reason"), "by_name": e.get("by_name"),
                        "by_as": e.get("by_as"), "at": e.get("at"), "made_today": made, "horse_ids": e.get("horse_ids") or []})
    return out


def moved_info(op: dict, day: str) -> dict:
    """For a Dailies row: was this work moved away from this day, or onto it (with who, when and why)."""
    out = {}
    for e in op.get("outcomes") or []:
        if e.get("action") != "reschedule":
            continue
        if e.get("from_date") == day:
            out["moved_to"] = {k: e.get(k) for k in ("to_date", "reason", "by_name", "by_as", "at")}
        if e.get("to_date") == day:
            out["moved_from"] = {k: e.get(k) for k in ("from_date", "reason", "by_name", "by_as", "at")}
    last = next((e for e in reversed(op.get("outcomes") or []) if e.get("action") in ("cancel", "not_done", "reopen")), None)
    if last:
        out["last_outcome"] = {k: last.get(k) for k in ("action", "reason", "by_name", "by_as", "at", "horse_ids")}
    return out


def options_for(row: dict, member: dict, day: str) -> list:
    st = row.get("state")
    if not can_manage(member, row.get("category")) or row.get("moved_to") or row.get("plan_backed") is False:
        return []  # only work with a plan behind it can be moved / cancelled here (the menu never offers what can't be saved)
    if st in ("planned", "rescheduled", "unconfirmed"):
        return ["reschedule", "cancel", "not_done"] + (["results_pending"] if row.get("category") == "vet" and not row.get("portal_pending") else [])
    if st in ("reported_completed", "verified_completed", "cancelled", "confirmed_not_done"):
        return ["reopen"]
    return []
