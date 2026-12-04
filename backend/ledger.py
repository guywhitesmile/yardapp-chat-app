"""Central operations ledger: one record per real-world yard event, the single source of current operational status.
Specialist collections (plans, service_requests, observations, measurements, treatment_instructions, administrations,
charge_candidates, invoice_lines) stay as detail records and carry `op_id`. Every writer calls `sync` after its own write."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, now_iso, local_date, has_perm, active_member, require_perm, allowed_horse_ids, audit, find_all

router = APIRouter(prefix="/api")
STATES = ("observed", "instructed", "planned", "rescheduled", "cancelled", "reported_completed", "verified_completed", "confirmed_not_done")
GROUPS = {"vet": "vet_treatments", "treatments": "vet_treatments", "monitoring": "monitoring", "observation": "monitoring",
          "exercise": "exercise_feeding", "feed": "exercise_feeding", "clipping": "services", "farriery": "services",
          "chiropractor": "services", "movements": "racing_movements", "racing_travel": "racing_movements", "general": "other"}
SERVICE_CAT = {"clipping": "clipping", "farrier": "farriery", "chiropractor": "vet"}
LOCKED = ("approved", "exported", "transfer_pending", "posted", "reconciled", "transfer_uncertain", "recorded_in_yardman_manual")


def derive(collection: str, r: dict) -> str | None:
    s = r.get("status")
    if collection == "plans":
        if s == "reported_completed" and r.get("verification") == "verified":
            return "verified_completed"
        return {"planned": "planned", "rescheduled": "rescheduled", "cancelled": "cancelled", "reported_completed": "reported_completed",
                "verified_completed": "verified_completed", "open": "observed"}.get(s, "planned")
    if collection == "service_requests":
        return {"requested": "planned", "scheduled": "planned", "completed": "verified_completed" if r.get("verified_by") else "reported_completed",
                "cancelled": "cancelled", "not_done": "confirmed_not_done"}.get(s, "planned")
    if collection in ("observations", "measurements"):
        return "observed"
    if collection == "treatment_instructions":
        return {"draft": "instructed", "active": "planned", "stopped": "cancelled", "completed": "verified_completed"}.get(s, "instructed")
    return None


def _category(collection: str, r: dict) -> str:
    if collection == "service_requests":
        return SERVICE_CAT.get(r.get("service"), "general")
    if collection == "measurements":
        return "monitoring"
    if collection == "observations":
        return "observation"
    if collection == "treatment_instructions":
        return "treatments"
    return r.get("category") or "general"


def _title(collection: str, r: dict) -> str:
    if collection == "service_requests":
        return f"{r['service'].title()}" + (f" — {r['detail']}" if r.get("detail") else "")
    if collection == "measurements":
        return f"{r.get('type', 'reading').title()} {r.get('value', '')}{r.get('unit', '')}".strip()
    if collection == "treatment_instructions":
        return f"{r.get('product') or 'Treatment'} {r.get('dose') or ''}{r.get('unit') or ''}".strip()
    return r.get("text") or r.get("notes") or collection


def _horses(r: dict) -> list:
    return [h for h in (r.get("horse_ids") or [r.get("horse_id")]) if h]


def op_key(collection: str, r: dict, source: dict | None) -> str:
    s = source or r.get("source") or {}
    if s.get("proposal_id") is not None and s.get("item_idx") is not None:
        return f"op_{s['proposal_id']}_{s['item_idx']}"
    return f"op_{collection}_{r['id']}"


def _timing(collection: str, r: dict, state: str, source: dict) -> dict:
    occ = r.get("completed_at") or r.get("administered_at") or r.get("occurred_at") or r.get("recorded_at")
    if state in ("planned", "rescheduled", "instructed"):
        occ = r.get("planned_for") or r.get("requested_for")
        if collection == "service_requests" and occ and (len(occ) <= 10 or "T00:00:00" in occ):
            return {"occurred_at": None, "occurred_date": occ[:10], "occurred_precision": "date"}
    precision = r.get("occurred_precision") or ("time" if occ and (r.get("time_specified", True) or state not in ("planned", "rescheduled")) else
                                                ("date" if r.get("planned_date") else "unknown"))
    return {"occurred_at": occ if precision == "time" else None,
            "occurred_date": r.get("occurred_date") or (local_date(occ) if occ else r.get("planned_date") or r.get("start_date")),
            "occurred_precision": precision}


async def sync(actor_id: str, collection: str, r: dict, source: dict | None = None, op_id: str | None = None, role: str = "record") -> str:
    """Idempotent: creates or updates the operation for this specialist record; safe to repeat after a crash or retry."""
    source = source or r.get("source") or {}
    oid = op_id or r.get("op_id") or op_key(collection, r, source)
    op = await db.operations.find_one({"id": oid}, {"_id": 0, "state": 1, "horse_outcomes": 1, "merged_into": 1})
    if op and op.get("merged_into"):
        oid = op["merged_into"]
        op = await db.operations.find_one({"id": oid}, {"_id": 0, "state": 1, "horse_outcomes": 1})
    hids = _horses(r)
    state = derive(collection, r)
    now = now_iso()
    ch = await db.channels.find_one({"id": source.get("channel_id")}, {"_id": 0, "confidential": 1}) if source.get("channel_id") else None
    st = {"updated_at": now, "pending": False}
    push = {}
    if state:
        outcomes = {**((op or {}).get("horse_outcomes") or {}), **{h: state for h in hids}}
        agg = state if len(set(outcomes.values())) <= 1 else "mixed"
        st.update({f"horse_outcomes.{h}": state for h in hids})
        st.update({"state": agg, "title": _title(collection, r), "category": _category(collection, r), **_timing(collection, r, state, source),
                   "verification": "verified" if state == "verified_completed" else "source_reported"})
        st["group"] = GROUPS.get(st["category"], "other")
        if r.get("verified_by"):
            st.update({"verified_by": r["verified_by"], "verified_at": r.get("verified_at")})
        if role == "completion" or state in ("reported_completed", "verified_completed") and source.get("author_id"):
            st.setdefault("completed_reported_by", source.get("author_id"))
        if not op or op.get("state") != agg:
            push["history"] = {"at": source.get("at") or now, "reported_at": source.get("at"), "processed_at": now, "by": actor_id,
                               "state": agg, "collection": collection, "record_id": r["id"], "message_id": source.get("message_id")}
    ins = {"id": oid, "created_at": now, "created_by": actor_id, "reported_at": source.get("at") or now, "reported_by": source.get("author_id") or actor_id,
           "merged_into": None}
    upd = {"$set": st, "$setOnInsert": {k: v for k, v in ins.items() if k not in st}, "$inc": {"version": 1},
           "$addToSet": {"links": {"collection": collection, "id": r["id"], "role": role}, "horse_ids": {"$each": hids}}}
    if source.get("message_id"):
        upd["$addToSet"]["evidence"] = {"role": role, "message_id": source["message_id"], "channel_id": source.get("channel_id"),
                                        "author_id": source.get("author_id"), "at": source.get("at"), "text": (source.get("text") or "")[:300]}
        upd["$addToSet"]["channel_ids"] = source.get("channel_id")
    if ch and ch.get("confidential"):
        st["confidential"] = True
    if push:
        upd["$push"] = push
    await db.operations.update_one({"id": oid}, upd, upsert=True)
    if r.get("op_id") != oid:
        await db[collection].update_one({"id": r["id"]}, {"$set": {"op_id": oid}})
    return oid


async def attach_charge(actor_id: str, op_id: str | None, charge: dict):
    """A charge only becomes `ready` (approvable) once it is linked to its operation; an interrupted write leaves it not ready."""
    if not op_id:
        return
    await db.operations.update_one({"id": op_id}, {"$addToSet": {"links": {"collection": "charge_candidates", "id": charge["id"], "role": "charge"}},
                                                   "$set": {"updated_at": now_iso()}})
    await db.charge_candidates.update_one({"id": charge["id"]}, {"$set": {"op_id": op_id, "ready": True}})


async def related_charges(op_id: str) -> list:
    return await find_all("charge_candidates", {"op_id": op_id})


async def correct(actor_id: str, op_id: str, changes: dict, source: dict) -> dict:
    """Corrections keep the original values in history; approved or transferred charges go to query, never silently change."""
    op = await db.operations.find_one({"id": op_id}, {"_id": 0})
    if not op:
        raise HTTPException(404, "Operation not found")
    allowed = {k: v for k, v in changes.items() if k in ("title", "occurred_at", "occurred_date", "occurred_precision", "horse_ids", "notes")}
    before = {k: op.get(k) for k in allowed}
    await db.operations.update_one({"id": op_id}, {"$set": {**allowed, "updated_at": now_iso()}, "$inc": {"version": 1},
                                                   "$push": {"history": {"at": source.get("at") or now_iso(), "processed_at": now_iso(), "by": actor_id,
                                                                         "state": op.get("state"), "correction": {"before": before, "after": allowed},
                                                                         "message_id": source.get("message_id")}}})
    for c in await related_charges(op_id):
        if c["status"] in LOCKED:
            await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"status": "queried" if c["status"] == "approved" else c["status"],
                                                                             "changed_after_approval": True, "query": f"Activity corrected after approval: {allowed}"},
                                                                    "$push": {"history": {"at": now_iso(), "by": actor_id, "action": "operation_corrected", "note": str(allowed)}}})
        elif c["status"] not in ("rejected", "converted", "reversed"):
            ch = {"description": allowed["title"]} if "title" in allowed else {}
            if allowed.get("occurred_date"):
                ch["service_date"] = allowed["occurred_date"]
            if ch:
                await db.charge_candidates.update_one({"id": c["id"]}, {"$set": ch, "$push": {"history": {"at": now_iso(), "by": actor_id, "action": "operation_corrected"}}})
    await audit(actor_id, "operation.correct", "operations", op_id, allowed)
    return await db.operations.find_one({"id": op_id}, {"_id": 0})


async def merge(actor_id: str, keep_id: str, dup_id: str, reason: str) -> dict:
    """Consolidate two operations found to be the same event: evidence, history and links all kept; duplicate charges held for review."""
    keep = await db.operations.find_one({"id": keep_id}, {"_id": 0})
    dup = await db.operations.find_one({"id": dup_id}, {"_id": 0})
    if not keep or not dup or dup.get("merged_into") or keep_id == dup_id:
        raise HTTPException(409, "Both operations must exist and not already be merged")
    order = {s: i for i, s in enumerate(STATES)}
    state = max([keep.get("state"), dup.get("state")], key=lambda s: order.get(s, -1))
    hist = sorted((keep.get("history") or []) + [{**h, "merged_from": dup_id} for h in dup.get("history") or []], key=lambda h: h.get("at") or "")
    hist.append({"at": now_iso(), "processed_at": now_iso(), "by": actor_id, "state": state, "merge": {"from": dup_id, "reason": reason}})
    await db.operations.update_one({"id": keep_id}, {"$set": {"state": state, "history": hist, "updated_at": now_iso(),
                                                              "horse_outcomes": {**(dup.get("horse_outcomes") or {}), **(keep.get("horse_outcomes") or {})}},
                                                     "$addToSet": {"evidence": {"$each": dup.get("evidence") or []}, "links": {"$each": dup.get("links") or []},
                                                                   "horse_ids": {"$each": dup.get("horse_ids") or []}, "channel_ids": {"$each": dup.get("channel_ids") or []}},
                                                     "$inc": {"version": 1}})
    await db.operations.update_one({"id": dup_id}, {"$set": {"merged_into": keep_id, "updated_at": now_iso()}})
    for ln in dup.get("links") or []:
        await db[ln["collection"]].update_one({"id": ln["id"]}, {"$set": {"op_id": keep_id}})
    seen, held = {}, []
    for c in sorted(await related_charges(keep_id), key=lambda c: (c["status"] not in LOCKED, c.get("created_at") or "")):
        if c["status"] in ("rejected", "converted", "reversed"):
            continue
        k = (c.get("service_code"), c.get("horse_id"), c.get("account_id"))
        if k in seen:
            await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"dup_status": "duplicate_after_merge", "dup_matches": [seen[k]], "ready": False},
                                                                    "$push": {"history": {"at": now_iso(), "by": actor_id, "action": "held_duplicate_after_merge"}}})
            held.append(c["id"])
        else:
            seen[k] = c["id"]
    await audit(actor_id, "operation.merge", "operations", keep_id, {"from": dup_id, "held_charges": held, "reason": reason})
    return {"kept": keep_id, "merged": dup_id, "held_duplicate_charges": held}


async def visible_filter(member: dict) -> dict:
    f = {"merged_into": None}
    if not has_perm(member, "incidents.read_all"):
        f["confidential"] = {"$ne": True}
    allowed = await allowed_horse_ids(member)
    if allowed is not None:
        f["horse_ids"] = {"$in": list(allowed)}
    return f


async def redact_evidence(member: dict, ops: list) -> list:
    mine = {m["channel_id"] async for m in db.memberships.find({"user_id": member["user_id"]}, {"channel_id": 1})}
    for o in ops:
        o["evidence"] = [e if e.get("channel_id") in mine else {**e, "text": None, "hidden": True} for e in o.get("evidence") or []]
    return ops


async def query(member: dict, extra: dict, limit: int = 50, sort=None) -> list:
    ops = await find_all("operations", {**await visible_filter(member), **extra}, sort=sort or [("updated_at", -1)], limit=limit)
    return await redact_evidence(member, ops)


async def integrity() -> dict:
    """Reports (never hides or auto-fixes) disagreements between operations and their specialist records."""
    out = {"state_mismatch": [], "charges_not_ready": [], "missing_record": []}
    async for o in db.operations.find({"merged_into": None}, {"_id": 0, "id": 1, "state": 1, "links": 1, "horse_outcomes": 1}):
        for ln in o.get("links") or []:
            if ln["collection"] in ("plans", "service_requests", "observations", "measurements", "treatment_instructions"):
                r = await db[ln["collection"]].find_one({"id": ln["id"]}, {"_id": 0})
                if not r:
                    out["missing_record"].append({"op": o["id"], **ln})
                    continue
                d = derive(ln["collection"], r)
                hs = _horses(r)
                if d and any((o.get("horse_outcomes") or {}).get(h) != d for h in hs) and ln.get("role") != "superseded":
                    out["state_mismatch"].append({"op": o["id"], "record": ln, "record_state": d, "op_outcomes": o.get("horse_outcomes")})
    async for c in db.charge_candidates.find({"ready": {"$ne": True}, "status": {"$in": ["potential", "pending", "needs_information"]}}, {"_id": 0, "id": 1}):
        out["charges_not_ready"].append(c["id"])
    out["ok"] = not any(out[k] for k in ("state_mismatch", "missing_record"))
    return out


class MergeIn(BaseModel):
    keep: str
    duplicate: str
    reason: str


@router.get("/operations")
async def list_ops(horse_id: str = "", date: str = "", group: str = "", member: dict = Depends(active_member)):
    f = {}
    if horse_id:
        f["horse_ids"] = horse_id
    if date:
        f["occurred_date"] = date
    if group:
        f["group"] = group
    return await query(member, f, limit=200)


@router.post("/operations/merge")
async def api_merge(body: MergeIn, member: dict = Depends(require_perm("tasks.manage_all"))):
    return await merge(member["user_id"], body.keep, body.duplicate, body.reason)


class CorrectIn(BaseModel):
    changes: dict
    reason: str = ""


@router.post("/operations/{op_id}/correct")
async def api_correct(op_id: str, body: CorrectIn, member: dict = Depends(require_perm("tasks.manage_all"))):
    return await correct(member["user_id"], op_id, body.changes, {"at": now_iso(), "author_id": member["user_id"], "reason": body.reason})


@router.get("/dailies2")
async def dailies2(date: str, member: dict = Depends(active_member)):
    """Ledger-based Dailies data (screens switch to it in Phase 3, after the design is approved)."""
    from core import horses_by_id
    ops = await query(member, {"$or": [{"occurred_date": date}, {"history.at": {"$regex": f"^{date}"}}]}, limit=500, sort=[("occurred_date", 1)])
    hs = await horses_by_id({h for o in ops for h in o.get("horse_ids") or []})
    groups = {}
    for o in ops:
        st = o.get("state")
        if st in ("planned", "rescheduled") and (o.get("occurred_date") or "9999") < date:
            st = "unconfirmed"
        groups.setdefault(o.get("group") or "other", []).append({"op_id": o["id"], "horses": [hs.get(h, {}).get("name") for h in o.get("horse_ids") or []],
                                                                 "title": o.get("title"), "state": st, "date": o.get("occurred_date"),
                                                                 "at": o.get("occurred_at"), "precision": o.get("occurred_precision"),
                                                                 "verification": o.get("verification")})
    out = {"date": date, "groups": groups, "counts": {g: len(v) for g, v in groups.items()}}
    if has_perm(member, "accounts.view"):
        from accounts import OUTSTANDING
        rows = await find_all("charge_candidates", {"$or": [{"service_date": date}, {"status": {"$in": OUTSTANDING}, "service_date": {"$lt": date}}]}, limit=1000)
        today = [r for r in rows if r["service_date"] == date and r["status"] in OUTSTANDING]
        prev = [r for r in rows if r["service_date"] < date]
        known = [r for r in today + prev if r.get("amount") is not None]
        out["accounts"] = {"today": len(today), "previous_outstanding": len(prev), "known_value": f"{sum(float(r['amount']) for r in known):.2f}",
                           "known_count": len(known), "unknown_amount_count": len(today) + len(prev) - len(known),
                           "reviewed_today": len([r for r in rows if r["service_date"] == date and r["status"] not in OUTSTANDING]),
                           "yardman": "not connected — reconciliation unavailable"}
    return out


@router.get("/admin/integrity")
async def api_integrity(member: dict = Depends(require_perm("users.manage"))):
    return await integrity()
