"""Editing a structured chat message: the same sheet, resubmitted. Unchanged horses keep their records (and any ticks);
changed or removed horses have their records withdrawn and the new details recorded; a horse whose work was already
acted on (ticked, dosed, rescheduled, travelled) is locked. The edited message moves to the bottom of the chat, marked Edited."""
from fastapi import APIRouter, Depends, HTTPException

from core import db, now_iso, find_all, active_member, has_perm, audit, clean, users_by_id, WITHDRAWABLE
from structured import StructuredIn

router = APIRouter(prefix="/api")
RECORDS = ("plans", "treatment_instructions", "measurements", "observations", "service_requests", "events", "activities", "charge_candidates")


def _idx(e: dict) -> int:
    return int(e["id"].rsplit(":", 1)[1])


async def _linked(mid: str, e: dict) -> tuple[dict, list[str]]:
    """The records this one entry created ({collection: [ids]}) and their operations."""
    import ledger
    i = _idx(e)
    q = {"source.message_id": mid, "source.item_idx": {"$in": [i, 1000 + i]}}
    recs, ops = {}, set()
    for c in RECORDS:
        for r in await db[c].find(q, {"_id": 0}).to_list(50):
            recs.setdefault(c, []).append(r["id"])
            if c in ("plans", "treatment_instructions", "measurements", "observations", "service_requests"):
                ops.add(r.get("op_id") or ledger.op_key(c, r, r.get("source")))
    return recs, list(ops)


async def _acted(mid: str, e: dict) -> str | None:
    """Why this horse's entry can no longer change, or None."""
    from portals import JOBS
    v = e.get("values") or {}
    if (e.get("record") or {}).get("linked"):
        return "it already completed or cancelled an earlier request"
    if e["type"] == "going_racing":
        t = await db.transport_trips.find_one({"date": v.get("race_date"), "$or": [{f"horses.{e['horse_id']}.went": {"$in": [True, False]}},
                                                                                      {"completed": {"$ne": None, "$exists": True}, "racecourse": v.get("racecourse")}]}, {"_id": 1})
        return "the driver has already ticked this trip" if t else None
    recs, ops = await _linked(mid, e)
    for coll, *_ in JOBS.values():
        if ops and await db[coll].find_one({"op_id": {"$in": ops}, "$or": [{"done": True}, {"pending": True}]}, {"_id": 1}):
            return "it has already been ticked in the portal"
    for p in await db.plans.find({"id": {"$in": recs.get("plans", [])}}, {"_id": 0, "history": 1}).to_list(50):
        if any((h.get("source") or {}).get("message_id") != mid for h in p.get("history") or []):
            return "its work has already been updated in a portal or Dailies"
    if ops and await db.operations.find_one({"id": {"$in": ops}, "outcomes.0": {"$exists": True}}, {"_id": 1}):
        return "the work was rescheduled or cancelled after it was posted"
    ins = recs.get("treatment_instructions", [])
    if ins and await db.administrations.find_one({"instruction_id": {"$in": ins}, "status": {"$in": ["given", "not_given"]}}, {"_id": 1}):
        return "doses have already been confirmed"
    return None


async def _withdraw(mid: str, e: dict, actor: str):
    recs, ops = await _linked(mid, e)
    mark = {"withdrawn": True, "withdrawn_at": now_iso(), "withdrawn_by": actor, "withdrawn_reason": "structured message edited"}
    for c, ids in recs.items():
        if c in WITHDRAWABLE:
            await db[c].update_many({"id": {"$in": ids}}, {"$set": mark})
    if ops:
        await db.operations.update_many({"id": {"$in": ops}}, {"$set": mark})
    await db.structured_entries.update_one({"id": e["id"]}, {"$set": mark})


def _same(t: str, old: dict, new: dict) -> bool:
    if t == "going_racing":  # the trip itself; staff, driver and note are updated in place on every horse
        return all(old["values"].get(k) == new["values"].get(k) for k in ("race_date", "racecourse"))
    return old.get("values") == new.get("values")


@router.get("/messages/{mid}/edits")
async def edit_versions(mid: str, member: dict = Depends(active_member)):
    """Every version of an edited message, newest first: what it said, who sent or changed it, and when."""
    from chat import membership
    m = await db.messages.find_one({"id": mid}, {"_id": 0})
    if not m or m.get("deleted"):
        raise HTTPException(404, "Message not found")
    await membership(member, m["channel_id"])
    h = m.get("edit_history") or []
    us = await users_by_id([m["author_id"]] + [x["by"] for x in h if x.get("by")])
    name = lambda u: us.get(u, {}).get("name") or (m.get("author_name") if u == m["author_id"] else "Someone")
    texts = [x.get("text") for x in h] + [m.get("text")]
    sts = [x.get("structured") for x in h] + [m.get("structured")]
    whens = [m.get("first_created_at") or m["created_at"]] + [x["at"] for x in h]
    whos = [m["author_id"]] + [x.get("by") or m["author_id"] for x in h]
    out = [{"n": i, "text": texts[i], "structured": sts[i] if m.get("kind") == "structured" else None, "at": whens[i], "by_name": name(whos[i]),
            "original": i == 0, "current": i == len(h)} for i in range(len(h) + 1)]
    return out[::-1]


@router.put("/messages/{mid}/structured")
async def edit_structured(mid: str, body: StructuredIn, member: dict = Depends(active_member)):
    from structured import _validate
    from chat import membership
    m = await db.messages.find_one({"id": mid}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Message not found")
    await membership(member, m["channel_id"])
    if m.get("deleted") or m.get("kind") != "structured" or not m.get("structured") or m.get("forwarded"):
        raise HTTPException(400, "Only a posted structured entry can be edited")
    if m["author_id"] != member["user_id"] and not has_perm(member, "chat.edit_structured_any"):
        raise HTTPException(403, "You can edit your own entries; office managers can edit anyone's")
    if body.type != m["structured"]["type"]:
        raise HTTPException(422, "The category can't be changed — delete the message and post a new one")
    new = await _validate(member, body)
    from datetime import timedelta
    from core import now_dt
    claim = await db.messages.update_one({"id": mid, "$or": [{"st_edit_claim": {"$exists": False}}, {"st_edit_claim": {"$lt": (now_dt() - timedelta(seconds=60)).isoformat()}}]},
                                         {"$set": {"st_edit_claim": now_iso()}})
    if not claim.modified_count:  # two people saving the same message at once: the second waits for the first
        raise HTTPException(409, "Someone else is saving a change to this message — try again in a moment")
    try:
        return await _apply(m, mid, body, new, member)
    finally:
        await db.messages.update_one({"id": mid}, {"$unset": {"st_edit_claim": ""}})


async def _apply(m: dict, mid: str, body: StructuredIn, new: list, member: dict) -> dict:
    from structured import _save, _text, TYPES
    m = {k: v for k, v in (await db.messages.find_one({"id": mid}, {"_id": 0}) or m).items() if k != "st_edit_claim"}
    old = await find_all("structured_entries", {"message_id": mid}, sort=[("id", 1)], limit=200)
    by_h = {e["horse_id"]: e for e in old}
    keep, add, drop = {}, [], []
    for n in new:
        o = by_h.get(n["horse_id"])
        if o and _same(body.type, o, n):
            keep[o["horse_id"]] = n
        else:
            add.append(n)
    drop = [o for o in old if o["horse_id"] not in keep]
    for o in drop:  # nothing is changed unless every changed horse may change
        why = await _acted(mid, o)
        if why:
            raise HTTPException(409, f"{o['horse_name']} can't be changed or removed — {why}. Correct it in the portal or Dailies instead.")
    for o in drop:
        await _withdraw(mid, o, member["user_id"])
    at = now_iso()
    for o in old:  # Going Racing: staff, driver and note follow the edit on every horse kept
        if o["horse_id"] in keep and o.get("values") != keep[o["horse_id"]]["values"]:
            await db.structured_entries.update_one({"id": o["id"]}, {"$set": {"values": keep[o["horse_id"]]["values"], "updated_at": at}})
    text = _text(body.type, new)
    source = {"message_id": mid, "channel_id": m["channel_id"], "author_id": m["author_id"], "author_name": m.get("author_name"),
              "at": m.get("entered_at") or m.get("first_created_at") or m["created_at"], "submitted_at": at, "text": text, "structured": True, "edited": True}
    start = max([_idx(o) for o in old] + [-1]) + 1
    rows = await _save(member, body.type, add, source, {"message_id": mid, "channel_id": m["channel_id"]}, start)
    live = {e["horse_id"]: e for e in await find_all("structured_entries", {"message_id": mid}, limit=200)}
    st = {"type": body.type, "label": TYPES[body.type]["label"],
          "entries": [{k: live[n["horse_id"]].get(k) for k in ("id", "horse_id", "horse_name", "values", "status")} for n in new if n["horse_id"] in live]}
    await db.messages.update_one({"id": mid}, {"$set": {"structured": st, "text": text, "edited": True, "edited_at": at, "edited_by": member["user_id"],
                                                        "first_created_at": m.get("first_created_at") or m["created_at"], "created_at": at},
                                               "$push": {"edit_history": {"text": m.get("text"), "structured": m["structured"], "at": at, "by": member["user_id"]}}})
    await audit(member["user_id"], "message.edit_structured", "message", mid, {"kept": len(keep), "added": len(rows), "withdrawn": len(drop)})
    failed = [r for r in rows if r.get("status") != "saved"]
    return {**clean({**m, "structured": st, "text": text, "edited": True, "edited_at": at, "created_at": at}), "failed": len(failed)}
