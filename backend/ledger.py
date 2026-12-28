"""Central operations ledger: one record per real-world yard event, the single source of current operational status.
Specialist collections (plans, service_requests, observations, measurements, treatment_instructions, administrations)
stay as detail records and carry `op_id`. Every writer calls `sync` after its own write;
a write journal plus `recover()` re-runs any follow-on update that was interrupted."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, uid, now_iso, real_now_iso, local_date, local_to_utc, has_perm, active_member, require_perm, allowed_horse_ids, audit, find_all, log

router = APIRouter(prefix="/api")
STATES = ("observed", "instructed", "planned", "rescheduled", "cancelled", "reported_completed", "verified_completed", "confirmed_not_done")
DONE = {"reported_completed", "verified_completed"}
NOT_DONE = {"cancelled", "confirmed_not_done"}
GROUPS = {"vet": "veterinary", "treatments": "treatments", "monitoring": "monitoring", "observation": "monitoring",
          "exercise": "exercise_feeding", "feed": "exercise_feeding", "clipping": "services", "farriery": "services",
          "chiropractor": "services", "physio": "services", "movements": "racing_movements", "racing_travel": "racing_movements", "general": "other"}
SERVICE_CAT = {"clipping": "clipping", "farrier": "farriery", "chiropractor": "chiropractor", "physio": "physio"}
SPECIALIST = ("plans", "service_requests", "observations", "measurements", "treatment_instructions")
TEMP_ALERT = 38.5


def derive(collection: str, r: dict) -> str | None:
    s = r.get("status")
    if collection == "plans":
        if s == "reported_completed" and r.get("verification") == "verified":
            return "verified_completed"
        return {"planned": "planned", "rescheduled": "rescheduled", "cancelled": "cancelled", "reported_completed": "reported_completed",
                "verified_completed": "verified_completed", "open": "observed", "not_done": "confirmed_not_done"}.get(s, "planned")
    if collection == "service_requests":
        return {"requested": "planned", "scheduled": "planned", "rescheduled": "rescheduled", "completed": "verified_completed" if r.get("verified_by") else "reported_completed",
                "cancelled": "cancelled", "not_done": "confirmed_not_done"}.get(s, "planned")
    if collection in ("observations", "measurements"):
        return "observed"
    if collection == "treatment_instructions":
        return {"draft": "instructed", "active": "planned", "stopped": "cancelled", "cancelled": "cancelled", "completed": "verified_completed"}.get(s, "instructed")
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
        return f"{r.get('type', 'reading').title()} {r.get('value', '')}{r.get('unit', '')}".strip() + (f" ({r['part_of_day']})" if r.get("part_of_day") else "")
    if collection == "treatment_instructions":
        return f"{r.get('product') or 'Treatment'} {r.get('dose') or ''}{r.get('unit') or ''}".strip()
    return r.get("text") or r.get("notes") or collection


def _horses(r: dict) -> list:
    return [h for h in (r.get("horse_ids") or [r.get("horse_id")]) if h]


def _abnormal(collection: str, r: dict) -> bool:
    if collection != "measurements" or r.get("type") != "temperature":
        return False
    try:
        return float(r.get("value")) >= TEMP_ALERT
    except (TypeError, ValueError):
        return False


def op_key(collection: str, r: dict, source: dict | None) -> str:
    s = source or r.get("source") or {}
    if s.get("proposal_id") is not None and s.get("item_idx") is not None:
        return f"op_{s['proposal_id']}_{s['item_idx']}"
    return f"op_{collection}_{r['id']}"


def _timing(collection: str, r: dict, state: str, source: dict) -> dict:
    if state in NOT_DONE and not r.get("completed_at"):  # a cancelled plan keeps the day it was planned for
        pf = r.get("planned_for") or r.get("requested_for") or ""
        d = r.get("planned_date") or (local_date(pf) if ("+" in pf or pf.endswith("Z")) else pf[:10] or None)
        return {"occurred_at": None, "occurred_date": d or (local_date(source["at"]) if source.get("at") else None), "occurred_precision": "date"}
    if r.get("administered_on") and not r.get("administered_at"):  # dose entered later with no time: its day, never the entry time
        return {"occurred_at": None, "occurred_date": r["administered_on"], "occurred_precision": "date"}
    occ = r.get("completed_at") or r.get("administered_at") or r.get("occurred_at") or r.get("recorded_at")
    if state in ("planned", "rescheduled", "instructed"):
        occ = r.get("planned_for") or r.get("requested_for")
        if collection == "service_requests" and occ and (len(occ) <= 10 or "T00:00:00" in occ or occ.endswith("T00:00")):
            return {"occurred_at": None, "occurred_date": occ[:10], "occurred_precision": "date"}
        if collection == "service_requests" and occ and len(occ) <= 16:  # a booking time given in chat is Dublin local time
            occ = local_to_utc(occ)
    precision = r.get("occurred_precision") or ("time" if occ and (r.get("time_specified", True) or state not in ("planned", "rescheduled")) else
                                                ("date" if r.get("planned_date") else "unknown"))
    return {"occurred_at": occ if precision == "time" else None,
            "occurred_date": r.get("corrected_occurred_date") or r.get("occurred_date") or (local_date(occ) if occ else r.get("planned_date") or r.get("start_date")),
            "occurred_precision": precision}


async def sync(actor_id: str, collection: str, r: dict, source: dict | None = None, op_id: str | None = None, role: str = "record") -> str:
    """Idempotent: creates or updates the operation for this specialist record; safe to repeat after a crash or retry.
    A journal entry is opened first and closed last, so an interrupted follow-on update is found and re-run by `recover()`."""
    source = source or r.get("source") or {}
    started = now_iso()
    fresh = await db.raw[collection].find_one({"id": r["id"]}, {"_id": 0})
    r = fresh or r  # always derive from the committed record, so a stale caller copy can't overwrite newer state
    oid = op_id or r.get("op_id") or op_key(collection, r, source)
    jid = uid()
    await db.write_journal.insert_one({"id": jid, "collection": collection, "record_id": r["id"], "op_id": oid, "role": role,
                                       "source": {k: v for k, v in source.items() if k in ("message_id", "channel_id", "author_id", "at", "text", "proposal_id", "item_idx")},
                                       "actor_id": actor_id, "status": "started", "at": now_iso()})
    pj = {"_id": 0, "state": 1, "horse_outcomes": 1, "merged_into": 1, "corrected": 1, "horse_ids": 1}
    op = await db.operations.find_one({"id": oid}, pj)
    if op and op.get("merged_into"):
        oid = op["merged_into"]
        op = await db.operations.find_one({"id": oid}, pj)
    hids = _horses(r)
    state = derive(collection, r)
    now = now_iso()
    ch = await db.channels.find_one({"id": source.get("channel_id")}, {"_id": 0, "confidential": 1}) if source.get("channel_id") else None
    st = {"updated_at": now}
    push = {}
    days = []
    # a record covering only some of the operation's horses (one horse's outcome) never rewrites the others' dates or title
    partial = bool(op) and bool(set(op.get("horse_ids") or []) - set(hids))
    if state:
        prev = (op or {}).get("horse_outcomes") or {}
        outcomes = {**prev, **{h: state for h in hids}}
        agg = state if len(set(outcomes.values())) <= 1 else "mixed"
        st.update({f"horse_outcomes.{h}": state for h in hids})
        timing = _timing(collection, r, state, source)
        st.update({f"horse_details.{h}": {"state": state, **timing, "record": f"{collection}:{r['id']}", "reported_at": source.get("at")} for h in hids})
        days = [d for d in (timing.get("occurred_date"), local_date(source.get("at")) if source.get("at") else None) if d]
        st.update({"state": agg, "category": _category(collection, r), "verification": "verified" if state == "verified_completed" else "source_reported"})
        corrected = (op or {}).get("corrected") or {}
        if "title" not in corrected and not partial:
            st["title"] = _title(collection, r)
        if not partial:
            st.update({k: v for k, v in timing.items() if k not in corrected})
        if r.get("stage"):
            st["stage"] = r["stage"]
        st["group"] = GROUPS.get(st["category"], "other")
        if source.get("structured_type"):
            st["structured_type"] = source["structured_type"]
        if collection == "measurements":
            st["abnormal"] = _abnormal(collection, r)
        if r.get("verified_by"):
            st.update({"verified_by": r["verified_by"], "verified_at": r.get("verified_at")})
        if role == "completion" or state in DONE and source.get("author_id"):
            st.setdefault("completed_reported_by", source.get("author_id"))
        if not op or op.get("state") != agg or any(prev.get(h) != state for h in hids):
            push["history"] = {"at": source.get("at") or now, "reported_at": source.get("at"), "processed_at": real_now_iso(), "by": actor_id,
                               "state": agg, "horse_states": {h: state for h in hids}, "collection": collection, "record_id": r["id"],
                               "message_id": source.get("message_id")}
    ins = {"id": oid, "created_at": now, "created_by": actor_id, "reported_at": source.get("at") or now, "reported_by": source.get("author_id") or actor_id,
           "merged_into": None}
    upd = {"$set": st, "$setOnInsert": {k: v for k, v in ins.items() if k not in st}, "$inc": {"version": 1},
           "$addToSet": {"links": {"collection": collection, "id": r["id"], "role": role}, "horse_ids": {"$each": hids}, "day_keys": {"$each": days}}}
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
        await db.raw[collection].update_one({"id": r["id"]}, {"$set": {"op_id": oid}})
    await db.write_journal.update_one({"id": jid}, {"$set": {"status": "done", "op_id": oid, "done_at": now_iso()}})
    await close_intents(collection, r["id"], started)
    return oid


async def add_evidence(op_id: str | None, role: str, source: dict, detail: str | None = None):
    """Links a further message (a repeat confirmation or extra detail) to an existing operation without changing its status."""
    if not op_id or not source.get("message_id"):
        return
    op = await db.operations.find_one({"id": op_id}, {"_id": 0, "merged_into": 1})
    oid = (op or {}).get("merged_into") or op_id
    ch = await db.channels.find_one({"id": source.get("channel_id")}, {"_id": 0, "confidential": 1}) if source.get("channel_id") else None
    upd = {"$addToSet": {"evidence": {"role": role, "message_id": source["message_id"], "channel_id": source.get("channel_id"), "author_id": source.get("author_id"),
                                      "at": source.get("at"), "text": (source.get("text") or "")[:300]}, "channel_ids": source.get("channel_id"),
                         **({"day_keys": local_date(source["at"])} if source.get("at") else {})},
           "$set": {"updated_at": now_iso(), **({"confidential": True} if (ch or {}).get("confidential") else {})}, "$inc": {"version": 1}}
    if detail:
        upd["$push"] = {"details": {"at": source.get("at"), "message_id": source["message_id"], "text": detail[:300]}}
    await db.operations.update_one({"id": oid}, upd)


async def close_intents(collection: str, rid: str, before: str):
    await db.write_journal.update_many({"collection": collection, "record_id": rid, "status": "intent", "at": {"$lte": before}},
                                       {"$set": {"status": "done", "done_at": now_iso()}})


async def _linked_records(op: dict) -> list:
    out = []
    for ln in op.get("links") or []:
        if ln["collection"] in SPECIALIST:
            r = await db[ln["collection"]].find_one({"id": ln["id"]}, {"_id": 0})
            if r:
                out.append((ln["collection"], r))
    return out


CORRECTABLE = ("title", "occurred_at", "occurred_date", "occurred_precision", "horse_ids", "notes", "detail")


async def correct(actor_id: str, op_id: str, changes: dict, source: dict, expected_version: int | None = None) -> dict:
    """Canonical values live on the operation; linked records are updated too and keep their originals in history.
    Approved or transferred charges go to query; open charges follow the correction and are re-checked before approval."""
    op = await db.operations.find_one({"id": op_id, "merged_into": None}, {"_id": 0})
    if not op:
        raise HTTPException(404, "Operation not found")
    if expected_version is not None and op.get("version") != expected_version:
        raise HTTPException(409, "This record changed since you opened it — reload and try again")
    allowed = {k: v for k, v in changes.items() if k in CORRECTABLE}
    if not allowed:
        raise HTTPException(400, f"Nothing to correct — allowed: {', '.join(CORRECTABLE)}")
    before = {k: op.get(k) for k in allowed}
    st = {**{k: v for k, v in allowed.items() if k != "detail"}, "updated_at": now_iso(), **{f"corrected.{k}": True for k in allowed}}
    old_h, new_h = list(op.get("horse_ids") or []), allowed.get("horse_ids")
    swap = dict(zip(old_h, new_h)) if new_h is not None and len(old_h) == len(new_h) == 1 else {}
    if new_h is not None:
        outs = op.get("horse_outcomes") or {}
        st["horse_outcomes"] = {(swap.get(h, h)): s for h, s in outs.items() if swap.get(h, h) in new_h} | {h: op.get("state") for h in new_h if h not in {swap.get(x, x) for x in outs}}
        if "title" not in allowed:
            st.pop("corrected.title", None)
    res = await db.operations.update_one({"id": op_id, "version": op.get("version")}, {"$set": st, "$inc": {"version": 1},
                                                   "$push": {"history": {"at": source.get("at") or now_iso(), "processed_at": real_now_iso(), "by": actor_id,
                                                                         "state": op.get("state"), "correction": {"before": before, "after": allowed, "reason": source.get("reason")},
                                                                         "message_id": source.get("message_id")}}})
    if res.matched_count != 1:
        raise HTTPException(409, "This record changed at the same time — reload and try again")
    for coll, r in await _linked_records(op):
        ch = {}
        if new_h is not None:
            if r.get("horse_ids") is not None:
                ch["horse_ids"] = [swap.get(h, h) for h in r["horse_ids"] if swap.get(h, h) in new_h] or list(new_h)
            if r.get("horse_id"):
                nh = swap.get(r["horse_id"], r["horse_id"])
                ch["horse_id"] = nh if nh in new_h else new_h[0]
        if allowed.get("occurred_date"):
            ch["corrected_occurred_date"] = allowed["occurred_date"]
        if "title" in allowed:
            ch["corrected_title"] = allowed["title"]
        if "detail" in allowed and coll == "service_requests":
            ch["detail"] = allowed["detail"]
        if ch:
            await db[coll].update_one({"id": r["id"]}, {"$set": ch, "$push": {"history": {"at": now_iso(), "by": actor_id, "action": "corrected_via_operation",
                                                                                           "before": {k: r.get(k) for k in ch}, "op_id": op_id}}})
            await close_intents(coll, r["id"], now_iso())
    await audit(actor_id, "operation.correct", "operations", op_id, allowed)
    return await db.operations.find_one({"id": op_id}, {"_id": 0})


async def resolve_outcomes(records: list, history: list) -> tuple[dict, list]:
    """Per horse, the latest evidence in time wins; terminal records that disagree (done vs cancelled/not done) are kept as a conflict."""
    rec_h = {r["id"]: _horses(r) for _, r in records}
    final = {r["id"]: derive(c, r) for c, r in records}
    last_at = {}
    for h in history:
        if h.get("record_id") in final:
            last_at[h["record_id"]] = max(last_at.get(h["record_id"], ""), h.get("at") or "")
    by_horse = {}
    for rid, hs in rec_h.items():
        for hh in hs:
            by_horse.setdefault(hh, []).append((last_at.get(rid, ""), final[rid], rid))
    outcomes, conflicts = {}, []
    for hh, ev in by_horse.items():
        ev.sort()
        outcomes[hh] = ev[-1][1]
        terms = {s for _, s, _ in ev if s in DONE | NOT_DONE}
        if terms & DONE and terms & NOT_DONE:
            conflicts.append({"horse_id": hh, "evidence": [{"at": a, "state": s, "record_id": r} for a, s, r in ev]})
    return outcomes, conflicts


async def merge(actor_id: str, keep_id: str, dup_id: str, reason: str) -> dict:
    """Consolidate two operations found to be the same event: evidence, history and links all kept; status re-resolved from
    chronological evidence per horse; disagreements kept as a conflict for review; duplicate charges held, never deleted."""
    keep = await db.operations.find_one({"id": keep_id}, {"_id": 0})
    dup = await db.operations.find_one({"id": dup_id}, {"_id": 0})
    if not keep or not dup or dup.get("merged_into") or keep.get("merged_into") or keep_id == dup_id:
        raise HTTPException(409, "Both operations must exist and not already be merged")
    hist = sorted((keep.get("history") or []) + [{**h, "merged_from": dup_id} for h in dup.get("history") or []], key=lambda h: h.get("at") or "")
    links = keep.get("links") or []
    links += [ln for ln in dup.get("links") or [] if ln not in links]
    records = await _linked_records({"links": links})
    outcomes, conflicts = await resolve_outcomes(records, hist)
    for hh in set(keep.get("horse_ids") or []) | set(dup.get("horse_ids") or []):
        outcomes.setdefault(hh, (keep.get("horse_outcomes") or {}).get(hh) or (dup.get("horse_outcomes") or {}).get(hh) or keep.get("state"))
    state = next(iter(set(outcomes.values()))) if len(set(outcomes.values())) == 1 else "mixed"
    hist.append({"at": now_iso(), "processed_at": real_now_iso(), "by": actor_id, "state": state, "merge": {"from": dup_id, "reason": reason, "conflicts": len(conflicts)}})
    st = {"state": state, "history": hist, "updated_at": now_iso(), "horse_outcomes": outcomes, "conflicts": conflicts, "needs_review": bool(conflicts),
          "confidential": bool(keep.get("confidential") or dup.get("confidential"))}
    await db.operations.update_one({"id": keep_id}, {"$set": st,
                                                     "$addToSet": {"evidence": {"$each": dup.get("evidence") or []}, "links": {"$each": dup.get("links") or []},
                                                                   "horse_ids": {"$each": dup.get("horse_ids") or []}, "channel_ids": {"$each": dup.get("channel_ids") or []}},
                                                     "$inc": {"version": 1}})
    await db.operations.update_one({"id": dup_id}, {"$set": {"merged_into": keep_id, "updated_at": now_iso()}})
    for ln in dup.get("links") or []:
        await db[ln["collection"]].update_one({"id": ln["id"]}, {"$set": {"op_id": keep_id}})
    await audit(actor_id, "operation.merge", "operations", keep_id, {"from": dup_id, "reason": reason, "conflicts": conflicts})
    return {"kept": keep_id, "merged": dup_id, "state": state, "conflicts": conflicts}


def state_as_of(o: dict, day: str) -> str | None:
    s = view_as_of(o, day)
    return s["state"] if s else None


def view_as_of(o: dict, day: str) -> dict | None:
    """What the yard knew at the end of `day` (Dublin), rebuilt from history ordered by when each fact was reported, with
    processing time as tie-break. Later verification, corrections and outcomes are excluded."""
    hist = sorted((h for h in o.get("history") or [] if h.get("at")), key=lambda h: (h.get("reported_at") or h["at"], h.get("processed_at") or ""))
    known = [h for h in hist if local_date(h.get("reported_at") or h["at"]) <= day]
    if not [h for h in known if h.get("state")]:
        return None
    outcomes, state = {}, None
    for h in known:
        outcomes.update(h.get("horse_states") or {})
        state = h.get("state") or state
    title = o.get("title")
    for h in reversed([h for h in hist if h not in known and h.get("correction")]):
        title = (h["correction"].get("before") or {}).get("title") or title
    verified = state == "verified_completed"
    return {"state": state, "horse_outcomes": outcomes or None, "title": title, "verification": "verified" if verified else "source_reported",
            "abnormal": bool(o.get("abnormal"))}


async def visible_filter(member: dict) -> dict:
    f = {"merged_into": None, "pending": {"$ne": True}}
    if not has_perm(member, "incidents.read_all"):
        f["confidential"] = {"$ne": True}
    allowed = await allowed_horse_ids(member)
    if allowed is not None:
        f["horse_ids"] = {"$in": list(allowed)}
    return f


async def redact(member: dict, ops: list) -> list:
    """Hide everything about horses outside the member's scope and messages from groups they're not in (text, author, links)."""
    allowed = await allowed_horse_ids(member)
    mine = {m["channel_id"] async for m in db.memberships.find({"user_id": member["user_id"]}, {"channel_id": 1})}
    hidden_names = []
    if allowed is not None:
        extra = {h for o in ops for h in o.get("horse_ids") or []} - set(allowed)
        hidden_names = [n for h in await find_all("horses", {"id": {"$in": list(extra)}}, proj={"_id": 0, "name": 1, "aliases": 1, "stable_name": 1})
                        for n in [h.get("name"), h.get("stable_name"), *(h.get("aliases") or [])] if n]
    for o in ops:
        if allowed is not None and set(o.get("horse_ids") or []) - set(allowed):
            o["horse_ids"] = [h for h in o["horse_ids"] if h in allowed]
            o["horse_outcomes"] = {h: s for h, s in (o.get("horse_outcomes") or {}).items() if h in allowed}
            o["horse_details"] = {h: s for h, s in (o.get("horse_details") or {}).items() if h in allowed}
            o["partial"] = True
            vis = set(o["horse_outcomes"].values())
            o["state"] = next(iter(vis)) if len(vis) == 1 else ("mixed" if vis else o.get("state"))
            o.pop("conflicts", None)
        hidden_msgs = set()
        ev = []
        for e in o.get("evidence") or []:
            if e.get("channel_id") in mine:
                ev.append(e)
            else:
                hidden_msgs.add(e.get("message_id"))
                ev.append({"role": e.get("role"), "at": e.get("at"), "hidden": True})
        o["evidence"] = ev
        o["history"] = [{k: v for k, v in h.items() if k not in ("by", "message_id", "horse_states")} | {"hidden": True}
                        if h.get("message_id") in hidden_msgs else ({**h, "horse_states": {x: s for x, s in (h.get("horse_states") or {}).items() if allowed is None or x in allowed}})
                        for h in o.get("history") or []]
        o["links"] = [ln for ln in o.get("links") or [] if ln["collection"] not in ("charge_candidates", "invoice_lines")]  # retired billing links
        for n in hidden_names:
            o["title"] = re.sub(re.escape(n), "another horse", o.get("title") or "", flags=re.I)
        o.pop("channel_ids", None)
    return ops


async def query(member: dict, extra: dict, limit: int = 50, sort=None, count: bool = False):
    """Permission filter is AND-ed with the caller's filter, so query parameters can never widen or replace it."""
    q = {"$and": [await visible_filter(member), extra]}
    ops = await redact(member, await find_all("operations", q, sort=sort or [("updated_at", -1)], limit=limit))
    return (ops, await db.operations.count_documents(q)) if count else ops


async def get_visible(member: dict, op_id: str) -> dict:
    ops = await query(member, {"id": op_id}, limit=1)
    if not ops:
        raise HTTPException(404, "Not found")
    return ops[0]


async def recover() -> dict:
    """Finds and re-runs interrupted follow-on writes: open journal entries and specialist records with no operation."""
    fixed = {"journal": 0, "intents": 0, "unlinked": 0}
    from datetime import timedelta
    from core import now_dt
    stale = (now_dt() - timedelta(seconds=60)).isoformat()
    seen = set()
    async for j in db.write_journal.find({"status": "intent", "at": {"$lt": stale}}, {"_id": 0}):
        k = (j["collection"], j["record_id"])
        if k not in seen:
            seen.add(k)
            r = await db.raw[j["collection"]].find_one({"id": j["record_id"]}, {"_id": 0})
            if r:
                await sync("system:recover", j["collection"], r, r.get("source"))
                fixed["intents"] += 1
            else:
                await db.write_journal.update_many({"collection": k[0], "record_id": k[1], "status": "intent"}, {"$set": {"status": "write_never_happened"}})
    async for j in db.write_journal.find({"status": "started"}, {"_id": 0}):
        r = await db[j["collection"]].find_one({"id": j["record_id"]}, {"_id": 0})
        if r:
            await sync(j["actor_id"], j["collection"], r, j.get("source") or r.get("source"), op_id=j.get("op_id"), role=j.get("role", "record"))
            fixed["journal"] += 1
        await db.write_journal.update_one({"id": j["id"]}, {"$set": {"status": "recovered" if r else "record_missing", "done_at": now_iso()}})
    for coll in SPECIALIST:
        async for r in db[coll].find({"$or": [{"op_id": None}, {"op_id": {"$exists": False}}]}, {"_id": 0}):
            await sync("system:recover", coll, r, r.get("source"))
            fixed["unlinked"] += 1
    import portals
    import meds
    fixed["portal_ticks"] = await portals.recover_effects()  # ticks / confirmations saved but whose follow-on writes were interrupted
    fixed["administrations"] = await meds.recover_effects()
    if any(fixed.values()):
        log.warning("ledger recover: %s", fixed)
    return fixed


def _minute_ago() -> str:
    from datetime import timedelta
    from core import now_dt
    return (now_dt() - timedelta(seconds=60)).isoformat()


async def integrity() -> dict:
    """Reports (never hides or auto-fixes) disagreements between operations and their specialist records."""
    out = {"state_mismatch": [], "missing_record": [], "open_journal": [], "conflicts": []}
    async for o in db.operations.find({"merged_into": None}, {"_id": 0, "id": 1, "state": 1, "links": 1, "horse_outcomes": 1, "conflicts": 1}):
        if o.get("conflicts"):
            out["conflicts"].append(o["id"])
        for ln in o.get("links") or []:
            if ln["collection"] in SPECIALIST:
                r = await db[ln["collection"]].find_one({"id": ln["id"]}, {"_id": 0})
                if not r:
                    out["missing_record"].append({"op": o["id"], **ln})
                    continue
                d = derive(ln["collection"], r)
                if d and not o.get("conflicts") and any((o.get("horse_outcomes") or {}).get(h) != d for h in _horses(r)) and ln.get("role") != "superseded" \
                        and not any(x["collection"] != ln["collection"] or x["id"] != ln["id"] for x in o["links"] if x["collection"] in SPECIALIST):
                    out["state_mismatch"].append({"op": o["id"], "record": ln, "record_state": d, "op_outcomes": o.get("horse_outcomes")})
    out["open_journal"] = [j["id"] async for j in db.write_journal.find({"status": {"$in": ["started", "intent"]}, "at": {"$lt": _minute_ago()}}, {"id": 1})]
    out["ok"] = not any(out[k] for k in ("state_mismatch", "missing_record", "open_journal"))
    return out


class MergeIn(BaseModel):
    keep: str
    duplicate: str
    reason: str


@router.get("/operations")
async def list_ops(horse_id: str = "", date: str = "", group: str = "", before: str = "", inclusive: int = 0, cursor: str = "", member: dict = Depends(active_member)):
    f = {}
    if horse_id:
        f["horse_ids"] = horse_id
    if date:
        f["occurred_date"] = date
    if group:
        f["group"] = group
    if cursor:  # stable compound cursor "date|id": every record reached exactly once, however many share a date
        d, _, i = cursor.partition("|")
        f["$or"] = [{"occurred_date": {"$lt": d[:10]}}, {"occurred_date": d[:10], "id": {"$lt": i}}]
        return await _sectioned(horse_id, await query(member, f, limit=200, sort=[("occurred_date", -1), ("id", -1)]))
    if before and inclusive:  # older clients: the whole boundary day, then older days, so a busy day is never cut in half
        day = await query(member, {**f, "occurred_date": before[:10]}, limit=5000, sort=[("updated_at", -1), ("id", -1)])
        older = await query(member, {**f, "occurred_date": {"$lt": before[:10]}}, limit=200, sort=[("occurred_date", -1), ("updated_at", -1)])
        return await _sectioned(horse_id, day + older)
    if before:  # a long horse history is read a page at a time, newest first
        f["occurred_date"] = {"$lt": before[:10]}
    return await _sectioned(horse_id, await query(member, f, limit=200, sort=[("occurred_date", -1), ("id", -1)] if horse_id else None))


async def _sectioned(horse_id: str, ops: list[dict]) -> list[dict]:
    if horse_id:  # a horse's records carry their chat category's section, so the summary and the history agree
        from structured import annotate
        await annotate(horse_id, ops)
    return ops


@router.get("/operations/{op_id}")
async def get_op(op_id: str, member: dict = Depends(active_member)):
    from core import users_by_id, horses_by_id
    o = await get_visible(member, op_id)
    us = await users_by_id({e.get("author_id") for e in o["evidence"]} | {o.get("verified_by")} | {h.get("by") for h in o["history"]})
    hs = await horses_by_id(o.get("horse_ids") or [])
    chans = {c["id"]: c["name"] for c in await find_all("channels", {}, proj={"_id": 0, "id": 1, "name": 1})}
    o["horses"] = [{"id": h, "name": hs.get(h, {}).get("name"), "state": (o.get("horse_outcomes") or {}).get(h)} for h in o.get("horse_ids") or []]
    for e in o["evidence"]:
        e["who"] = us.get(e.get("author_id"), {}).get("name")
        e["where"] = chans.get(e.get("channel_id"))
    for h in o["history"]:
        h["who"] = us.get(h.get("by"), {}).get("name") if h.get("by") and not str(h.get("by")).startswith("system") else None
    o["verified_by_name"] = us.get(o.get("verified_by"), {}).get("name")
    return o


async def _manage_access(member: dict, op_id: str):
    await get_visible(member, op_id)


@router.post("/operations/merge")
async def api_merge(body: MergeIn, member: dict = Depends(require_perm("tasks.manage_all"))):
    await _manage_access(member, body.keep)
    await _manage_access(member, body.duplicate)
    full = await db.operations.find_one({"id": body.duplicate}, {"_id": 0, "horse_ids": 1})
    allowed = await allowed_horse_ids(member)
    if allowed is not None and set((full or {}).get("horse_ids") or []) - set(allowed):
        raise HTTPException(403, "One of these records includes horses outside your area")
    return await merge(member["user_id"], body.keep, body.duplicate, body.reason)


class CorrectIn(BaseModel):
    changes: dict
    reason: str = ""
    expected_version: int | None = None


@router.post("/operations/{op_id}/correct")
async def api_correct(op_id: str, body: CorrectIn, member: dict = Depends(require_perm("tasks.manage_all"))):
    await _manage_access(member, op_id)
    full = await db.operations.find_one({"id": op_id}, {"_id": 0, "horse_ids": 1})
    allowed = await allowed_horse_ids(member)
    if allowed is not None and (set(full.get("horse_ids") or []) | set(body.changes.get("horse_ids") or [])) - set(allowed):
        raise HTTPException(403, "This record includes horses outside your area")
    return await correct(member["user_id"], op_id, body.changes, {"at": now_iso(), "author_id": member["user_id"], "reason": body.reason}, body.expected_version)


SAY_SHORT = {"observed": "noted", "instructed": "asked for", "planned": "planned", "rescheduled": "moved", "cancelled": "cancelled",
             "reported_completed": "done", "verified_completed": "done", "confirmed_not_done": "not done", "unconfirmed": "not confirmed", "mixed": "in progress"}


def _summary(rows: list) -> tuple[str, list]:
    exc = [r for r in rows if r.get("abnormal") or r["state"] == "unconfirmed"]
    parts = []
    for r in rows[:3]:
        t = re.sub(r"\s+", " ", (r["title"] or "")).strip()
        parts.append(f"{t[:40]}{'…' if len(t) > 40 else ''} {SAY_SHORT.get(r['state'], '')}".strip())
    return " · ".join(parts) + (f" · +{len(rows) - 3} more" if len(rows) > 3 else ""), [
        f"{', '.join(n for n in r['horses'] if n)}: {r['title']}" + (" — high" if r.get("abnormal") else " — not confirmed") for r in exc]


def horse_rows(o: dict, v: dict, past: bool) -> list:
    """One Dailies row per distinct horse outcome: horses in one instruction with different outcomes are shown separately,
    each with its own status and dates. Returns [(horse_ids, current_state, state_on_day, timing)]."""
    hids = o.get("horse_ids") or []
    now_o, day_o = o.get("horse_outcomes") or {}, (v.get("horse_outcomes") or {}) if past else {}
    det = o.get("horse_details") or {}
    base = {k: o.get(k) for k in ("occurred_date", "occurred_at", "occurred_precision")}
    key = (lambda h: (now_o.get(h), day_o.get(h), (det.get(h) or {}).get("occurred_date")))
    if len(hids) < 2 or len({key(h) for h in hids}) < 2:
        return [(hids, o.get("state"), v.get("state"), base)]
    out = {}
    for h in hids:
        out.setdefault(key(h), []).append(h)
    return [(hs, now_o.get(hs[0]) or o.get("state"), day_o.get(hs[0]) or v.get("state"),
             {k: (det.get(hs[0]) or {}).get(k, base[k]) for k in base}) for hs in out.values()]


@router.get("/dailies2")
async def dailies2(date: str, member: dict = Depends(active_member)):
    """Ledger-based Dailies. For past days each row carries the status known at the end of that day (`state_on_day`)
    as well as today's current status (`state`), so later outcomes never rewrite history."""
    from core import horses_by_id, today_local
    from portals import _day
    date = _day(date)
    ops = await query(member, {"$or": [{"occurred_date": date}, {"day_keys": date}, {"history.at": {"$regex": f"^{date}"}}, {"outcomes.at": {"$regex": f"^{date}"}}]}, limit=10000, sort=[("occurred_date", 1)])  # a busy day is never cut short
    # medication courses are shown as the Treatments & Medication checklist (meds.py), not again as rows here
    ins_ids = {l["id"] for o in ops for l in o.get("links") or [] if l.get("collection") == "treatment_instructions"}
    in_checklist, course_note = set(), {}
    for i in await db.treatment_instructions.find({"id": {"$in": list(ins_ids)}, "course": {"$exists": True}}, {"_id": 0, "id": 1, "course.status": 1}).to_list(2000):
        st_ = i["course"]["status"]
        if st_ in ("scheduled", "cancelled"):
            in_checklist.add(i["id"])
        else:  # shown here, but clearly not part of the Dailies checklist
            course_note[i["id"]] = ("Not scheduled in Dailies — only a trainer, vet or barn manager can issue a course" if st_ == "not_scheduled"
                                   else "Not scheduled — the same course was already sent")
    ops = [o for o in ops if not any(l.get("collection") == "treatment_instructions" and l["id"] in in_checklist for l in o.get("links") or [])]
    leavers = await leavers_day(date, member)
    lv_msgs = {r["message_id"] for r in leavers}
    if lv_msgs:  # Leavers show as their own card in Horse Monitoring, not again as feeding/temperature rows
        ops = [o for o in ops if not (o.get("evidence") and all(ev.get("message_id") in lv_msgs for ev in o["evidence"]))]
    import daycards
    from core import allowed_horse_ids, get_config
    allowed = await allowed_horse_ids(member)
    th = float((await get_config("thresholds", {"temperature_c": 38.5}))["temperature_c"])
    cards, carded = await daycards.monitoring(date, lambda h: allowed is None or h in allowed, th)
    # temperatures, weights and oats are shown on their own Horse Monitoring cards, not again as rows
    ops = [o for o in ops if not any(l.get("id") in carded for l in o.get("links") or [])]
    note_of = lambda o: next((course_note[l["id"]] for l in o.get("links") or [] if l.get("collection") == "treatment_instructions" and l["id"] in course_note), None)
    hs = await horses_by_id({h for o in ops for h in o.get("horse_ids") or []})
    past = date < today_local()
    import outcomes as oc
    SUPPLIER_CATS = ("vet", "farriery", "clipping", "chiropractor", "physio")
    groups, changes = {}, {}
    for o in ops:
        touched = False
        banner = set()  # horses whose work due this day was cancelled or moved away: told only in the banner ("*" = every horse)
        if o.get("category") in SUPPLIER_CATS:
            for c in oc.day_changes(o, date):
                touched = touched or c["made_today"]
                if c["from_date"] == date and not (c["action"] == "reschedule" and o.get("occurred_date") == date):  # moved back to this day: it is this day's work again
                    banner |= set(c["horse_ids"] or ["*"])
                changes.setdefault(GROUPS.get(o.get("category")) or o.get("group") or "other", []).append(
                    {**c, "horses": [hs.get(h, {}).get("name") for h in c["horse_ids"] or o.get("horse_ids") or []], "title": o.get("title"), "category": o.get("category"), "op_id": o["id"]})
        on_day = view_as_of(o, date) if past else None
        if past and on_day is None and (o.get("occurred_date") or "") != date:
            continue
        v = on_day or {}
        mv = oc.moved_info(o, date)
        for hids, row_state, day_state, det in horse_rows(o, v, past):
            st = row_state
            if st in ("planned", "rescheduled") and (det.get("occurred_date") or "9999") < today_local():
                st = "unconfirmed"
            row_mv = {k: x for k, x in mv.items() if k != "moved_to" or (det.get("occurred_date") or date) != date}
            if o.get("category") in SUPPLIER_CATS and not member.get("_portal") and banner and ("*" in banner or banner & set(hids)):
                continue  # Henry, any day incl. past ones: cancelled / moved-away work is in "Changes to arrangements", never also a work card
            if o.get("category") in SUPPLIER_CATS and not past and (
                    (det.get("occurred_date") or date) != date and not row_mv.get("moved_from") and not row_mv.get("moved_to") and touched  # only touched today: it belongs to its own day
                    or not member.get("_portal") and (row_mv.get("moved_to") or st == "cancelled")):  # Henry: told in the banner (portals keep them greyed)
                continue  # moved away, cancelled, or only touched today: told in "Changes to arrangements", not as work for this day
            groups.setdefault(GROUPS.get(o.get("category")) or o.get("group") or "other", []).append({
                **row_mv, "version": o.get("version"),
                "op_id": o["id"], "row_id": f"{o['id']}:{','.join(hids)}" if len(hids) < len(o.get("horse_ids") or []) else o["id"], "category": o.get("category"),
                "plan_backed": any(lk.get("collection") == "plans" for lk in o.get("links") or []),
                "horses": [hs.get(h, {}).get("name") for h in hids], "horse_ids": list(hids), "partial": o.get("partial", False),
                "title": v.get("title") or o.get("title"), "state": st, "state_on_day": (day_state or "not_yet_reported") if past else st, "course_note": note_of(o),
                "date": det.get("occurred_date"), "at": det.get("occurred_at"), "precision": det.get("occurred_precision"), "stage": o.get("stage"),
                "verification": v.get("verification", "source_reported") if past else o.get("verification"),
                "abnormal": (v.get("abnormal", False) if past else o.get("abnormal", False)), "needs_review": False if past else o.get("needs_review", False)})
    out = {"date": date, "past": past, "groups": groups, "changes": changes, "counts": {g: len(v) for g, v in groups.items()}, "summaries": {}, "exceptions": {}}
    for g, rows in groups.items():
        out["summaries"][g], out["exceptions"][g] = _summary([{**r, "state": r["state_on_day"] if past else r["state"]} for r in rows])
    # the medication checklist travels in the same answer, so every Dailies screen shows the same numbers at the same moment
    import meds
    out["meds"] = await meds.meds_day(date, member)
    out["counts"]["treatments"] = out["meds"]["open"]
    out["leavers"] = leavers
    out["cards"] = cards
    out["counts"]["monitoring"] = out["counts"].get("monitoring", 0) + len(leavers) + sum(len(v) for v in cards.values())
    out["trips"] = await daycards.racing(date)
    if out["trips"]:
        out["counts"]["racing_movements"] = out["counts"].get("racing_movements", 0) + len(out["trips"])
    import portals
    for kind, (coll, grp, _, word) in portals.JOBS.items():  # ticked off (or results pending) by the professional in their portal
        ticks = {j["row_id"]: j for j in await find_all(coll, {"date": date, "$or": [{"done": True}, {"pending": True}]})}
        for r in out["groups"].get(grp, []):
            j = ticks.get(r["row_id"])
            if j and j.get("done"):
                r["portal_done"] = {"by": j.get("done_by_name"), "at": j["done_at"], "word": word.lower(), "result": j.get("result"), "notes": j.get("notes")}
            elif j:
                r["portal_pending"] = {"by": j.get("pending_by_name"), "at": j.get("pending_at"), "word": word.lower(), "notes": j.get("notes")}
    for rows in out["groups"].values():
        for r in rows:
            r["options"] = oc.options_for(r, member, date)
    return out


async def leavers_day(date: str, member: dict) -> list:
    """The day's Leavers from the chats (horse, scoops left, temperature), in the order they were reported."""
    from datetime import date as _d, timedelta
    from core import allowed_horse_ids, local_date, get_config
    d0 = _d.fromisoformat(date)
    rows = await find_all("structured_entries", {"type": "leavers", "withdrawn": {"$ne": True}, "status": "saved",
                                                 "reported_at": {"$gte": (d0 - timedelta(days=1)).isoformat(), "$lt": (d0 + timedelta(days=2)).isoformat()}},
                          sort=[("reported_at", 1)], limit=500)
    allowed = await allowed_horse_ids(member)
    th = float((await get_config("thresholds", {"temperature_c": 38.5}))["temperature_c"])
    return [{"id": r["id"], "horse": {"id": r["horse_id"], "name": r["horse_name"]}, "amount_left": r["values"].get("amount_left"),
             "temperature_c": r["values"].get("temperature_c"), "high": (r["values"].get("temperature_c") or 0) >= th, "note": r["values"].get("note"),
             "reported_at": r["reported_at"], "by": r.get("sender_name"), "message_id": r["message_id"], "channel_id": r.get("channel_id")}
            for r in rows if local_date(r["reported_at"]) == date and (allowed is None or r["horse_id"] in allowed)]


@router.get("/admin/integrity")
async def api_integrity(member: dict = Depends(require_perm("users.manage"))):
    return await integrity()


@router.post("/admin/recover")
async def api_recover(member: dict = Depends(require_perm("users.manage"))):
    return await recover()


async def recover_loop(stop):
    """Every few minutes, so an interrupted confirmation is repaired even if nobody repeats it."""
    import asyncio
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=180)
        except asyncio.TimeoutError:
            try:
                await recover()
            except Exception as e:
                log.error("recover loop: %s", e)
