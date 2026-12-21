from datetime import timedelta, datetime, date, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from pymongo.errors import DuplicateKeyError

from core import (db, uid, now_iso, now_dt, parse_dt, TZ, find_all, active_member, has_perm, base_doc, audit,
                  record_event, update_versioned, local_fmt, local_date, today_local, users_by_id, horses_by_id, clean,
                  allowed_horse_ids, tasks_enabled)
from notify import notify, schedule_job, cancel_jobs, notify_cfg, JOB_HANDLERS

def _feature_on():
    if not tasks_enabled():
        raise HTTPException(404, "Task management is not enabled")


router = APIRouter(prefix="/api", dependencies=[Depends(_feature_on)])
OPEN = ["proposed", "assigned", "acknowledged", "in_progress", "blocked"]
TRANSITIONS = {
    "assign": (["proposed", "blocked"], "assigned"),
    "acknowledge": (["assigned"], "acknowledged"),
    "start": (["assigned", "acknowledged", "blocked"], "in_progress"),
    "complete": (["assigned", "acknowledged", "in_progress"], "completed"),
    "block": (["assigned", "acknowledged", "in_progress"], "blocked"),
    "cancel": (["proposed", "assigned", "acknowledged", "in_progress", "blocked"], "cancelled"),
    "reassign": (["proposed", "assigned", "acknowledged", "in_progress", "blocked"], "assigned"),
    "request_reassignment": (["assigned", "acknowledged", "in_progress"], None),
    "reopen": (["completed", "cancelled"], "assigned"),
}


def shift_of(dt_utc: datetime) -> str:
    return "am" if dt_utc.astimezone(TZ).hour < 13 else "pm"


async def resolve_responsible(horse_ids: list, due_at: str | None) -> dict:
    """Effective-dated barn/shift allocation. Returns {user_id|None, reason, candidates}."""
    if not horse_ids:
        return {"user_id": None, "reason": "No horse: choose a person or send to manager triage", "candidates": []}
    horses = await horses_by_id(horse_ids)
    barns = {h.get("barn_id") for h in horses.values()}
    when = parse_dt(due_at) or now_dt()
    d = when.astimezone(TZ).date().isoformat()
    q = {"barn_id": {"$in": list(barns)}, "start_date": {"$lte": d}, "$or": [{"end_date": None}, {"end_date": {"$gte": d}}],
         "shift": {"$in": [shift_of(when), "all"]}, "role": "lead"}
    rows = await find_all("staff_assignments", q)
    people = sorted({r["user_id"] for r in rows})
    if len(people) == 1:
        return {"user_id": people[0], "reason": f"Barn {', '.join(sorted(b for b in barns if b))} {shift_of(when).upper()} lead on {d}", "candidates": []}
    names = await users_by_id(people)
    return {"user_id": None, "reason": "No unique responsible person for this barn/shift" if people else "Nobody allocated to this barn/shift",
            "candidates": [{"user_id": p, "name": names.get(p, {}).get("name", p)} for p in people]}


async def barn_manager_for(horse_ids: list) -> str | None:
    horses = await horses_by_id(horse_ids)
    for h in horses.values():
        b = await db.barns.find_one({"id": h.get("barn_id")}, {"_id": 0})
        if b and b.get("manager_id"):
            return b["manager_id"]
    m = await db.users.find_one({"role": "barn_manager", "active": {"$ne": False}}, {"_id": 0})
    return m["user_id"] if m else None


async def schedule_task_jobs(task: dict):
    cfg = await notify_cfg()
    v = task["version"]
    if task.get("due_at") and task["status"] in OPEN:
        due = parse_dt(task["due_at"])
        for m in cfg["reminder_minutes"]:
            at = due - timedelta(minutes=m)
            if at > now_dt():
                await schedule_job("task_reminder", at.isoformat(), {"task_id": task["id"], "minutes": m, "due_at": task["due_at"]},
                                   f"rem:{task['id']}:{task['due_at']}:{m}")
        await schedule_job("task_overdue", (due + timedelta(minutes=cfg["overdue_escalation_minutes"])).isoformat(),
                           {"task_id": task["id"], "due_at": task["due_at"]}, f"over:{task['id']}:{task['due_at']}")
    if task["status"] == "assigned" and task.get("assignee_id"):
        await schedule_job("task_ack_timeout", (now_dt() + timedelta(minutes=cfg["ack_timeout_minutes"])).isoformat(),
                           {"task_id": task["id"], "assignee_id": task["assignee_id"]}, f"ack:{task['id']}:{task['assignee_id']}:{v}")


async def _task_reminder(p):
    if not tasks_enabled():
        return
    t = await db.tasks.find_one({"id": p["task_id"]}, {"_id": 0})
    if not t or t["status"] not in OPEN or t.get("due_at") != p["due_at"]:
        return  # stale reminder never fires
    await notify(t.get("assignee_id"), f"Due in {p['minutes']} min", f"{t['title']} at {local_fmt(t['due_at'])}",
                 f"/tasks?task={t['id']}", urgent=t["priority"] == "urgent", task_id=t["id"], dedupe_key=f"rem:{t['id']}:{p['due_at']}:{p['minutes']}")


async def _task_overdue(p):
    if not tasks_enabled():
        return
    t = await db.tasks.find_one({"id": p["task_id"]}, {"_id": 0})
    if not t or t["status"] not in OPEN or t.get("due_at") != p["due_at"]:
        return
    mgr = await barn_manager_for(t.get("horse_ids") or []) or t.get("requester_id")
    await notify(mgr, "Overdue task", f"{t['title']} was due {local_fmt(t['due_at'])} ({t['status']})", f"/tasks?task={t['id']}",
                 urgent=True, task_id=t["id"], dedupe_key=f"over:{t['id']}:{p['due_at']}", kind="escalation")
    await db.tasks.update_one({"id": t["id"]}, {"$set": {"escalated_at": now_iso()}})


async def _ack_timeout(p):
    if not tasks_enabled():
        return
    t = await db.tasks.find_one({"id": p["task_id"]}, {"_id": 0})
    if not t or t["status"] != "assigned" or t.get("assignee_id") != p["assignee_id"]:
        return
    mgr = await barn_manager_for(t.get("horse_ids") or []) or t.get("requester_id")
    await notify(mgr, "Not acknowledged", f"{t['title']} not yet acknowledged by assignee", f"/tasks?task={t['id']}",
                 task_id=t["id"], dedupe_key=f"ack:{t['id']}:{p['assignee_id']}", kind="escalation")


JOB_HANDLERS.update({"task_reminder": _task_reminder, "task_overdue": _task_overdue, "task_ack_timeout": _ack_timeout})


async def create_task(actor: dict, data: dict, source: dict | None = None) -> dict:
    horse_ids = data.get("horse_ids") or []
    assignee = data.get("assignee_id")
    routing = None
    if not assignee and not data.get("personal"):
        routing = await resolve_responsible(horse_ids, data.get("due_at"))
        assignee = routing["user_id"]
    if data.get("personal"):
        assignee = actor["user_id"]
    status = "assigned" if assignee else "proposed"
    t = base_doc(actor["user_id"], title=data["title"], instructions=data.get("instructions", ""), horse_ids=horse_ids,
                 requester_id=actor["user_id"], assignee_id=assignee, accountable_id=data.get("accountable_id") or assignee,
                 group_assignee_ids=data.get("group_assignee_ids") or [], due_at=data.get("due_at"),
                 priority=data.get("priority", "normal"), status=status, kind=data.get("kind", "general"),
                 depends_on=data.get("depends_on") or [], personal=bool(data.get("personal")), source=source or {},
                 series_id=data.get("series_id"), occurrence_key=data.get("occurrence_key"), link=data.get("link") or {},
                 routing=routing, triage=status == "proposed", evidence=[])
    try:
        await db.tasks.insert_one(t)
    except DuplicateKeyError:
        return clean(await db.tasks.find_one({"occurrence_key": data.get("occurrence_key")}, {"_id": 0}))
    await db.task_transitions.insert_one({"id": uid(), "task_id": t["id"], "from": None, "to": status, "actor": actor["user_id"],
                                         "at": now_iso(), "reason": "created" + (f" — {routing['reason']}" if routing else "")})
    await audit(actor["user_id"], "task.create", "task", t["id"], {"title": t["title"]})
    t = clean(t)
    if assignee and assignee != actor["user_id"]:
        await notify(assignee, "New task", f"{t['title']}" + (f" — due {local_fmt(t['due_at'])}" if t.get("due_at") else ""),
                     f"/tasks?task={t['id']}", urgent=t["priority"] == "urgent", task_id=t["id"], dedupe_key=f"new:{t['id']}")
    elif not assignee:
        mgr = await barn_manager_for(horse_ids)
        if mgr:
            await notify(mgr, "Task needs an assignee", t["title"], f"/tasks?task={t['id']}", task_id=t["id"], dedupe_key=f"triage:{t['id']}", kind="triage")
    await schedule_task_jobs(t)
    return t


async def can_act(member, t) -> bool:
    return (has_perm(member, "tasks.manage_all") or member["user_id"] in
            [t.get("assignee_id"), t.get("requester_id"), t.get("accountable_id")] + (t.get("group_assignee_ids") or []))


async def transition(member: dict, task_id: str, action: str, reason: str = "", version: int | None = None,
                     assignee_id: str | None = None, evidence: list | None = None) -> dict:
    t = await db.tasks.find_one({"id": task_id}, {"_id": 0})
    if not t or not await can_act(member, t):
        raise HTTPException(404, "Task not found")
    if action not in TRANSITIONS:
        raise HTTPException(400, "Unknown action")
    allowed, target = TRANSITIONS[action]
    if t["status"] not in allowed:
        raise HTTPException(409, f"Cannot {action} a task that is {t['status']}")
    if action in ("block", "cancel", "request_reassignment") and not reason.strip():
        raise HTTPException(400, "A reason is required")
    if action == "reopen" and not has_perm(member, "tasks.manage_all"):
        raise HTTPException(403, "Reopening requires manager permission")
    if action == "complete" and t.get("kind") == "administration":
        raise HTTPException(409, "Record the actual administration (dose, route, time) from the treatment occurrence")
    if action in ("cancel", "reassign", "assign", "reopen"):
        await guard_administration(member, t, action)
    if action in ("start", "complete") and t.get("depends_on"):
        deps = await find_all("tasks", {"id": {"$in": t["depends_on"]}, "status": {"$ne": "completed"}})
        if deps:
            raise HTTPException(409, f"Waiting on dependency: {deps[0]['title']}")
    changes = {}
    if action in ("reassign", "assign"):
        if not assignee_id:
            raise HTTPException(400, "Choose the new assignee")
        changes.update(assignee_id=assignee_id, accountable_id=assignee_id, triage=False)
    if action == "request_reassignment":
        mgr = await barn_manager_for(t.get("horse_ids") or []) or t["requester_id"]
        await notify(mgr, "Reassignment requested", f"{t['title']}: {reason}", f"/tasks?task={t['id']}", task_id=t["id"], kind="escalation")
        await db.task_transitions.insert_one({"id": uid(), "task_id": t["id"], "from": t["status"], "to": t["status"],
                                             "actor": member["user_id"], "at": now_iso(), "reason": f"reassignment requested: {reason}"})
        return t
    if target:
        changes["status"] = target
    if action == "complete":
        changes["completed_at"] = now_iso()
        changes["completed_by"] = member["user_id"]
    if action == "block":
        changes["blocked_reason"] = reason
    if evidence:
        changes["evidence"] = (t.get("evidence") or []) + evidence
    t2 = await update_versioned("tasks", task_id, version, changes, member["user_id"])
    await db.task_transitions.insert_one({"id": uid(), "task_id": task_id, "from": t["status"], "to": t2["status"], "action": action,
                                         "actor": member["user_id"], "at": now_iso(), "reason": reason})
    await audit(member["user_id"], f"task.{action}", "task", task_id, {"reason": reason})
    if action in ("complete", "cancel"):
        await cancel_jobs(task_id, action)
    if action == "complete":
        await record_event(member["user_id"], "task.completed", t.get("horse_ids"), now_iso(), f"Done: {t['title']}",
                           ref={"collection": "tasks", "id": task_id}, source=t.get("source"))
        if t.get("link", {}).get("service_request_id"):
            from ops import complete_service_request
            await complete_service_request(member, t["link"]["service_request_id"], outcome=reason or "completed via task")
    if action in ("reassign", "assign", "reopen"):
        await notify(t2["assignee_id"], "Task assigned to you", t["title"], f"/tasks?task={task_id}", task_id=task_id,
                     dedupe_key=f"assign:{task_id}:{t2['version']}")
        await schedule_task_jobs(t2)
    if member["user_id"] != t["requester_id"] and action in ("acknowledge", "complete", "block"):
        await notify(t["requester_id"], f"Task {t2['status'].replace('_', ' ')}", f"{t['title']}" + (f" — {reason}" if reason else ""),
                     f"/tasks?task={task_id}", task_id=task_id, dedupe_key=f"req:{task_id}:{action}:{t2['version']}", kind="update")
    return t2


async def reschedule(member: dict, task_id: str, due_at: str, version: int | None = None) -> dict:
    t = await db.tasks.find_one({"id": task_id}, {"_id": 0})
    if not t or not await can_act(member, t):
        raise HTTPException(404, "Task not found")
    if t["status"] not in OPEN:
        raise HTTPException(409, "Only open tasks can be rescheduled")
    await guard_administration(member, t, "reschedule")
    try:
        due_at = parse_dt(due_at).isoformat()
    except (ValueError, AttributeError):
        raise HTTPException(422, "Invalid date-time")
    await cancel_jobs(task_id, "rescheduled")
    t2 = await update_versioned("tasks", task_id, version, {"due_at": due_at}, member["user_id"])
    await db.task_transitions.insert_one({"id": uid(), "task_id": task_id, "from": t["status"], "to": t2["status"], "action": "reschedule",
                                         "actor": member["user_id"], "at": now_iso(), "reason": f"due {local_fmt(t.get('due_at'))} → {local_fmt(due_at)}"})
    await audit(member["user_id"], "task.reschedule", "task", task_id, {"from": t.get("due_at"), "to": due_at})
    await notify(t2.get("assignee_id"), "Task time changed", f"{t['title']} now {local_fmt(due_at)}", f"/tasks?task={task_id}",
                 task_id=task_id, dedupe_key=f"resched:{task_id}:{due_at}")
    await schedule_task_jobs(t2)
    return t2


# ---------------- recurrence ----------------
def occurrences(rule: dict, start: date, days: int = 14) -> list[date]:
    out = []
    until = date.fromisoformat(rule["until"]) if rule.get("until") else None
    exc = set(rule.get("exceptions") or [])
    first = date.fromisoformat(rule["start_date"])
    for i in range(days):
        d = start + timedelta(days=i)
        if d < first or (until and d > until) or d.isoformat() in exc:
            continue
        delta = (d - first).days
        if rule["freq"] == "daily" and delta % max(1, rule.get("interval", 1)) == 0:
            out.append(d)
        elif rule["freq"] == "weekly" and d.weekday() in (rule.get("byweekday") or [first.weekday()]):
            out.append(d)
    return out


async def materialize_series(series: dict):
    owner = await db.users.find_one({"user_id": series["created_by"]}, {"_id": 0})
    for d in occurrences(series["rule"], now_dt().astimezone(TZ).date()):
        due = datetime.combine(d, datetime.strptime(series["rule"]["time_local"], "%H:%M").time(), TZ)
        if due < now_dt():
            continue
        await create_task(owner, {**series["template"], "due_at": due.astimezone(timezone.utc).isoformat(), "series_id": series["id"],
                                  "occurrence_key": f"{series['id']}:{d.isoformat()}"}, {"series_id": series["id"]})


async def _materialize_all(_p):
    for s in (await find_all("task_series", {"status": "active"})) if tasks_enabled() else []:
        try:
            await materialize_series(s)
        except Exception as e:
            await db.task_series.update_one({"id": s["id"]}, {"$set": {"last_error": str(e)[:200]}})
    nxt = (now_dt() + timedelta(hours=6)).replace(minute=0, second=0, microsecond=0)
    await schedule_job("materialize", nxt.isoformat(), {}, f"mat:{nxt.isoformat()}")


JOB_HANDLERS["materialize"] = _materialize_all


# ---------------- API ----------------
class TaskIn(BaseModel):
    title: str
    instructions: str = ""
    horse_ids: list[str] = []
    assignee_id: Optional[str] = None
    group_assignee_ids: list[str] = []
    accountable_id: Optional[str] = None
    due_at: Optional[str] = None
    priority: str = "normal"
    depends_on: list[str] = []
    personal: bool = False
    individual_per_horse: bool = False
    recurrence: Optional[dict] = None

    @field_validator("due_at")
    @classmethod
    def _due(cls, v):
        if v:
            try:
                return parse_dt(v).isoformat()
            except ValueError:
                raise ValueError("due_at must be an ISO date-time")
        return v


async def guard_administration(member, t, action):
    if t.get("kind") == "administration" and not has_perm(member, "treat.authorise"):
        raise HTTPException(403, f"Only authorised staff can {action} a medication administration task — record the administration instead")


class TransitionIn(BaseModel):
    action: str
    reason: str = ""
    version: Optional[int] = None
    assignee_id: Optional[str] = None
    evidence_attachment_ids: list[str] = []


class PatchIn(BaseModel):
    due_at: Optional[str] = None
    version: Optional[int] = None
    title: Optional[str] = None
    instructions: Optional[str] = None
    priority: Optional[str] = None


async def decorate(tasks: list) -> list:
    uids = {x for t in tasks for x in [t.get("assignee_id"), t.get("requester_id")] if x}
    hids = {h for t in tasks for h in t.get("horse_ids") or []}
    us, hs = await users_by_id(uids), await horses_by_id(hids)
    now = now_iso()
    for t in tasks:
        t["assignee_name"] = us.get(t.get("assignee_id"), {}).get("name")
        t["requester_name"] = us.get(t.get("requester_id"), {}).get("name")
        t["horses"] = [{"id": h, "name": hs.get(h, {}).get("name", "?")} for h in t.get("horse_ids") or []]
        t["overdue"] = bool(t.get("due_at") and t["status"] in OPEN and t["due_at"] < now)
    return tasks


@router.post("/tasks")
async def api_create(body: TaskIn, member: dict = Depends(active_member)):
    data = body.model_dump()
    allowed = await allowed_horse_ids(member)
    if allowed is not None and any(h not in allowed for h in body.horse_ids):
        raise HTTPException(403, "Horse not in your scope")
    if body.recurrence:
        rule = {**body.recurrence}
        for k in ("freq", "start_date", "time_local"):
            if not rule.get(k):
                raise HTTPException(400, f"Recurrence needs {k}")
        import re as _re
        if rule["freq"] not in ("daily", "weekly") or not _re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(rule["time_local"])):
            raise HTTPException(422, "Recurrence needs freq daily/weekly and time_local HH:MM")
        try:
            date.fromisoformat(rule["start_date"])
            if rule.get("until"):
                date.fromisoformat(rule["until"])
        except ValueError:
            raise HTTPException(422, "Recurrence dates must be YYYY-MM-DD")
        s = base_doc(member["user_id"], rule=rule, template={k: data[k] for k in ("title", "instructions", "horse_ids", "assignee_id", "priority")}, status="active")
        await db.task_series.insert_one(s)
        await materialize_series(s)
        return {"series": clean(s)}
    if body.individual_per_horse and len(body.horse_ids) > 1:
        return {"tasks": [await create_task(member, {**data, "horse_ids": [h]}) for h in body.horse_ids]}
    return await create_task(member, data)


@router.get("/tasks")
async def api_list(scope: str = "mine", member: dict = Depends(active_member)):
    me = member["user_id"]
    if scope == "team" and has_perm(member, "tasks.manage_all"):
        q = {}
    elif scope == "issued":
        q = {"requester_id": me}
    elif scope == "triage" and has_perm(member, "tasks.manage_all"):
        q = {"status": "proposed"}
    else:
        q = {"$or": [{"assignee_id": me}, {"group_assignee_ids": me}, {"accountable_id": me}]}
    tasks = await decorate(await find_all("tasks", q, sort=[("due_at", 1)], limit=1000))
    today, now = today_local(), now_iso()
    pr = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
    b = {"today": [], "upcoming": [], "overdue": [], "blocked": [], "completed": [], "unscheduled": []}
    for t in tasks:
        if t["status"] == "completed":
            b["completed"].append(t)
        elif t["status"] == "cancelled":
            continue
        elif t["status"] == "blocked":
            b["blocked"].append(t)
        elif t["overdue"]:
            b["overdue"].append(t)
        elif not t.get("due_at"):
            b["unscheduled"].append(t)
        elif local_date(t["due_at"]) == today:
            b["today"].append(t)
        else:
            b["upcoming"].append(t)
    for k in b:
        b[k].sort(key=lambda t: (pr.get(t["priority"], 2), t.get("due_at") or "9"))
    b["completed"] = sorted(b["completed"], key=lambda t: t.get("completed_at") or "", reverse=True)[:50]
    return b


@router.get("/tasks/workload")
async def workload(member: dict = Depends(active_member)):
    if not has_perm(member, "tasks.manage_all"):
        raise HTTPException(403, "Not allowed")
    rows = await db.tasks.aggregate([{"$match": {"status": {"$in": OPEN}}},
                                     {"$group": {"_id": "$assignee_id", "open": {"$sum": 1},
                                                 "overdue": {"$sum": {"$cond": [{"$lt": ["$due_at", now_iso()]}, 1, 0]}}}}]).to_list(200)
    us = await users_by_id([r["_id"] for r in rows if r["_id"]])
    return [{"user_id": r["_id"], "name": us.get(r["_id"], {}).get("name", "Unassigned (triage)"), "open": r["open"], "overdue": r["overdue"]} for r in rows]


@router.get("/tasks/{task_id}")
async def api_get(task_id: str, member: dict = Depends(active_member)):
    t = await db.tasks.find_one({"id": task_id}, {"_id": 0})
    if not t or not await can_act(member, t):
        raise HTTPException(404, "Task not found")
    (t,) = await decorate([t])
    t["history"] = await find_all("task_transitions", {"task_id": task_id}, sort=[("at", 1)])
    us = await users_by_id({h["actor"] for h in t["history"]})
    for h in t["history"]:
        h["actor_name"] = us.get(h["actor"], {}).get("name", h["actor"])
    t["jobs"] = await find_all("jobs", {"payload.task_id": task_id}, sort=[("run_at", 1)], proj={"_id": 0, "type": 1, "run_at": 1, "status": 1})
    t["notifications"] = await find_all("notifications", {"task_id": task_id}, sort=[("created_at", 1)],
                                        proj={"_id": 0, "title": 1, "user_id": 1, "created_at": 1, "push_status": 1, "opened_at": 1})
    return t


@router.post("/tasks/{task_id}/transition")
async def api_transition(task_id: str, body: TransitionIn, member: dict = Depends(active_member)):
    return await transition(member, task_id, body.action, body.reason, body.version, body.assignee_id, body.evidence_attachment_ids)


@router.patch("/tasks/{task_id}")
async def api_patch(task_id: str, body: PatchIn, member: dict = Depends(active_member)):
    if body.due_at:
        return await reschedule(member, task_id, body.due_at, body.version)
    t = await db.tasks.find_one({"id": task_id}, {"_id": 0})
    if not t or not await can_act(member, t):
        raise HTTPException(404, "Task not found")
    await guard_administration(member, t, "edit")
    ch = {k: v for k, v in body.model_dump().items() if v is not None and k not in ("version", "due_at")}
    return await update_versioned("tasks", task_id, body.version, ch, member["user_id"])


@router.get("/task-series")
async def series_list(member: dict = Depends(active_member)):
    return await find_all("task_series", {"created_by": member["user_id"]})


@router.post("/task-series/{sid}/exception")
async def series_exception(sid: str, body: dict, member: dict = Depends(active_member)):
    d = body.get("date")
    s = await db.task_series.find_one({"id": sid, "created_by": member["user_id"]})
    if not s:
        raise HTTPException(404, "Not found")
    await db.task_series.update_one({"id": sid}, {"$addToSet": {"rule.exceptions": d}})
    for t in await find_all("tasks", {"occurrence_key": f"{sid}:{d}", "status": {"$in": OPEN}}):
        await transition(member, t["id"], "cancel", f"exception date {d}")
    return {"ok": True}
