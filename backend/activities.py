"""V1 silent intelligence: source-linked yard activities (stored in `plans`), their statuses and the Needs Attention list."""
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException

from core import (db, uid, now_iso, now_dt, find_all, active_member, has_perm, allowed_horse_ids, record_event, local_to_utc, local_fmt, local_date,
                  today_local, users_by_id, audit)

router = APIRouter(prefix="/api")
PLANNED = ("planned", "rescheduled")
DONE_ST = ("reported_completed", "verified_completed")
SR_OPEN = ("requested", "scheduled", "rescheduled")
RACING_OPEN = ("entry_proposed", "declaration_hold", "declared")
CATS = ("vet", "treatments", "exercise", "clipping", "farriery", "chiropractor", "movements", "racing_travel", "feed", "general")
VET_RX = r"\bvet|scan|scope|x-?ray|ultrasound|physio|dentist|teeth|bloods?\b|lame|injur"
STATUS_LABEL = {"planned": "planned", "rescheduled": "rescheduled", "cancelled": "cancelled", "reported_completed": "reported completed",
                "verified_completed": "verified completed", "completion_unconfirmed": "completion unconfirmed"}
KEYWORDS = (("chiropractor", r"chiro"), ("vet", VET_RX), ("clipping", r"\bclip"),
            ("farriery", r"farrier|shoe|shod|hoof|feet\b"), ("racing_travel", r"\brace|entry|entries|declar|runner|ran\b"),
            ("movements", r"\bbox(ed)?\b|lorry|travel|arriv|depart|move[ds]? to|ship"), ("feed", r"feed|supplement|hay|oats|electrolyte"),
            ("exercise", r"trot|canter|gallop|easy day|walk|lunge|swim|school|work|lead|exercise|hack|horse ?walker"))
MEDICAL = ("vet", "treatments")
# Who answers which clarifications (configurable via config key `clarification_routing`); entries are roles, permissions or "author".
ROUTING_DEFAULT = {"medication": ["treat.authorise", "vet"], "accounts": ["accounts.manage"], "general": ["author", "barn_manager", "admin"],
                   "trainer_only": ["trainer"]}


def category_for(it: dict) -> str:
    if it.get("category") in CATS and not re.search(VET_RX, f"{it.get('title') or ''} {it.get('notes') or ''}".lower()):
        return it["category"]
    if it.get("service"):
        return {"clipping": "clipping", "farrier": "farriery", "chiropractor": "chiropractor"}.get(it["service"], "general")
    fixed = {"exercise_plan": "exercise", "feed_change": "feed", "movement": "movements"}.get(it.get("type"))
    if fixed:
        return fixed
    txt = f"{it.get('title') or ''} {it.get('notes') or ''}".lower()
    return next((c for c, rx in KEYWORDS if re.search(rx, txt)), "general")


def when_fields(local: str | None) -> dict:
    """Date-only input is kept as a date: no invented time."""
    if not local:
        return {"planned_for": None, "planned_date": None, "time_specified": False}
    if len(local) <= 10 or local.endswith("T00:00"):
        return {"planned_for": None, "planned_date": local[:10], "time_specified": False}
    utc = local_to_utc(local)
    return {"planned_for": utc, "planned_date": local_date(utc), "time_specified": True}


def effective_status(a: dict, as_of: str | None = None) -> str:
    """as_of = local day being viewed (historical Dailies show the status as it stood that day)."""
    if as_of and a.get("history"):
        hist = [h for h in a["history"] if h.get("status") and local_date((h.get("source") or {}).get("at") or h.get("at")) <= as_of]
        if hist:
            a = {**a, "status": hist[-1]["status"]}
    if a["status"] in PLANNED:
        if as_of and as_of < today_local():
            return a["status"] if not a.get("planned_date") or a["planned_date"] >= as_of else "completion_unconfirmed"
        if a.get("planned_date") and a["planned_date"] < today_local():
            return "completion_unconfirmed"
        if a.get("time_specified") and a.get("planned_for") and a["planned_for"] < (now_dt() - timedelta(hours=6)).isoformat():
            return "completion_unconfirmed"
    return a["status"]


def view(a: dict, users: dict | None = None, as_of: str | None = None) -> dict:
    users = users or {}
    st = effective_status(a, as_of)
    src = a.get("source") or {}
    when = (local_fmt(a["planned_for"]) if a.get("time_specified") else a.get("planned_date")) or ""
    return {**{k: v for k, v in a.items() if k != "_id"}, "effective_status": st, "status_label": STATUS_LABEL.get(st, st),
            "when_label": when, "reported_by": users.get((a.get("completion_source") or src).get("author_id"), {}).get("name"),
            "verified_label": "verified" if a.get("verification") == "verified" else "staff-reported"}


def _day_keys(*vals):
    return sorted({v for v in vals if v})


async def _event(member, a, summary, status, at=None):
    await record_event(member["user_id"], "activity." + status, a.get("horse_ids") or [], at or now_iso(), summary,
                       ref={"collection": "plans", "id": a["id"], "subtype": "activity"}, source=a.get("source"), status=status)


async def create_activity(member, it: dict, hids: list, source: dict, completed: bool = False) -> dict:
    w = when_fields(it.get("due_local"))
    ref_at = source.get("at") or now_iso()
    ol = it.get("occurred_local") or ""
    occurred = local_to_utc(ol) if completed and len(ol) > 10 else (ref_at if completed and not ol else None)
    occ_date = (ol[:10] or local_date(occurred)) if completed and (ol or occurred) else None
    precision = (it.get("occurred_precision") or ("time" if len(ol) > 10 else "date" if ol else "reported")) if completed else None
    cat = category_for(it)
    a = {"id": uid(), "kind": "plans", "subtype": "activity", "origin_type": it.get("type"), "category": cat, "horse_ids": hids,
         "horse_id": hids[0] if hids else None, "text": it.get("title") or it.get("notes"), "notes": it.get("notes"),
         "status": "reported_completed" if completed else "planned", "completed_at": occurred, "occurred_date": occ_date, "occurred_precision": precision, **w,
         "verification": "source_reported", "needs_verification": bool(completed and cat in MEDICAL and not has_perm(member, "treat.authorise")), "why": it.get("why"),
         "stage": it.get("movement_stage") or it.get("racing_stage"), "race_date": (it.get("due_local") or "")[:10] or None if it.get("racing_stage") else None,
         "confidence": it.get("confidence"), "source": {**source, "author_id": member["user_id"], "at": ref_at},
         "occurred_at": occurred or ref_at, "created_at": now_iso(), "updated_at": now_iso(), "created_by": member["user_id"], "version": 1,
         "day_keys": _day_keys(w["planned_date"], occ_date, local_date(ref_at)),
         "history": [{"at": ref_at, "by": member["user_id"], "status": "reported_completed" if completed else "planned", "source": source}]}
    await db.plans.insert_one(a)
    import ledger
    await ledger.sync(member["user_id"], "plans", a, a["source"])
    await _event(member, a, ("Reported done: " if completed else "Planned: ") + (a["text"] or cat) + (f" ({view(a)['when_label']})" if w["planned_date"] else ""),
                 a["status"], at=occurred or ref_at)
    await supersede_racing(member, a, source)
    return a


async def _split(member, a: dict, targets: list, source: dict) -> dict:
    """A change that applies to only some horses of a multi-horse activity moves those horses to their own record (same operation,
    same original message and history), so the other horses keep their own status, dates and evidence."""
    rest = [h for h in a["horse_ids"] if h not in targets]
    at = source.get("at") or now_iso()
    new = {**a, "id": uid(), "horse_ids": targets, "horse_id": targets[0], "split_from": a["id"], "version": 1,
           "history": (a.get("history") or []) + [{"at": at, "by": member["user_id"], "split": {"from": a["id"], "horses": targets}, "source": source}]}
    await db.plans.insert_one(dict(new))
    await db.plans.update_one({"id": a["id"]}, {"$set": {"horse_ids": rest, "horse_id": rest[0], "updated_at": now_iso()}, "$inc": {"version": 1},
                                              "$push": {"history": {"at": at, "by": member["user_id"], "split": {"to": new["id"], "horses": targets}, "source": source}}})
    return new


async def _confirm(member, a: dict, it: dict, source: dict) -> dict:
    """Repeated evidence of something already recorded: the message is linked as supporting evidence; status, dates and
    occurrence time are left as they were, and no second record or charge is created."""
    import ledger
    note = it.get("notes") or it.get("summary")
    ch = {"stage": it.get("movement_stage") or it.get("racing_stage")} if (it.get("movement_stage") or it.get("racing_stage")) else {}
    await db.plans.update_one({"id": a["id"]}, {**({"$set": ch} if ch else {}), "$push": {"history": {"at": source.get("at") or now_iso(), "by": member["user_id"],
                                                                                          "confirmation": True, "note": note, "source": source}}})
    await ledger.add_evidence(a.get("op_id"), "confirmation", {**source, "author_id": source.get("author_id") or member["user_id"]}, note)
    return {**a, **ch, "_confirmation": True}


async def change_activity(member, aid: str, action: str, it: dict, source: dict, hids: list | None = None) -> dict:
    a = await db.plans.find_one({"id": aid}, {"_id": 0})
    if not a:
        raise HTTPException(404, "Original activity not found")
    if action == "confirm" and it.get("new_due_local"):
        action = "reschedule"  # a "confirmation" that fixes a day or time is a change of plan
    if action == "confirm" or (action == "reschedule" and not it.get("new_due_local")) or (action == "complete" and a["status"] in DONE_ST):
        return await _confirm(member, a, it, source)
    targets = [h for h in hids or [] if h in (a.get("horse_ids") or [])]
    if targets and len(a.get("horse_ids") or []) > 1 and set(targets) != set(a["horse_ids"]):
        a = await _split(member, a, targets, source)
        aid = a["id"]
    ch, summary = {"updated_at": now_iso()}, ""
    if it.get("movement_stage") or it.get("racing_stage"):
        ch["stage"] = it.get("movement_stage") or it.get("racing_stage")
    if action == "cancel":
        ch["status"] = "cancelled"
        if it.get("superseded_by"):
            ch["superseded_by"] = it["superseded_by"]
        summary = f"Cancelled: {a['text']}"
    elif action == "reschedule":
        ch.update(when_fields(it.get("new_due_local")))
        same_day_time_added = ch["planned_date"] == a.get("planned_date") and ch["time_specified"] and not a.get("time_specified")
        ch["status"] = a["status"] if same_day_time_added else "rescheduled"
        ch["day_keys"] = _day_keys(*(a.get("day_keys") or []), ch["planned_date"])
        summary = f"Rescheduled: {a['text']} → {local_fmt(ch['planned_for']) if ch['time_specified'] else ch['planned_date'] or 'unspecified'}"
    elif action == "complete":
        ol = it.get("occurred_local") or ""
        occ = local_to_utc(ol) if len(ol) > 10 else (source.get("at") or now_iso())
        ch.update({"status": "reported_completed", "completed_at": occ if len(ol) > 10 or not ol else None, "needs_verification": a.get("category") in MEDICAL and not has_perm(member, "treat.authorise"),
                   "occurred_date": ol[:10] or local_date(occ), "occurred_precision": it.get("occurred_precision") or ("time" if len(ol) > 10 else "date" if ol else "reported"),
                   "completion_source": {**source, "author_id": member["user_id"], "at": source.get("at") or now_iso()}, "day_keys": _day_keys(*(a.get("day_keys") or []), ol[:10] or local_date(occ))})
        summary = f"Reported done: {a['text']}" + (f" — {it.get('title')}" if it.get("title") and it["title"] != a["text"] else "")
    await db.plans.update_one({"id": aid}, {"$set": ch, "$inc": {"version": 1},
                                            "$push": {"history": {"at": source.get("at") or now_iso(), "by": member["user_id"], "status": ch.get("status"),
                                                                  "change": {k: v for k, v in ch.items() if k not in ("updated_at", "day_keys")}, "source": source}}})
    a = await db.plans.find_one({"id": aid}, {"_id": 0})
    import ledger
    await ledger.sync(member["user_id"], "plans", a, {**source, "author_id": source.get("author_id") or member["user_id"]},
                      role={"cancel": "cancellation", "reschedule": "reschedule", "complete": "completion"}[action])
    await _event(member, a, summary, a["status"], at=source.get("at"))
    await supersede_racing(member, a, source)
    return a


async def supersede_racing(member, a: dict, source: dict):
    """A withdrawal ends the horse's open entry / declaration instructions; they are closed as superseded, history kept."""
    if a.get("category") != "racing_travel" or a.get("stage") != "withdrawn" or a.get("status") == "cancelled":
        return
    q = {"subtype": "activity", "id": {"$ne": a["id"]}, "status": {"$in": list(PLANNED)}, "category": "racing_travel", "horse_ids": {"$in": a.get("horse_ids") or []}}
    for p in await find_all("plans", q):
        if p.get("stage") in RACING_OPEN or (not p.get("stage") and re.search(r"declar|\bentr", (p.get("text") or "").lower())):
            await change_activity(member, p["id"], "cancel", {"superseded_by": a["id"], "notes": "superseded by withdrawal"}, source, a.get("horse_ids"))


async def apply_change(member, ref: str, action: str, it: dict, hids: list, source: dict) -> dict:
    """Applies a cancel / reschedule / complete / confirm to an earlier activity (a plan id) or service booking (its operation id),
    for only the horses named when the message names some of them."""
    if await db.plans.find_one({"id": ref}, {"_id": 1}):
        a = await change_activity(member, ref, action, it, source, hids)
        return {"collection": "plans", "id": a["id"], **({"confirmation": True} if a.get("_confirmation") else {})}
    import ledger
    from ops import complete_service_request
    op = await db.operations.find_one({"id": ref, "merged_into": None}, {"_id": 0, "id": 1, "links": 1})
    reqs = [r for ln in (op or {}).get("links") or [] if ln["collection"] == "service_requests"
            for r in [await db.service_requests.find_one({"id": ln["id"]}, {"_id": 0})] if r]
    reqs = list({r["id"]: r for r in reqs}.values())
    if not reqs:
        raise HTTPException(404, "Original activity not found")
    named = [r for r in reqs if r["horse_id"] in (hids or [])]
    reqs = named or reqs
    src = {**source, "author_id": source.get("author_id") or member["user_id"]}
    ids, conf = [], False
    if action == "confirm" and it.get("new_due_local"):
        action = "reschedule"
    ol = it.get("occurred_local") or ""
    for r in reqs:
        ids.append(r["id"])
        if action == "confirm" or (action == "reschedule" and not it.get("new_due_local")) or (action == "complete" and r["status"] == "completed"):
            conf = True
            await db.service_requests.update_one({"id": r["id"]}, {"$push": {"history": {"at": src.get("at"), "by": member["user_id"], "confirmation": True,
                                                                                    "note": it.get("notes"), "source": src}}})
            continue
        if action == "complete":
            if r["status"] != "cancelled":
                await complete_service_request(member, r["id"], it.get("notes") or "", local_to_utc(ol) if len(ol) > 10 else None, source=src, occurred_date=ol[:10] or None)
            continue
        old = r.get("requested_for") or ""
        time_added = old[:10] == (it.get("new_due_local") or "")[:10] and (len(old) <= 10 or old.endswith("T00:00")) and len(it.get("new_due_local") or "") > 10
        ch = {"status": "cancelled", "cancel_reason": it.get("notes") or "called off in chat"} if action == "cancel" else \
            {"status": r["status"] if time_added else "rescheduled", "requested_for": it["new_due_local"], "previous_requested_for": r.get("requested_for")}
        await db.service_requests.update_one({"id": r["id"]}, {"$set": {**ch, "updated_at": now_iso()}, "$inc": {"version": 1},
                                                               "$push": {"history": {"at": src.get("at"), "by": member["user_id"], "change": ch, "source": src}}})
        await ledger.sync(member["user_id"], "service_requests", {**r, **ch}, src, role="cancellation" if action == "cancel" else "reschedule")
    if conf:
        await ledger.add_evidence(op["id"], "confirmation", src, it.get("notes"))
    return {"collection": "service_requests", "ids": ids, **({"confirmation": True} if conf else {})}


async def _service_rows(q: dict) -> list:
    """Service bookings (one record per horse) grouped back into the operation they came from."""
    from core import horses_by_id
    rows = await find_all("service_requests", q, sort=[("created_at", -1)], limit=60)
    hs = await horses_by_id({r["horse_id"] for r in rows})
    by = {}
    for r in rows:
        by.setdefault(r.get("op_id") or r["id"], []).append(r)
    out = []
    for oid, rs in by.items():
        when = rs[0].get("requested_for") or ""
        out.append({"id": oid, "text": f"{rs[0]['service']} for {', '.join(hs.get(r['horse_id'], {}).get('name', '?') for r in rs)}" + (f" ({rs[0]['notes'][:80]})" if rs[0].get("notes") else ""),
                    "category": {"farrier": "farriery"}.get(rs[0]["service"], rs[0]["service"]), "horse_ids": [r["horse_id"] for r in rs],
                    "status": "; ".join(f"{hs.get(r['horse_id'], {}).get('name', '?')}: {r['status']}" for r in rs),
                    "planned_for": local_to_utc(when) if len(when) > 10 and not when.endswith("T00:00") else None, "planned_date": when[:10] or None,
                    "source": rs[0].get("source") or {}, "created_by": rs[0].get("created_by")})
    return out


async def open_activities(channel_id: str, member: dict, horse_ids: list | None = None, before: str | None = None, include_done: bool = False) -> list:
    """Open activities a message might follow up. Full detail: this group, or this author's own activities. Other non-confidential
    groups: BASIC FACTS ONLY (category, status, date, horse names), never message text or attachments, and only for named horses
    the author may see. Confidential groups never contribute anything."""
    from core import horses_by_id
    conf = [c["id"] for c in await find_all("channels", {"confidential": True}, proj={"_id": 0, "id": 1})]
    mine = {m["channel_id"] async for m in db.memberships.find({"user_id": member["user_id"]}, {"channel_id": 1})}
    ors = [{"source.channel_id": channel_id}, {"created_by": member["user_id"]}]
    allowed = await allowed_horse_ids(member)
    named = [h for h in horse_ids or [] if allowed is None or h in allowed]
    if named:
        ors.append({"horse_ids": {"$in": named}})
    since = local_date(((datetime.fromisoformat(before) if before else now_dt()) - timedelta(days=2)).isoformat())
    status_q = {"$or": [{"status": {"$in": list(PLANNED)}}, {"status": {"$in": list(DONE_ST) + ["cancelled"]}, "day_keys": {"$gte": since}}]} if include_done \
        else {"status": {"$in": list(PLANNED)}}
    q = {"subtype": "activity", "$and": [status_q, {"$or": ors}], "source.channel_id": {"$nin": conf}}
    if before:  # replay safety: nothing reported after the message being interpreted
        q["$and"].append({"$or": [{"source.at": {"$lte": before}}, {"source.at": None}]})
    rows = await find_all("plans", q, sort=[("created_at", -1)], limit=30,
                          proj={"_id": 0, "id": 1, "text": 1, "category": 1, "status": 1, "horse_ids": 1, "planned_for": 1, "planned_date": 1,
                                "time_specified": 1, "source": 1, "created_by": 1, "stage": 1, "occurred_date": 1})
    sors = [{"source.channel_id": channel_id}, {"created_by": member["user_id"]}] + ([{"horse_id": {"$in": named}}] if named else [])
    since_at = ((datetime.fromisoformat(before) if before else now_dt()) - timedelta(days=2)).isoformat()
    sst = {"$or": [{"status": {"$in": list(SR_OPEN)}}, {"status": {"$in": ["completed", "cancelled"]}, "updated_at": {"$gte": since_at}}]} if include_done \
        else {"status": {"$in": list(SR_OPEN)}}
    sq = {"$and": [sst, {"$or": sors}] + ([{"$or": [{"source.at": {"$lte": before}}, {"source.at": None}]}] if before else []), "source.channel_id": {"$nin": conf}}
    rows += await _service_rows(sq)
    hs = await horses_by_id({h for r in rows for h in r.get("horse_ids") or []})
    out = []
    for r in rows:
        ch = (r.get("source") or {}).get("channel_id")
        if ch == channel_id or (ch in mine and r.get("created_by") == member["user_id"]):
            out.append(r)
            continue
        if allowed is not None and set(r.get("horse_ids") or []) - allowed:
            continue  # involves a horse the author may not see
        names = ", ".join(hs.get(h, {}).get("name", "?") for h in r.get("horse_ids") or [])
        out.append({"id": r["id"], "text": f"{r.get('category') or 'activity'} for {names or 'unnamed horse'} ({r.get('status')})", "basic_only": True,
                    "status": r.get("status"), "planned_for": r.get("planned_for"), "planned_date": r.get("planned_date"), "source": {"channel_id": None}})
    return out


@router.post("/activities/{aid}/verify")
async def verify(aid: str, member: dict = Depends(active_member)):
    a = await db.plans.find_one({"id": aid, "subtype": "activity"}, {"_id": 0})
    if not a:
        raise HTTPException(404, "Not found")
    if not (has_perm(member, "treat.authorise") or (a.get("category") not in MEDICAL and has_perm(member, "tasks.manage_all"))):
        raise HTTPException(403, "Only an authorised vet or trainer can verify this record")
    if a["status"] != "reported_completed":
        raise HTTPException(409, "Only a reported completed activity can be verified")
    ch = {"status": "verified_completed", "verification": "verified", "verified_by": member["user_id"], "verified_at": now_iso(),
          "needs_verification": False, "updated_at": now_iso()}
    await db.plans.update_one({"id": aid}, {"$set": ch, "$inc": {"version": 1}, "$push": {"history": {"at": now_iso(), "by": member["user_id"], "status": "verified_completed"}}})
    await _event(member, {**a, **ch}, f"Verified: {a['text']}", "verified_completed")
    import ledger
    await ledger.sync(member["user_id"], "plans", {**a, **ch}, {"at": now_iso(), "author_id": member["user_id"]}, role="verification")
    await audit(member["user_id"], "activity.verify", "plans", aid, {})
    return view({**a, **ch})


def plain(p: dict, it: dict) -> dict:
    from ai import still_needed
    need = still_needed(it)
    if it["status"] == "needs_verification" and not need:
        need = ["Needs a vet or trainer to confirm before it becomes a medication record."]
    med = it["type"] in ("treatment_instruction", "administration")
    reported = ", ".join(str(x) for x in [" ".join(str(v) for v in (it.get("dose"), it.get("unit"), it.get("product")) if v), it.get("route"), it.get("frequency"),
                                           it.get("duration"), it.get("start_date") and f"from {it['start_date']}"] if x)
    return {"horses": [h.get("name") or h.get("mention") for h in it.get("horses") or []] or ["(no horse named)"],
            "label": ("Administration reported in chat" if it["type"] == "administration" else "Treatment instruction reported in chat") if med else None,
            "stage": "Awaiting authorised verification" if med else None, "reported": reported if med else None, "medical": med,
            "message": p.get("source_text"), "author": p.get("author_name"), "at": p.get("created_at"),
            "summary": it.get("summary") or it.get("title") or "", "still_needed": need,
            "conversation": [{"name": c.get("name"), "text": c.get("text")} for c in it.get("conversation") or []]}


@router.get("/attention")
async def attention(member: dict = Depends(active_member)):
    """Only genuinely unresolved items: clarifications, verifications, unconfirmed vet work."""
    from ai import PERM_FOR
    from core import get_config
    routing = await get_config("clarification_routing", ROUTING_DEFAULT)
    since = (now_dt() - timedelta(days=14)).isoformat()
    out = []
    my_ch = [m["channel_id"] async for m in db.memberships.find({"user_id": member["user_id"]}, {"channel_id": 1})]
    scope = await allowed_horse_ids(member)
    for p in await find_all("proposals", {"created_at": {"$gte": since}, "channel_id": {"$in": my_ch}, "items.status": {"$in": ["needs_clarification", "needs_verification"]}},
                            sort=[("created_at", -1)], limit=100):
        mine = p["author_id"] == member["user_id"]
        for it in p["items"]:
            if scope is not None and {h.get("horse_id") for h in it.get("horses") or [] if h.get("horse_id")} - set(scope):
                continue
            route = "medication" if it["type"] in ("treatment_instruction", "administration") or it.get("category") in MEDICAL else "general"
            who = routing.get(route) or []
            allowed_r = (mine and "author" in who) or member["role"] in who or any(has_perm(member, w) for w in who if "." in w)
            if it["status"] == "needs_clarification" and allowed_r:
                out.append({"kind": "clarify", "proposal": {**p, "items": [it]}, "reason": it.get("attention_reason"), "plain": {**plain(p, it), "for": route}})
            elif it["status"] == "needs_verification" and has_perm(member, PERM_FOR.get(it["type"], "treat.authorise")) and allowed_r:
                out.append({"kind": "verify_proposal", "proposal": {**p, "items": [it]}, "reason": it.get("attention_reason"), "plain": {**plain(p, it), "for": route}})
    pus = await users_by_id({x["proposal"]["author_id"] for x in out})
    mt = {m["id"]: m.get("created_at") for m in await find_all("messages", {"id": {"$in": [x["proposal"]["message_id"] for x in out]}}, proj={"_id": 0, "id": 1, "created_at": 1})}
    for x in out:
        x["plain"]["author"] = pus.get(x["proposal"]["author_id"], {}).get("name")
        x["plain"]["at"] = mt.get(x["proposal"]["message_id"]) or x["plain"]["at"]
    if has_perm(member, "treat.authorise"):
        acts = await find_all("plans", {"subtype": "activity", "needs_verification": True, "status": "reported_completed"}, sort=[("completed_at", -1)], limit=50)
        acts += [a for a in await find_all("plans", {"subtype": "activity", "category": {"$in": list(MEDICAL)}, "status": {"$in": list(PLANNED)}}, limit=100)
                 if effective_status(a) == "completion_unconfirmed"]
        us = await users_by_id({(a.get("source") or {}).get("author_id") for a in acts})
        hs = {h["id"]: h["name"] for h in await find_all("horses", {"id": {"$in": [h for a in acts for h in a.get("horse_ids") or []]}}, proj={"_id": 0, "id": 1, "name": 1})}
        for a in acts:
            v = view(a, us)
            v["horse_names"] = [hs.get(h, "?") for h in a.get("horse_ids") or []]
            out.append({"kind": "verify_activity" if a["status"] == "reported_completed" else "unconfirmed", "activity": v,
                        "reason": "Vet work reported in chat — verify to make it an official record" if a["status"] == "reported_completed"
                        else "Vet work was planned but nobody has reported it done"})
    if has_perm(member, "tasks.manage_all"):
        import ledger
        for o in await ledger.query(member, {"needs_review": True}, limit=20):
            out.append({"kind": "conflict", "op": {k: o.get(k) for k in ("id", "title", "horse_ids", "conflicts", "occurred_date")},
                        "reason": "Messages disagree about whether this was done — check which is right"})
    return out
