from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator, model_validator
import re as _re

from core import (db, uid, now_iso, now_dt, TZ, find_all, active_member, require_perm, has_perm, base_doc, audit,
                  record_event, update_versioned, local_date, horses_by_id, users_by_id, allowed_horse_ids, clean, get_config, tasks_enabled,
                  local_fmt, parse_dt, real_now_iso)
from tasks import create_task, OPEN, barn_manager_for
from notify import notify, schedule_job, JOB_HANDLERS, notify_cfg
from notify import cancel_jobs
from accounts import generate_candidates

router = APIRouter(prefix="/api")
REQUIRED = ["horse_id", "product", "dose", "unit", "route", "times_local", "start_date", "prescriber"]


async def check_horse(member, horse_id):
    allowed = await allowed_horse_ids(member)
    if not horse_id or (allowed is not None and horse_id not in allowed):
        raise HTTPException(404, "Horse not found")
    if not await db.horses.find_one({"id": horse_id}):
        raise HTTPException(404, "Horse not found")


def missing_fields(d: dict) -> list:
    return [f for f in REQUIRED if not d.get(f)]


class InstructionIn(BaseModel):
    horse_id: Optional[str] = None
    product: Optional[str] = None
    dose: Optional[str] = None
    unit: Optional[str] = None
    route: Optional[str] = None
    frequency: Optional[str] = None
    times_local: list[str] = []
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    prescriber: Optional[str] = None
    reason: Optional[str] = None
    document_ids: list[str] = []
    withdrawal_info: Optional[dict] = None
    charge_code: Optional[str] = None
    billing_basis: str = "per_administration"

    @field_validator("times_local")
    @classmethod
    def _times(cls, v):
        for t in v or []:
            if not _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise ValueError(f"time '{t}' must be HH:MM (24h)")
        return v

    @field_validator("start_date", "end_date")
    @classmethod
    def _dates(cls, v):
        if v:
            date.fromisoformat(v)
        return v

    @model_validator(mode="after")
    def _order(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        return self


async def create_instruction(member: dict, data: dict, source: dict | None = None) -> dict:
    await check_horse(member, data.get("horse_id"))
    wd = data.get("withdrawal_info") or None
    if wd:
        wd = {**wd, "review_status": "unverified — human review required", "automatic_clearance": False}
    ins = base_doc(member["user_id"], **{**data, "withdrawal_info": wd}, status="draft", source=source or {},
                   missing=missing_fields(data), authorised_by=None)
    await db.treatment_instructions.insert_one(ins)
    import ledger
    ins["op_id"] = await ledger.sync(member["user_id"], "treatment_instructions", ins, {**(source or {}), "author_id": (source or {}).get("author_id") or member["user_id"]}, role="instruction")
    await audit(member["user_id"], "treatment.instruction.create", "treatment_instruction", ins["id"])
    dose = f"{data['dose']}{data.get('unit') or ''}" if data.get("dose") else ""
    await record_event(member["user_id"], "treatment.instructed", [data["horse_id"]], now_iso(),
                       f"Instruction (draft): {data.get('product') or 'treatment'}{' ' + dose if dose else ''}",
                       ref={"collection": "treatment_instructions", "id": ins["id"]}, source=source, status="planned")
    return clean(ins)


async def activate(member: dict, ins_id: str, version: int | None = None) -> dict:
    if not has_perm(member, "treat.authorise"):
        raise HTTPException(403, "Only authorised staff can activate medication")
    ins = await db.treatment_instructions.find_one({"id": ins_id}, {"_id": 0})
    if not ins:
        raise HTTPException(404, "Not found")
    miss = missing_fields(ins)
    if miss:
        raise HTTPException(422, f"Cannot activate — missing: {', '.join(miss)}")
    if ins["status"] != "draft":
        raise HTTPException(409, f"Instruction is {ins['status']}")
    try:
        InstructionIn(**{k: ins.get(k) for k in ("times_local", "start_date", "end_date")})
    except Exception as e:
        raise HTTPException(422, f"Invalid schedule: {e}")
    ins = await update_versioned("treatment_instructions", ins_id, version, {"status": "active", "authorised_by": member["user_id"],
                                                                             "authorised_at": now_iso(), "missing": []}, member["user_id"])
    start = date.fromisoformat(ins["start_date"])
    end = date.fromisoformat(ins["end_date"]) if ins.get("end_date") else start
    n = 0
    d = start
    while d <= end and n < 120:
        for tl in ins["times_local"]:
            due = datetime.combine(d, datetime.strptime(tl, "%H:%M").time(), TZ).astimezone(timezone.utc).isoformat()
            key = f"{ins_id}:{d.isoformat()}:{tl}"
            if await db.administrations.find_one({"occurrence_key": key}):
                continue
            occ = base_doc(member["user_id"], instruction_id=ins_id, horse_id=ins["horse_id"], product=ins["product"], planned_dose=ins["dose"],
                           unit=ins["unit"], route=ins["route"], due_at=due, status="due", occurrence_key=key, local_date=d.isoformat())
            await db.administrations.insert_one(occ)
            if tasks_enabled():
                t = await create_task(member, {"title": f"Give {ins['product']} {ins['dose']}{ins['unit']} {ins['route']}", "horse_ids": [ins["horse_id"]],
                                               "due_at": due, "kind": "administration", "priority": "high", "occurrence_key": f"adm:{key}",
                                               "link": {"administration_id": occ["id"]}}, {"instruction_id": ins_id})
                await db.administrations.update_one({"id": occ["id"]}, {"$set": {"task_id": t["id"]}})
            else:
                await schedule_dose_alerts(occ)
            n += 1
        d += timedelta(days=1)
    await audit(member["user_id"], "treatment.activate", "treatment_instruction", ins_id, {"occurrences": n})
    await _sync_ins(member, ins_id, "activation")
    return {**ins, "occurrences_created": n}


async def schedule_dose_alerts(occ: dict):
    """Medication alerts tied to the scheduled dose itself (no staff task involved)."""
    cfg = await notify_cfg()
    due = parse_dt(occ["due_at"])
    for m in cfg["reminder_minutes"]:
        at = due - timedelta(minutes=m)
        if at > now_dt():
            await schedule_job("dose_due", at.isoformat(), {"administration_id": occ["id"], "minutes": m}, f"dose:{occ['id']}:{m}")
    await schedule_job("dose_unrecorded", (due + timedelta(minutes=cfg["overdue_escalation_minutes"])).isoformat(),
                       {"administration_id": occ["id"]}, f"dosemiss:{occ['id']}")


async def _dose_due(p):
    a = await db.administrations.find_one({"id": p["administration_id"]}, {"_id": 0})
    if not a or a["status"] != "due":
        return
    mgr = await barn_manager_for([a["horse_id"]])
    h = await db.horses.find_one({"id": a["horse_id"]}, {"_id": 0, "name": 1}) or {}
    await notify(mgr, f"Medication due in {p['minutes']} min", f"{h.get('name', '?')}: {a['product']} {a['planned_dose']}{a['unit']} {a['route']} at {local_fmt(a['due_at'])[-5:]}",
                 f"/treatments?horse={a['horse_id']}", urgent=True, dedupe_key=f"dose:{a['id']}:{p['minutes']}", kind="medication")


async def _dose_unrecorded(p):
    a = await db.administrations.find_one({"id": p["administration_id"]}, {"_id": 0})
    if not a or a["status"] != "due":
        return
    h = await db.horses.find_one({"id": a["horse_id"]}, {"_id": 0, "name": 1}) or {}
    who = {await barn_manager_for([a["horse_id"]])} | {u["user_id"] for u in await find_all("users", {"role": "trainer", "active": True}, proj={"_id": 0, "user_id": 1})}
    for u in who - {None}:
        await notify(u, "Medication not recorded", f"{h.get('name', '?')}: {a['product']} was due {local_fmt(a['due_at'])} — no administration recorded",
                     f"/treatments?horse={a['horse_id']}", urgent=True, dedupe_key=f"dosemiss:{a['id']}:{u}", kind="medication")


JOB_HANDLERS.update({"dose_due": _dose_due, "dose_unrecorded": _dose_unrecorded})


async def stop_course(member, ins_id, reason):
    if not has_perm(member, "treat.authorise"):
        raise HTTPException(403, "Only authorised staff can stop a course")
    if not reason:
        raise HTTPException(400, "Reason required")
    ins = await update_versioned("treatment_instructions", ins_id, None, {"status": "stopped", "stop_reason": reason, "stopped_at": now_iso()}, member["user_id"])
    future = await find_all("administrations", {"instruction_id": ins_id, "status": "due", "due_at": {"$gt": now_iso()}})
    for o in future:
        await db.administrations.update_one({"id": o["id"]}, {"$set": {"status": "cancelled", "cancel_reason": reason}})
        await db.tasks.update_one({"id": o.get("task_id"), "status": {"$in": OPEN}}, {"$set": {"status": "cancelled", "updated_at": now_iso()}})
        await db.task_transitions.insert_one({"id": uid(), "task_id": o.get("task_id"), "to": "cancelled", "actor": member["user_id"], "at": now_iso(), "reason": f"course stopped: {reason}"})
        await cancel_jobs(o.get("task_id"), "course stopped")
    await audit(member["user_id"], "treatment.stop", "treatment_instruction", ins_id, {"reason": reason, "cancelled": len(future)})
    await _sync_ins(member, ins_id, "stop")
    return {**ins, "cancelled_occurrences": len(future)}


async def _sync_ins(member, ins_id, role):
    import ledger
    ins = await db.treatment_instructions.find_one({"id": ins_id}, {"_id": 0})
    if ins:
        await ledger.sync(member["user_id"], "treatment_instructions", ins, {"at": now_iso(), "author_id": member["user_id"]}, role=role)


class AdminIn(BaseModel):
    status: str  # given | omitted | refused | held | partial
    actual_dose: Optional[str] = None
    unit: Optional[str] = None
    route: Optional[str] = None
    administered_at: Optional[str] = None
    reason: str = ""
    version: Optional[int] = None


async def record_administration(member: dict, occ_id: str, body: AdminIn, source: dict | None = None) -> dict:
    if not has_perm(member, "treat.record"):
        raise HTTPException(403, "Not allowed")
    o = await db.administrations.find_one({"id": occ_id}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Not found")
    await check_horse(member, o["horse_id"])
    if o["status"] not in ("due",):
        raise HTTPException(409, f"Already recorded as {o['status']} — use a correction")
    if body.status in ("given", "partial") and not (body.actual_dose and body.route and body.administered_at):
        raise HTTPException(422, "Actual dose, route and time are required")
    if body.status in ("omitted", "refused", "held") and not body.reason:
        raise HTTPException(422, "Reason required")
    o2 = await update_versioned("administrations", occ_id, body.version, {
        "status": body.status, "actual_dose": body.actual_dose, "actual_unit": body.unit or o["unit"], "actual_route": body.route,
        "administered_at": body.administered_at, "administered_by": member["user_id"], "reason": body.reason, "recorded_at": now_iso(),
        "source": source or {}}, member["user_id"])
    ev = await record_event(member["user_id"], f"administration.{body.status}", [o["horse_id"]], body.administered_at or now_iso(),
                            f"{o['product']} {body.actual_dose or ''}{body.unit or o['unit'] if body.actual_dose else ''} {body.route or ''} — {body.status}"
                            + (f" ({body.reason})" if body.reason else ""), ref={"collection": "administrations", "id": occ_id}, source=source)
    if o.get("task_id"):
        await db.tasks.update_one({"id": o["task_id"]}, {"$set": {"status": "completed" if body.status in ("given", "partial") else "cancelled",
                                                                 "completed_at": now_iso(), "completed_by": member["user_id"], "updated_at": now_iso()},
                                                        "$inc": {"version": 1}})
        await db.task_transitions.insert_one({"id": uid(), "task_id": o["task_id"], "to": body.status, "actor": member["user_id"], "at": now_iso(),
                                             "reason": "administration recorded"})
        await cancel_jobs(o["task_id"], "administration recorded")
    if body.status in ("given", "partial"):
        ins = await db.treatment_instructions.find_one({"id": o.get("instruction_id")}, {"_id": 0}) or {}
        code = ins.get("charge_code")
        if code:
            await generate_candidates(member["user_id"], code, o["horse_id"], local_date(body.administered_at), 1, ev["id"],
                                      {"administration_id": occ_id, **(source or {})},
                                      course_key=f"course:{ins['id']}" if ins.get("billing_basis") == "per_course" else None,
                                      description=f"{o['product']} administration")
    ins = await db.treatment_instructions.find_one({"id": o.get("instruction_id")}, {"_id": 0, "op_id": 1})
    if ins and ins.get("op_id"):
        await db.operations.update_one({"id": ins["op_id"]}, {"$addToSet": {"links": {"collection": "administrations", "id": occ_id, "role": "administration"}},
                                                              "$push": {"history": {"at": body.administered_at or now_iso(), "processed_at": now_iso(), "by": member["user_id"],
                                                                                    "administration": {"id": occ_id, "status": body.status, "dose": body.actual_dose,
                                                                                                       "unit": body.unit or o["unit"], "route": body.route}}},
                                                              "$set": {"updated_at": now_iso()}})
        await db.administrations.update_one({"id": occ_id}, {"$set": {"op_id": ins["op_id"]}})
    return o2


# ---------------- API ----------------
@router.get("/treatments")
async def list_treatments(horse_id: str = "", status: str = "", member: dict = Depends(active_member)):
    q = {}
    allowed = await allowed_horse_ids(member)
    if allowed is not None:
        q["horse_id"] = {"$in": list(allowed)}
    if horse_id:
        q["horse_id"] = horse_id
    if status:
        q["status"] = status
    rows = await find_all("treatment_instructions", q, sort=[("created_at", -1)])
    hs = await horses_by_id({r["horse_id"] for r in rows})
    for r in rows:
        r["horse_name"] = hs.get(r["horse_id"], {}).get("name")
        r["occurrences"] = await find_all("administrations", {"instruction_id": r["id"]}, sort=[("due_at", 1)])
    return rows


@router.post("/treatments")
async def api_create(body: InstructionIn, member: dict = Depends(require_perm("treat.authorise", "treat.record"))):
    return await create_instruction(member, body.model_dump(), {"manual": True})


@router.patch("/treatments/{ins_id}")
async def api_amend(ins_id: str, body: dict, member: dict = Depends(require_perm("treat.authorise"))):
    ins = await db.treatment_instructions.find_one({"id": ins_id}, {"_id": 0})
    if not ins:
        raise HTTPException(404, "Not found")
    if ins["status"] != "draft":
        raise HTTPException(409, "Active courses are amended by stopping and issuing a new instruction (history preserved)")
    allowed = {k: v for k, v in body.items() if k in InstructionIn.model_fields and k != "horse_id"}
    try:
        InstructionIn(**{**{k: ins.get(k) for k in ("times_local", "start_date", "end_date")}, **{k: v for k, v in allowed.items() if k in ("times_local", "start_date", "end_date")}})
    except Exception as e:
        raise HTTPException(422, str(e))
    merged = {**ins, **allowed}
    allowed["missing"] = missing_fields(merged)
    out = await update_versioned("treatment_instructions", ins_id, body.get("version"), allowed, member["user_id"])
    await audit(member["user_id"], "treatment.amend", "treatment_instruction", ins_id, {"fields": list(allowed)})
    return out


@router.post("/treatments/{ins_id}/activate")
async def api_activate(ins_id: str, body: dict = None, member: dict = Depends(active_member)):
    return await activate(member, ins_id, (body or {}).get("version"))


@router.post("/treatments/{ins_id}/stop")
async def api_stop(ins_id: str, body: dict, member: dict = Depends(active_member)):
    return await stop_course(member, ins_id, body.get("reason", ""))


@router.get("/administrations")
async def list_adm(date: str = "", horse_id: str = "", member: dict = Depends(active_member)):
    q = {}
    if date:
        q["local_date"] = date
    if horse_id:
        q["horse_id"] = horse_id
    allowed = await allowed_horse_ids(member)
    if allowed is not None:
        q["horse_id"] = {"$in": list(allowed)} if not horse_id else horse_id
    rows = await find_all("administrations", q, sort=[("due_at", 1)])
    hs = await horses_by_id({r["horse_id"] for r in rows})
    for r in rows:
        r["horse_name"] = hs.get(r["horse_id"], {}).get("name")
    return rows


@router.post("/administrations/{occ_id}/record")
async def api_record(occ_id: str, body: AdminIn, member: dict = Depends(active_member)):
    return await record_administration(member, occ_id, body)


@router.post("/administrations/batch")
async def api_batch(body: dict, member: dict = Depends(active_member)):
    out = []
    for row in body.get("rows", []):
        try:
            out.append({"id": row["id"], "ok": True, "rec": await record_administration(member, row["id"], AdminIn(**{k: v for k, v in row.items() if k != "id"}))})
        except HTTPException as e:
            out.append({"id": row["id"], "ok": False, "error": e.detail})
    return out


# ---------- monitoring ----------
class MeasureIn(BaseModel):
    horse_id: str
    type: str  # temperature | weight
    value: str
    unit: str
    occurred_at: Optional[str] = None
    notes: str = ""
    client_id: Optional[str] = None


async def add_measurement(member, m: dict, source=None):
    if (source or {}).get("message_id"):
        # reported in a group chat: the reporter's read scope never blocks recording what they saw (reads stay scoped)
        if not m.get("horse_id") or not await db.horses.find_one({"id": m["horse_id"]}):
            raise HTTPException(404, "Horse not found")
    else:
        await check_horse(member, m["horse_id"])
    if not m.get("value") or not m.get("unit"):
        raise HTTPException(422, "Value and unit required")
    float(m["value"])
    if m.get("client_id") and await db.measurements.find_one({"client_id": m["client_id"]}):
        return clean(await db.measurements.find_one({"client_id": m["client_id"]}, {"_id": 0}))
    th = await get_config("thresholds", {"temperature_c": 38.5})
    flag = m["type"] == "temperature" and m["unit"] == "C" and float(m["value"]) >= float(th["temperature_c"])
    occ = m.get("occurred_at") or now_iso()
    m = {k: v for k, v in m.items() if k != "occurred_at"}
    doc = base_doc(member["user_id"], **m, occurred_at=occ, recorder_id=member["user_id"],
                   flag="above yard threshold" if flag else None, source=source or {}, local_date=local_date(occ))
    await db.measurements.insert_one(doc)
    import ledger
    await ledger.sync(member["user_id"], "measurements", doc, {**(source or {}), "author_id": (source or {}).get("author_id") or member["user_id"]}, role="reading")
    await record_event(member["user_id"], f"measurement.{m['type']}", [m["horse_id"]], doc["occurred_at"],
                       f"{m['type'].title()} {m['value']}{m['unit']}" + (" — above yard threshold" if flag else ""),
                       ref={"collection": "measurements", "id": doc["id"]}, source=source)
    return clean(doc)


async def correct_measurement(member, mid: str, value: str, unit: str | None, source: dict) -> dict:
    """An explicit correction of an earlier reading changes that reading (no second reading); the original and every
    corrected value stay in the reading's history and on its operation."""
    m = await db.measurements.find_one({"id": mid}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Original reading not found")
    float(value)
    import ledger
    unit = unit or m.get("unit")
    th = await get_config("thresholds", {"temperature_c": 38.5})
    flag = m["type"] == "temperature" and unit == "C" and float(value) >= float(th["temperature_c"])
    before = {"value": m.get("value"), "unit": m.get("unit")}
    at = source.get("at") or now_iso()
    await db.measurements.update_one({"id": mid}, {"$set": {"value": str(value), "unit": unit, "flag": "above yard threshold" if flag else None, "corrected": True,
                                                            "original_value": m.get("original_value") or m.get("value"), "updated_at": now_iso()},
                                                   "$inc": {"version": 1},
                                                   "$push": {"history": {"at": at, "by": member["user_id"], "action": "corrected", "before": before,
                                                                         "after": {"value": str(value), "unit": unit}, "source": source}}})
    m = await db.measurements.find_one({"id": mid}, {"_id": 0})
    old_title = ledger._title("measurements", {**m, **before})
    src = {**source, "author_id": source.get("author_id") or member["user_id"]}
    op_id = await ledger.sync(member["user_id"], "measurements", m, src, role="correction")
    await db.operations.update_one({"id": op_id}, {"$push": {"history": {"at": at, "reported_at": at, "processed_at": real_now_iso(),
                                                                         "by": member["user_id"], "state": "observed", "message_id": source.get("message_id"),
                                                                         "correction": {"before": {"title": old_title, **before}, "after": {"title": ledger._title("measurements", m), "value": m["value"], "unit": unit},
                                                                                        "reason": (source.get("text") or "")[:200]}}}})
    await record_event(member["user_id"], f"measurement.{m['type']}.corrected", [m["horse_id"]], at, f"{m['type'].title()} corrected {before['value']} → {value}{unit}",
                       ref={"collection": "measurements", "id": mid}, source=source)
    await audit(member["user_id"], "measurement.correct", "measurements", mid, {"before": before, "after": value})
    return clean(m)


@router.post("/measurements")
async def api_measure(body: MeasureIn, member: dict = Depends(require_perm("monitor.record"))):
    return await add_measurement(member, body.model_dump())


@router.post("/measurements/batch")
async def api_measure_batch(body: dict, member: dict = Depends(require_perm("monitor.record"))):
    out = []
    for r in body.get("rows", []):
        try:
            out.append({"ok": True, "rec": await add_measurement(member, MeasureIn(**r).model_dump())})
        except (HTTPException, ValueError) as e:
            out.append({"ok": False, "horse_id": r.get("horse_id"), "error": getattr(e, "detail", str(e))})
    return out


@router.get("/measurements")
async def api_measures(horse_id: str = "", type: str = "", date: str = "", member: dict = Depends(active_member)):
    q = {}
    if horse_id:
        await check_horse(member, horse_id)
        q["horse_id"] = horse_id
    if type:
        q["type"] = type
    if date:
        q["local_date"] = date
    return await find_all("measurements", q, sort=[("occurred_at", -1)], limit=500)


@router.get("/measurements/missing")
async def api_missing(date: str, type: str = "temperature", member: dict = Depends(active_member)):
    mon = await find_all("horses", {"monitoring": type, "status": "active"}, proj={"_id": 0, "id": 1, "name": 1, "barn_id": 1})
    have = {m["horse_id"] for m in await find_all("measurements", {"type": type, "local_date": date}, proj={"_id": 0, "horse_id": 1})}
    return [h for h in mon if h["id"] not in have]


# ---------- generic clinical / plan records ----------
KINDS = {"observations": "monitor.record", "vet_encounters": "vet.edit", "vaccinations": "vet.edit", "plans": "services.manage",
         "requests": "chat.use"}


@router.post("/records/{kind}")
async def create_record(kind: str, body: dict, member: dict = Depends(active_member)):
    if kind not in KINDS or not has_perm(member, KINDS[kind]):
        raise HTTPException(403, "Not allowed")
    if body.get("horse_id"):
        await check_horse(member, body["horse_id"])
    occurred = body.get("occurred_at") or now_iso()
    doc = base_doc(member["user_id"], **{k: v for k, v in body.items() if k not in ("id", "version", "created_by", "kind", "occurred_at", "local_date", "status", "yard_id")},
                   kind=kind, occurred_at=occurred, local_date=local_date(occurred), status=body.get("status") or "open")
    if kind == "vaccinations":
        doc["verified"] = False
    await db[kind].insert_one(doc)
    await record_event(member["user_id"], f"{kind}.created", [body["horse_id"]] if body.get("horse_id") else [], occurred,
                       body.get("summary") or body.get("text") or body.get("title") or kind, ref={"collection": kind, "id": doc["id"]},
                       status="planned" if kind == "plans" else "confirmed")
    await audit(member["user_id"], f"{kind}.create", kind, doc["id"])
    return clean(doc)


@router.get("/records/{kind}")
async def list_records(kind: str, horse_id: str = "", member: dict = Depends(active_member)):
    if kind not in KINDS:
        raise HTTPException(404, "Not found")
    q = {"horse_id": horse_id} if horse_id else {}
    allowed = await allowed_horse_ids(member)
    if allowed is not None:
        q = {"$and": [q, {"$or": [{"horse_id": {"$in": list(allowed)}}, {"horse_id": None}, {"horse_id": {"$exists": False}}]}]}
    rows = await find_all(kind, q, sort=[("occurred_at", -1)])
    hs = await horses_by_id({r.get("horse_id") for r in rows if r.get("horse_id")})
    for r in rows:
        r["horse_name"] = hs.get(r.get("horse_id"), {}).get("name")
    return rows


@router.patch("/records/{kind}/{rid}")
async def update_record(kind: str, rid: str, body: dict, member: dict = Depends(active_member)):
    if kind not in KINDS or not has_perm(member, KINDS[kind]):
        raise HTTPException(403, "Not allowed")
    ch = {k: v for k, v in body.items() if k not in ("id", "version", "created_by", "kind")}
    out = await update_versioned(kind, rid, body.get("version"), ch, member["user_id"])
    if kind == "plans" and body.get("outcome"):
        await record_event(member["user_id"], "plans.outcome", [out["horse_id"]] if out.get("horse_id") else [], now_iso(),
                           f"Outcome: {body['outcome']}", ref={"collection": kind, "id": rid})
    await audit(member["user_id"], f"{kind}.update", kind, rid, {"fields": list(ch)})
    return out
