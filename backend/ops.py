from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import (db, uid, now_iso, find_all, active_member, require_perm, has_perm, base_doc, audit, record_event,
                  update_versioned, local_date, horses_by_id, users_by_id, clean, today_local, parse_dt, tasks_enabled)
from tasks import create_task
from notify import notify
from accounts import generate_candidates

router = APIRouter(prefix="/api")
SERVICE_CODES = {"clipping": "CLIP", "farrier": "FARR", "chiropractor": "CHIRO"}


# ---------------- services ----------------
class ServiceReqIn(BaseModel):
    service: str
    horse_ids: list[str]
    priority: str = "normal"
    notes: str = ""
    provider: str = ""
    requested_for: Optional[str] = None
    detail: str = ""


async def create_service_requests(member, data: dict, source=None) -> list:
    if data["service"] not in SERVICE_CODES:
        raise HTTPException(400, "Unknown service")
    if data.get("requested_for"):
        try:
            parse_dt(data["requested_for"])
        except ValueError:
            raise HTTPException(422, "requested_for must be an ISO date/time")
    out = []
    import ledger
    for h in data["horse_ids"]:
        r = base_doc(member["user_id"], service=data["service"], horse_id=h, priority=data.get("priority", "normal"), notes=data.get("notes", ""),
                     detail=data.get("detail", ""), provider=data.get("provider", ""), requested_for=data.get("requested_for"),
                     status="requested", appointment_id=None, source=source or {})
        await db.service_requests.insert_one(r)
        r["op_id"] = await ledger.sync(member["user_id"], "service_requests", r, {**(source or {}), "author_id": (source or {}).get("author_id") or member["user_id"]}, role="request")
        await record_event(member["user_id"], f"service.{data['service']}.requested", [h], (source or {}).get("at") or now_iso(), f"{data['service'].title()} requested {data.get('detail', '')}",
                           ref={"collection": "service_requests", "id": r["id"]}, source=source, status="planned")
        out.append(clean(r))
    await audit(member["user_id"], "service.request", "service_requests", ",".join(r["id"] for r in out))
    return out


async def complete_service_request(member, rid: str, outcome: str = "", completed_at: str | None = None, source: dict | None = None,
                                   occurred_date: str | None = None):
    r = await db.service_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(404, "Not found")
    if r["status"] == "completed":
        return r
    if r["status"] == "cancelled":
        raise HTTPException(409, "Cancelled request")
    try:
        parse_dt(completed_at)
    except ValueError:
        raise HTTPException(422, "completed_at must be an ISO date-time")
    at = completed_at or (source or {}).get("at") or now_iso()
    r = await db.service_requests.find_one_and_update({"id": rid, "status": {"$in": ["requested", "scheduled", "rescheduled"]}},
                                                      {"$set": {"status": "completed", "completed_at": at, "outcome": outcome, "completed_by": member["user_id"],
                                                                "occurred_date": occurred_date or local_date(at),
                                                                "occurred_precision": "time" if completed_at else ("date" if occurred_date else "reported"),
                                                                "completion_source": source or {}, "updated_at": now_iso()}, "$inc": {"version": 1}}, projection={"_id": 0}, return_document=True)
    if not r:
        return await db.service_requests.find_one({"id": rid}, {"_id": 0})
    import ledger
    op_id = await ledger.sync(member["user_id"], "service_requests", r, {**(source or {}), "author_id": (source or {}).get("author_id") or member["user_id"]},
                              role="completion")
    ev = await record_event(member["user_id"], f"service.{r['service']}.completed", [r["horse_id"]], at,
                            f"{r['service'].title()} completed" + (f": {outcome}" if outcome else ""), ref={"collection": "service_requests", "id": rid},
                            source=source, status="reported_completed")
    # sedation is never inferred: it is a separate authorised medication workflow
    await generate_candidates(member["user_id"], SERVICE_CODES[r["service"]], r["horse_id"], occurred_date or local_date(at), 1, ev["id"],
                              {"service_request_id": rid, "op_id": op_id}, description=f"{r['service'].title()}")
    return r


@router.post("/services/requests")
async def api_req(body: ServiceReqIn, member: dict = Depends(active_member)):
    return await create_service_requests(member, body.model_dump(), {"manual": True})


@router.get("/services/requests")
async def list_req(service: str = "", status: str = "", member: dict = Depends(active_member)):
    q = {}
    if service:
        q["service"] = service
    if status:
        q["status"] = {"$in": status.split(",")}
    rows = await find_all("service_requests", q, sort=[("created_at", -1)])
    hs = await horses_by_id({r["horse_id"] for r in rows})
    for r in rows:
        r["horse_name"] = hs.get(r["horse_id"], {}).get("name")
    return rows


@router.post("/services/requests/{rid}/{action}")
async def req_action(rid: str, action: str, body: dict, member: dict = Depends(require_perm("services.manage", "treat.record"))):
    if action == "complete":
        return await complete_service_request(member, rid, body.get("outcome", ""), body.get("completed_at"))
    if action == "cancel":
        if not body.get("reason"):
            raise HTTPException(400, "Reason required")
        r = await update_versioned("service_requests", rid, None, {"status": "cancelled", "cancel_reason": body["reason"]}, member["user_id"])
        import ledger
        await ledger.sync(member["user_id"], "service_requests", r, {"at": now_iso(), "author_id": member["user_id"]}, role="cancellation")
        return r
    if action == "prioritise":
        return await update_versioned("service_requests", rid, None, {"priority": body.get("priority", "high")}, member["user_id"])
    raise HTTPException(400, "Unknown action")


class ApptIn(BaseModel):
    service: str
    provider: str
    date: str
    time_local: str = "09:00"
    request_ids: list[str]
    notes: str = ""
    assignee_id: Optional[str] = None


@router.post("/services/appointments")
async def create_appt(body: ApptIn, member: dict = Depends(require_perm("services.manage"))):
    from core import local_to_utc
    a = base_doc(member["user_id"], **body.model_dump(), status="scheduled", due_at=local_to_utc(f"{body.date}T{body.time_local}"))
    await db.appointments.insert_one(a)
    reqs = await find_all("service_requests", {"id": {"$in": body.request_ids}, "status": "requested"})
    for r in reqs:
        await db.service_requests.update_one({"id": r["id"]}, {"$set": {"status": "scheduled", "appointment_id": a["id"], "provider": body.provider,
                                                                       "scheduled_for": a["due_at"]}})
        if tasks_enabled():
            await create_task(member, {"title": f"{body.service.title()} with {body.provider}", "horse_ids": [r["horse_id"]], "due_at": a["due_at"],
                                       "assignee_id": body.assignee_id, "kind": "service", "link": {"service_request_id": r["id"], "appointment_id": a["id"]}},
                              {"appointment_id": a["id"]})
    await audit(member["user_id"], "appointment.create", "appointments", a["id"])
    return clean(a)


@router.get("/services/appointments")
async def list_appt(member: dict = Depends(active_member)):
    rows = await find_all("appointments", {}, sort=[("date", -1)])
    for a in rows:
        a["requests"] = await find_all("service_requests", {"appointment_id": a["id"]})
        hs = await horses_by_id({r["horse_id"] for r in a["requests"]})
        for r in a["requests"]:
            r["horse_name"] = hs.get(r["horse_id"], {}).get("name")
    return rows


# ---------------- racing ----------------
DEFAULT_CHECKLIST = {"before_departure": ["Passport packed", "Colours packed", "Tack & equipment checked", "Temperature recorded"],
                     "at_course": ["Declared & weighed", "Vet documentation available", "Saddled"],
                     "after_race": ["Post-race check", "Jockey feedback recorded", "Return travel confirmed"]}


@router.get("/racing/races")
async def races(member: dict = Depends(require_perm("racing.read", "racing.manage"))):
    rows = await find_all("races", {}, sort=[("date", 1)])
    hs = {}
    for r in rows:
        r["entries"] = await find_all("race_entries", {"race_id": r["id"]})
        hs.update(await horses_by_id({e["horse_id"] for e in r["entries"]}))
        for e in r["entries"]:
            e["horse_name"] = hs.get(e["horse_id"], {}).get("name")
    return rows


class RaceIn(BaseModel):
    course: str
    race_name: str
    date: str
    jurisdiction: str = "IRE"
    entry_deadline: Optional[str] = None
    confirmation_deadline: Optional[str] = None
    declaration_deadline: Optional[str] = None
    source: str = "manual"


@router.post("/racing/races")
async def add_race(body: RaceIn, member: dict = Depends(require_perm("racing.manage"))):
    from datetime import date as _d
    try:
        _d.fromisoformat(body.date)
    except ValueError:
        raise HTTPException(422, "date must be YYYY-MM-DD")
    if not body.course.strip() or not body.race_name.strip():
        raise HTTPException(422, "course and race_name required")
    r = base_doc(member["user_id"], **body.model_dump(), status="planned")
    await db.races.insert_one(r)
    return clean(r)


ENTRY_FLOW = {"suggest": "suggested", "enter": "entered", "reserve": "reserve", "declare": "declared", "withdraw": "withdrawn", "ran": "ran"}
ENTRY_FROM = {"enter": ["suggested", "reserve"], "reserve": ["suggested", "entered"], "declare": ["entered", "reserve"],
              "withdraw": ["suggested", "entered", "reserve", "declared"], "ran": ["declared"], "suggest": ["withdrawn"]}


class EntryIn(BaseModel):
    race_id: str
    horse_id: str
    jockey: str = ""


class TripIn(BaseModel):
    name: str
    destination: str = ""
    coordinator_id: Optional[str] = None
    vehicle: str = ""
    itinerary: str = ""
    horse_ids: list[str] = []
    staff_ids: list[str] = []
    movement_kind: str = "temporary"
    depart_at: Optional[str] = None
    return_at: Optional[str] = None
    bookings: list[dict] = []


@router.post("/racing/entries")
async def add_entry(body: EntryIn, member: dict = Depends(require_perm("racing.manage"))):
    if not await db.races.find_one({"id": body.race_id}) or not await db.horses.find_one({"id": body.horse_id}):
        raise HTTPException(404, "Race or horse not found")
    e = base_doc(member["user_id"], race_id=body.race_id, horse_id=body.horse_id, status="suggested", jockey=body.jockey,
                 validated_by_office=False, checklist={k: [{"item": i, "done": False, "by": None, "evidence": None, "exception": None} for i in v]
                                                       for k, v in DEFAULT_CHECKLIST.items()}, jockey_feedback="", eligibility="requires human review")
    await db.race_entries.insert_one(e)
    return clean(e)


@router.post("/racing/entries/{eid}/{action}")
async def entry_action(eid: str, action: str, body: dict, member: dict = Depends(require_perm("racing.manage"))):
    e = await db.race_entries.find_one({"id": eid}, {"_id": 0})
    if not e:
        raise HTTPException(404, "Not found")
    race = await db.races.find_one({"id": e["race_id"]}, {"_id": 0})
    if action == "validate":
        if member["role"] != "racing_office":
            raise HTTPException(403, "Racing office validation required")
        return await update_versioned("race_entries", eid, None, {"validated_by_office": True, "validated_by": member["user_id"], "validated_at": now_iso()}, member["user_id"])
    if action == "checklist":
        sec, idx = body["section"], int(body["index"])
        e["checklist"][sec][idx].update(done=bool(body.get("done")), by=member["user_id"], at=now_iso(), exception=body.get("exception"))
        return await update_versioned("race_entries", eid, None, {"checklist": e["checklist"]}, member["user_id"])
    if action == "feedback":
        return await update_versioned("race_entries", eid, None, {"jockey_feedback": body.get("text", "")}, member["user_id"])
    if action not in ENTRY_FLOW:
        raise HTTPException(400, "Unknown action")
    if e["status"] not in ENTRY_FROM[action]:
        raise HTTPException(409, f"Cannot {action} an entry that is {e['status']}")
    if action in ("enter", "declare") and not e.get("validated_by_office"):
        raise HTTPException(409, "Racing office must validate before entry/declaration is marked confirmed")
    if action == "withdraw" and not body.get("reason"):
        raise HTTPException(400, "Reason required")
    e2 = await update_versioned("race_entries", eid, None, {"status": ENTRY_FLOW[action], "status_reason": body.get("reason", "")}, member["user_id"])
    await record_event(member["user_id"], f"racing.{ENTRY_FLOW[action]}", [e["horse_id"]], now_iso(),
                       f"{race['race_name']} {race['course']} {race['date']}: {ENTRY_FLOW[action]}" + (f" ({body['reason']})" if body.get("reason") else ""),
                       ref={"collection": "race_entries", "id": eid}, status="confirmed" if action in ("declare", "ran", "withdraw") else "planned")
    if action == "withdraw" and tasks_enabled():
        await create_task(member, {"title": f"Withdrawn from {race['race_name']}: update travel & plan", "horse_ids": [e["horse_id"]],
                                   "instructions": body["reason"], "priority": "high"}, {"race_entry_id": eid})
    if action == "ran" and tasks_enabled():
        await create_task(member, {"title": f"Post-race follow-up ({race['course']})", "horse_ids": [e["horse_id"]],
                                   "instructions": "Post-race check, legs, temperature, feed. Record findings.", "priority": "high"}, {"race_entry_id": eid})
    return e2


# ---------------- travel ----------------
def strip_bookings(member, t):
    if not has_perm(member, "travel.bookings"):
        t["bookings"] = [{"type": b.get("type"), "restricted": True} for b in t.get("bookings", [])]
    return t


@router.get("/trips")
async def trips(member: dict = Depends(active_member)):
    q = {} if has_perm(member, "travel.manage") or (has_perm(member, "horses.read_all") and member.get("role") != "yard_staff") else {"staff_ids": member["user_id"]}  # staff still see only their own trips
    rows = await find_all("trips", q, sort=[("depart_at", -1)])
    hs = await horses_by_id({h for t in rows for h in t.get("horse_ids", [])})
    us = await users_by_id({s for t in rows for s in t.get("staff_ids", [])} | {t.get("coordinator_id") for t in rows})
    for t in rows:
        t["horses"] = [{"id": h, "name": hs.get(h, {}).get("name")} for h in t.get("horse_ids", [])]
        t["staff"] = [{"id": s, "name": us.get(s, {}).get("name")} for s in t.get("staff_ids", [])]
        t["coordinator_name"] = us.get(t.get("coordinator_id"), {}).get("name")
        strip_bookings(member, t)
    return rows


@router.post("/trips")
async def add_trip(body: TripIn, member: dict = Depends(require_perm("travel.manage"))):
    t = base_doc(member["user_id"], **body.model_dump(), status="planned",
                 checklist=[{"item": i, "done": False} for i in ["Passports", "Equipment", "Loading", "Arrival confirmed", "Return confirmed"]],
                 changes=[])
    await db.trips.insert_one(t)
    for h in t.get("horse_ids", []):
        await record_event(member["user_id"], "movement.planned", [h], t.get("depart_at") or now_iso(), f"Planned travel: {t.get('name')}",
                           ref={"collection": "trips", "id": t["id"]}, status="planned")
    return strip_bookings(member, clean(t))


@router.post("/trips/{tid}/{action}")
async def trip_action(tid: str, action: str, body: dict, member: dict = Depends(require_perm("travel.manage"))):
    t = await db.trips.find_one({"id": tid}, {"_id": 0})
    if not t:
        raise HTTPException(404, "Not found")
    at = body.get("at") or now_iso()
    if action == "change":
        ch = {k: v for k, v in body.items() if k in ("depart_at", "return_at", "itinerary", "vehicle", "bookings", "horse_ids", "staff_ids")}
        if not isinstance(ch.get("bookings", []), list) or not all(isinstance(b, dict) for b in ch.get("bookings", [])):
            raise HTTPException(422, "bookings must be a list of objects")
        t2 = await update_versioned("trips", tid, body.get("version"), {**ch, "changes": t["changes"] + [{"at": now_iso(), "by": member["user_id"], "fields": list(ch)}]}, member["user_id"])
        for s in set(t.get("staff_ids", []) + t2.get("staff_ids", [])):
            await notify(s, "Travel change confirmed", f"{t['name']}: {', '.join(ch)} updated", "/travel", kind="travel", dedupe_key=f"trip:{tid}:{t2['version']}:{s}")
        return strip_bookings(member, t2)
    if action == "checklist":
        t["checklist"][int(body["index"])].update(done=bool(body.get("done")), by=member["user_id"], at=now_iso())
        return await update_versioned("trips", tid, None, {"checklist": t["checklist"]}, member["user_id"])
    flows = {"depart": ("planned", "departed"), "arrive": ("departed", "arrived"), "return": ("arrived", "returned")}
    if action not in flows:
        raise HTTPException(400, "Unknown action")
    frm, to = flows[action]
    if t["status"] != frm:
        raise HTTPException(409, f"Trip is {t['status']}")
    t2 = await update_versioned("trips", tid, None, {"status": to, f"actual_{action}_at": at}, member["user_id"])
    for h in t.get("horse_ids", []):
        if action == "depart":
            loc = {"type": "away", "label": f"Travelling: {t.get('destination', t['name'])}", "trip_id": tid}
            if t.get("movement_kind") == "permanent":
                loc = {"type": "departed", "label": "Left the yard"}
                await db.horses.update_one({"id": h}, {"$set": {"status": "departed"}})
        elif action == "arrive":
            loc = {"type": "away", "label": f"At {t.get('destination', '')}", "trip_id": tid}
        else:
            loc = {"type": "yard", "label": "Knockeen (home)"}
        await db.horses.update_one({"id": h}, {"$set": {"location": loc, "updated_at": now_iso()}})
        await db.movements.insert_one({"id": uid(), "horse_id": h, "trip_id": tid, "kind": action, "actual_at": at, "by": member["user_id"],
                                       "location": loc, "local_date": local_date(at)})
        await record_event(member["user_id"], f"movement.{action}", [h], at, f"{action.title()}: {t['name']}", ref={"collection": "trips", "id": tid})
    return strip_bookings(member, t2)


# ---------------- incidents (restricted boundary) ----------------
def can_incidents(member):
    return has_perm(member, "incidents.manage")


@router.post("/incidents")
async def report_incident(body: dict, member: dict = Depends(require_perm("incidents.report"))):
    for k in ("occurred_at", "location", "description"):
        if not body.get(k):
            raise HTTPException(400, f"{k} required")
    i = base_doc(member["user_id"], **{k: body.get(k) for k in ("occurred_at", "location", "description", "injured_person", "witnesses", "immediate_actions")},
                 reporter_id=member["user_id"], witness_statements=[], actions=[], report_status="open", formal_report_status="not_started",
                 attachment_ids=body.get("attachment_ids", []), confidential=True)
    await db.incidents.insert_one(i)
    await audit(member["user_id"], "incident.report", "incident", i["id"])
    for u in await find_all("users", {"$or": [{"role": "hs_manager"}, {"incident_access": True}]}):
        await notify(u["user_id"], "Incident reported", "A confidential incident report needs review", f"/incidents?id={i['id']}", urgent=True, kind="incident")
    return {"id": i["id"], "status": "submitted", "note": "Submitted to authorised health & safety managers only."}


@router.get("/incidents")
async def list_incidents(member: dict = Depends(active_member)):
    q = {} if can_incidents(member) else {"reporter_id": member["user_id"]}
    rows = await find_all("incidents", q, sort=[("occurred_at", -1)])
    await audit(member["user_id"], "incident.list_read", "incident", "*")
    if not can_incidents(member):
        rows = [{"id": r["id"], "occurred_at": r["occurred_at"], "location": r["location"], "report_status": r["report_status"], "own_report": True} for r in rows]
    return rows


@router.get("/incidents/{iid}")
async def get_incident(iid: str, member: dict = Depends(active_member)):
    if not can_incidents(member):
        raise HTTPException(404, "Not found")
    i = await db.incidents.find_one({"id": iid}, {"_id": 0})
    if not i:
        raise HTTPException(404, "Not found")
    await audit(member["user_id"], "incident.read", "incident", iid)
    return i


@router.post("/incidents/{iid}/{action}")
async def incident_action(iid: str, action: str, body: dict, member: dict = Depends(active_member)):
    if not can_incidents(member):
        raise HTTPException(404, "Not found")
    i = await db.incidents.find_one({"id": iid}, {"_id": 0})
    if not i:
        raise HTTPException(404, "Not found")
    if action == "witness":
        ch = {"witness_statements": i["witness_statements"] + [{"id": uid(), "witness": body.get("witness"), "statement": body.get("statement"), "at": now_iso(), "by": member["user_id"]}]}
    elif action == "action":
        ch = {"actions": i["actions"] + [{"id": uid(), "text": body.get("text"), "owner": body.get("owner"), "due": body.get("due"), "done": False}]}
    elif action == "status":
        ch = {k: body[k] for k in ("report_status", "formal_report_status") if k in body}
    else:
        raise HTTPException(400, "Unknown action")
    out = await update_versioned("incidents", iid, None, ch, member["user_id"])
    await audit(member["user_id"], f"incident.{action}", "incident", iid)
    return out


# ---------------- barns / staff ----------------
@router.get("/barns")
async def barns(member: dict = Depends(active_member)):
    return await find_all("barns", {}, sort=[("name", 1)])


@router.get("/staff")
async def staff(member: dict = Depends(active_member)):
    rows = await find_all("users", {"role": {"$ne": "pending"}, "active": {"$ne": False}}, proj={"_id": 0, "user_id": 1, "name": 1, "role": 1, "barn_ids": 1, "manager_id": 1})
    return rows


@router.get("/staff/assignments")
async def assignments(member: dict = Depends(active_member)):
    rows = await find_all("staff_assignments", {}, sort=[("start_date", -1)])
    us = await users_by_id({r["user_id"] for r in rows})
    for r in rows:
        r["name"] = us.get(r["user_id"], {}).get("name")
    return rows


@router.post("/staff/assignments")
async def add_assignment(body: dict, member: dict = Depends(require_perm("staff.manage"))):
    """Effective-dated allocation; a handover closes the previous lead's allocation the day before."""
    for k in ("user_id", "barn_id", "shift", "start_date"):
        if not body.get(k):
            raise HTTPException(400, f"{k} required")
    if body.get("handover", True):
        from datetime import date, timedelta
        prev_end = (date.fromisoformat(body["start_date"]) - timedelta(days=1)).isoformat()
        await db.staff_assignments.update_many({"barn_id": body["barn_id"], "shift": body["shift"], "role": "lead", "end_date": None,
                                                "start_date": {"$lt": body["start_date"]}}, {"$set": {"end_date": prev_end}})
    a = base_doc(member["user_id"], user_id=body["user_id"], barn_id=body["barn_id"], shift=body["shift"], role=body.get("role", "lead"),
                 start_date=body["start_date"], end_date=body.get("end_date"), handover_notes=body.get("handover_notes", ""))
    await db.staff_assignments.insert_one(a)
    await db.users.update_one({"user_id": body["user_id"]}, {"$addToSet": {"barn_ids": body["barn_id"]}})
    await audit(member["user_id"], "staff.assign", "staff_assignment", a["id"])
    return clean(a)
