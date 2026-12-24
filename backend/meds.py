"""Chat medication instructions made actionable in Dailies: a structured Peptizole/Antepsin card from an authorised person becomes a
scheduled course on its existing treatment instruction; staff tick each horse once it has actually been given (an administration record).
An instruction or a passed date is never treated as a dose given."""
import re
from datetime import date as _date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from pymongo.errors import DuplicateKeyError

from core import (db, uid, now_iso, now_dt, find_all, active_member, has_perm, require_perm, allowed_horse_ids, horses_by_id, users_by_id,
                  today_local, local_date, record_event, audit, base_doc, parse_dt, TZ)

router = APIRouter(prefix="/api")

# structured chat categories that run as a daily checklist in Dailies; others can be added here later
COURSES = {"peptizole": {"label": "Peptizole", "schedule": "once_daily"}, "antepsin": {"label": "Antepsin", "schedule": "once_daily"}}
# each antibiotic picked in the Antibiotics chat category runs as its own Dailies card
ANTIBIOTICS = {"doxivet": "Doxivet", "wondercef": "Wondercef", "demo3": "Baytril"}  # key kept from the placeholder so any earlier courses carry over
COURSES.update({k: {"label": v, "schedule": "once_daily", "antibiotic": True, "no_tubes": True} for k, v in ANTIBIOTICS.items()})
# Other Medication (any product named in the chat): one card, one tick per dose, doses a day read from the frequency given
COURSES["other"] = {"label": "Other Medication", "schedule": "per_frequency", "no_tubes": True}
BY_LABEL = {"Peptizole": "peptizole", "Antepsin": "antepsin"}  # older chat cards picked up by backfill (antibiotics only ever come from their own category)
PHASES = [("starters", "Starters"), ("continuing", "Continuers"), ("finishers", "Finishers")]


ONCE = ("once daily", "once a day", "once per day", "daily", "sid", "od", "every 24 hours", "24 hourly", "q24h", "1x", "x1", "once")
UNCLEAR = ("alternate", "every other", "eod", "every 2 days", "every second", "48", "weekly", "as needed", "as required", "prn", "if needed", "or")


def doses_per_day(freq: str | None) -> int | None:
    """Doses a day from an explicit frequency, or None when the wording is missing or not clear (never guessed)."""
    f = " ".join((freq or "").casefold().split())
    has = lambda w: re.search(rf"(^|[^a-z0-9]){re.escape(w)}($|[^a-z0-9])", f)
    if not f or any(has(w) for w in UNCLEAR):
        return None
    found = [n for n, words in ((4, ("four times", "4 times", "4x", "x4", "qid", "qds", "every 6 hours", "6 hourly", "q6h")),
                                (3, ("three times", "3 times", "3x", "x3", "tid", "tds", "every 8 hours", "8 hourly", "q8h")),
                                (2, ("twice", "two times", "2 times", "2x", "x2", "bid", "bd", "morning and evening", "am and pm", "am/pm", "am & pm", "every 12 hours", "12 hourly", "q12h")))
             if any(has(w) for w in words)]
    if found:
        return found[0] if len(found) == 1 else None
    return 1 if any(has(w) for w in ONCE) else None


def label_of(ins: dict) -> str:
    t = (ins.get("course") or {}).get("type")
    return ins["product"] if t == "other" else COURSES[t]["label"]


def _dk(day: str, dose: int) -> str:
    return day if dose == 1 else f"{day}#{dose}"


def tubes_txt(n: int) -> str:
    return f"{n} tube{'' if n == 1 else 's'}"


def _d(s: str) -> _date:
    return _date.fromisoformat(s)


def _days(a: str, b: str | None) -> int | None:
    return (_d(b) - _d(a)).days + 1 if b else None  # no last day: an open course, running until the vet stops it


def _runs_on(day: str) -> dict:
    return {"start_date": {"$lte": day}, "$or": [{"end_date": {"$gte": day}}, {"end_date": None}]}


def _in_course(ins: dict, day: str) -> bool:
    return ins["start_date"] <= day and (not ins.get("end_date") or day <= ins["end_date"])


def last_scheduled(ins: dict) -> str:
    """Last day still scheduled: the course's last day, or the day before it was cancelled."""
    c = ins.get("course") or {}
    end = ins.get("end_date") or "9999-12-31"
    if c.get("status") == "cancelled":
        cut = (_d(local_date(c["cancelled_at"])) - timedelta(days=1)).isoformat()
        end = min(end, cut)
    return end


def first_scheduled(ins: dict) -> str:
    """First day doses are due: the start, or the day the frequency was clarified (nobody could tick before then)."""
    return max(ins["start_date"], (ins.get("course") or {}).get("clarified_on") or "")


def schedulable(ins: dict) -> bool:
    return (ins.get("course") or {}).get("status") in ("scheduled", "cancelled")


def halted_from(ins: dict) -> str | None:
    """The first day a course is no longer due: its message was withdrawn (every day), or the instruction was stopped (from that day)."""
    if ins.get("withdrawn") or ins.get("status") in ("withdrawn", "cancelled"):
        return "0000-00-00"
    if ins.get("status") == "stopped":
        return (ins.get("stopped_at") or "0000-00-00")[:10]
    return None


async def horse_states(ids) -> dict:
    return {h["id"]: ("gone" if h.get("status") == "archived" or h.get("merged_into") else h.get("status"))
            for h in await find_all("horses", {"id": {"$in": list(ids)}}, proj={"_id": 0, "id": 1, "status": 1, "merged_into": 1}, limit=5000)}


async def attach(member: dict, ins_id: str, ctype: str):
    """Called when the structured card is saved. Only trainer, vet and barn managers schedule a course; from anyone else the card
    and its instruction stay exactly as before, just not scheduled."""
    ins = await db.treatment_instructions.find_one({"id": ins_id}, {"_id": 0})
    if not ins or ins.get("course") or ctype not in COURSES:
        return
    ok = has_perm(member, "meds.manage")
    st = "scheduled" if ok else "not_scheduled"
    dup = None
    if ok:
        dup = await db.treatment_instructions.find_one({"id": {"$ne": ins_id}, "horse_id": ins["horse_id"], "course.type": ctype, "course.status": "scheduled",
                                                        "start_date": ins["start_date"], "end_date": ins.get("end_date"), **({"product": ins["product"]} if ctype == "other" else {})}, {"_id": 0, "id": 1})
        if dup:
            st = "duplicate"
    course = {"type": ctype, "schedule": COURSES[ctype]["schedule"], "status": st, "issued_by": member["user_id"], "issued_by_name": member.get("name"),
              "issued_at": (ins.get("source") or {}).get("at") or now_iso(), "duplicate_of": dup and dup["id"],
              "history": [{"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "action": "issued", "status": st,
                           "start_date": ins["start_date"], "last_date": ins.get("end_date")}]}
    if ctype == "other":
        n = doses_per_day(ins.get("frequency"))
        course["doses"] = n or 1
        if n is None and st == "scheduled":  # never guess a regimen: an unclear frequency is recorded but not turned into daily ticks
            course["status"] = course["history"][0]["status"] = "frequency_unclear"
            course["unscheduled_reason"] = "Frequency not clear enough to schedule (e.g. once daily, twice daily, every 8 hours) — send it again with a clear frequency"
    await db.treatment_instructions.update_one({"id": ins_id, "course": {"$exists": False}}, {"$set": {"course": course}})


async def backfill():
    """Medication cards sent before this existed: scheduled if their sender may issue courses (same rule as new ones).
    Cards marked 'not scheduled' are looked at again once their sender has been given that right."""
    from core import PERMS
    waiting = await find_all("treatment_instructions", {"course.status": "not_scheduled"}, proj={"_id": 0, "id": 1, "course": 1}, limit=500)
    if waiting:
        ok = {u["user_id"]: u for u in await find_all("users", {"user_id": {"$in": list({w["course"]["issued_by"] for w in waiting})}, "role": {"$in": list(PERMS["meds.manage"])}},
                                                      proj={"_id": 0, "user_id": 1, "name": 1, "role": 1})}
        for w in waiting:
            u = ok.get(w["course"]["issued_by"])
            if u and await db.treatment_instructions.update_one({"id": w["id"], "course.status": "not_scheduled"}, {"$unset": {"course": ""}}):
                await attach({"user_id": u["user_id"], "name": u.get("name"), "role": u["role"]}, w["id"], w["course"]["type"])
    old = await find_all("treatment_instructions", {"product": {"$in": list(BY_LABEL)}, "course": {"$exists": False}, "source.message_id": {"$exists": True},
                                                    "start_date": {"$type": "string"}, "end_date": {"$type": "string"}}, sort=[("created_at", 1)], limit=500)
    if not old:
        return
    us = await users_by_id({o.get("created_by") for o in old})
    for o in old:
        u = us.get(o.get("created_by"))
        if u:
            await attach({"user_id": u["user_id"], "name": u.get("name"), "role": u.get("role")}, o["id"], BY_LABEL[o["product"]])


def _adm_view(a: dict | None) -> dict | None:
    if not a:
        return None
    return {"id": a["id"], "status": a["status"], "administered_at": a.get("administered_at"), "administered_on": a.get("administered_on") or a.get("scheduled_date"),
            "time_known": bool(a.get("administered_at")), "recorded_at": a.get("recorded_at"),
            "by": a.get("administered_by"), "by_name": a.get("confirmed_by_name"), "reason": a.get("reason"), "tubes": a.get("tubes")}


def day_state(d: str, a: dict | None) -> str:
    if a:
        return "given" if a["status"] == "given" else "not_given"
    t = today_local()
    return "scheduled" if d > t else "due" if d == t else "not_confirmed"


async def _course_adms(ins_ids: list) -> dict:
    out = {}
    for a in await find_all("administrations", {"instruction_id": {"$in": ins_ids}, "med_key": {"$type": "string"}}, limit=5000):
        out.setdefault(a["instruction_id"], {})[_dk(a["scheduled_date"], a.get("dose") or 1)] = a
    return out


def course_log(ins: dict, adms: dict) -> dict:
    """The horse profile's view of one course: what was instructed, what is scheduled, and day by day what was confirmed."""
    c = ins.get("course") or {}
    n = c.get("doses") or 1
    days, have = [], set()
    if schedulable(ins):
        end = last_scheduled(ins) if ins.get("end_date") else min(last_scheduled(ins), today_local())  # an open course is listed up to today
        d = _d(first_scheduled(ins))
        while d.isoformat() <= end and len(days) < 360:
            for dose in range(1, n + 1):
                k = _dk(d.isoformat(), dose)
                have.add(k)
                days.append({"date": d.isoformat(), "dose": dose, "state": day_state(d.isoformat(), adms.get(k)), "adm": _adm_view(adms.get(k))})
            d += timedelta(days=1)
    days += [{"date": a["scheduled_date"], "dose": a.get("dose") or 1, "state": day_state(a["scheduled_date"], a), "adm": _adm_view(a),
              "outside_schedule": not _in_course(ins, a["scheduled_date"])} for k, a in sorted(adms.items()) if k not in have]
    days.sort(key=lambda x: (x["date"], x["dose"]))
    return {"type": c.get("type"), "status": c.get("status"), "issued_by_name": c.get("issued_by_name"), "issued_at": c.get("issued_at"),
            "amended": any(h["action"] == "amended" for h in c.get("history") or []), "history": c.get("history") or [], "days": days,
            "given": sum(1 for x in days if x["state"] == "given"), "doses": n, "total": _days(ins["start_date"], ins["end_date"]) * n if ins.get("start_date") and ins.get("end_date") else None, "open_ended": not ins.get("end_date")}


async def horse_courses(treatments: list) -> None:
    """Adds the course log to each of a horse's course instructions (in place)."""
    ids = [t["id"] for t in treatments if t.get("course")]
    if not ids:
        return
    adms = await _course_adms(ids)
    for t in treatments:
        if t.get("course"):
            t["course_log"] = course_log(t, adms.get(t["id"], {}))


@router.get("/meds/day")
async def meds_day(date: str = "", member: dict = Depends(active_member)):
    from portals import _day
    day = _day(date)
    await backfill()
    _d(day)
    allowed = await allowed_horse_ids(member)
    q = {"course.status": {"$in": ["scheduled", "cancelled"]}, **_runs_on(day)}
    cands = await find_all("treatment_instructions", q, limit=2000)
    # courses with a confirmation on this day always show (also after an amendment or cancellation), so history is never lost
    on_day = await find_all("administrations", {"scheduled_date": day, "med_key": {"$type": "string"}}, limit=2000)
    extra = {a["instruction_id"] for a in on_day} - {c["id"] for c in cands}
    if extra:  # read directly: a withdrawn course's dose given that day stays visible as history (never as due)
        cands += await db.treatment_instructions.find({"id": {"$in": list(extra)}}, {"_id": 0}).to_list(2000)
    cands = [c for c in cands if allowed is None or c["horse_id"] in allowed]
    hstate = await horse_states({c["horse_id"] for c in cands})
    cands = [c for c in cands if hstate.get(c["horse_id"]) != "gone"]  # a hidden test horse or one merged into another shows on that record only
    adms = await _course_adms([c["id"] for c in cands])
    hs = await horses_by_id({c["horse_id"] for c in cands})
    rows = []
    for c in cands:
        n = c["course"].get("doses") or 1
        for dose in range(1, n + 1):
            a = adms.get(c["id"], {}).get(_dk(day, dose))
            halt = halted_from(c)
            live = (schedulable(c) and first_scheduled(c) <= day <= last_scheduled(c) and not (halt and day >= halt)
                    and hstate.get(c["horse_id"]) not in ("departed", "left"))  # stopped or withdrawn: earlier doses stay as history, nothing more is due
            if not live and not a:
                continue
            end = c.get("end_date")
            phase = "starters" if day == c["start_date"] else "finishers" if day == end else "continuing"
            if not _in_course(c, day):
                phase = "continuing"
            log_ = adms.get(c["id"], {})
            prev = [x for k, x in sorted(log_.items()) if k < day and x["status"] == "given" and x.get("tubes")]
            rows.append({"instruction_id": c["id"], "row_key": _dk(c["id"], dose), "dose": dose, "doses": n, "type": c["course"]["type"], "phase": phase, "single_day": c["start_date"] == end, "open_ended": not end,
                         "horse": {"id": c["horse_id"], "name": hs.get(c["horse_id"], {}).get("name", "?")}, "product": label_of(c), "dose_text": c.get("dose"),
                         "frequency": c.get("frequency"), "start_date": c["start_date"], "last_date": end, "day_no": (_d(day) - _d(c["start_date"])).days + 1,
                         "total": _days(c["start_date"], end) * n if end else None, "days": _days(c["start_date"], end), "given": sum(1 for x in log_.values() if x["status"] == "given"), "state": day_state(day, a), "adm": _adm_view(a),
                         "course_status": c["course"]["status"], "outside_schedule": not live, "author": c["course"].get("issued_by_name"),
                         "source": {k: (c.get("source") or {}).get(k) for k in ("channel_id", "message_id")}, "note": c.get("notes"),
                         "tubes_default": prev[-1]["tubes"] if prev else 1})  # the amount given last time on this course, else 1 tube
    live_by = {}
    for r in rows:
        if r["course_status"] == "scheduled" and not r["outside_schedule"]:
            live_by.setdefault((r["horse"]["id"], r["type"], r["product"] if r["type"] == "other" else "", r["dose"]), []).append(r)
    for group in live_by.values():
        for r in group:
            r["conflict"] = len(group) > 1  # two instructions for the same horse and medication on one day: flagged, never merged
    t = today_local()
    for r in rows:
        r["can_confirm"] = (has_perm(member, "meds.confirm") and day <= t and not r["adm"] and not r.get("conflict") and r["course_status"] == "scheduled" and not r["outside_schedule"])
        r["can_correct"] = bool(r["adm"]) and (has_perm(member, "meds.manage") or (r["adm"] or {}).get("by") == member["user_id"])
    rows.sort(key=lambda r: (r["horse"]["name"].lower(), r["product"].lower(), r["dose"]))
    sections = []
    for k, v in COURSES.items():
        for p, pl in PHASES:
            rs = [r for r in rows if r["type"] == k and r["phase"] == p]
            if rs:
                sections.append({"key": f"{k}_{p}", "type": k, "phase": p, "label": f"{v['label']} {pl}", "rows": rs})
    return {"date": day, "today": t, "sections": sections, "clarify": await _clarify_rows(day, member, allowed), "courses": [{"type": k, "label": v["label"], "antibiotic": bool(v.get("antibiotic"))} for k, v in COURSES.items()], "count": len(rows), "given": sum(1 for r in rows if r["state"] == "given"),
            "open": sum(1 for r in rows if r["state"] in ("due", "not_confirmed")), "can_manage": has_perm(member, "meds.manage")}


class ConfirmIn(BaseModel):
    client_id: str
    instruction_id: str
    date: str
    status: str = "given"
    administered_at: Optional[str] = None
    reason: Optional[str] = None
    tubes: int = 1
    dose: int = 1

    @field_validator("dose")
    @classmethod
    def _ds(cls, v):
        if not 1 <= v <= 4:
            raise ValueError("dose must be 1-4")
        return v

    @field_validator("tubes")
    @classmethod
    def _t(cls, v):
        if v not in (1, 2):
            raise ValueError("tubes must be 1 or 2")
        return v

    @field_validator("status")
    @classmethod
    def _s(cls, v):
        if v not in ("given", "not_given"):
            raise ValueError("status must be given or not_given")
        return v


async def _course(member, ins_id: str) -> dict:
    ins = await db.treatment_instructions.find_one({"id": ins_id}, {"_id": 0})
    if not ins or not ins.get("course"):
        raise HTTPException(404, "Treatment course not found")
    allowed = await allowed_horse_ids(member)
    if allowed is not None and ins["horse_id"] not in allowed:
        raise HTTPException(403, "This horse is outside your area")
    return ins


def _clock(v: str | None) -> str:
    return datetime.fromisoformat(v).astimezone(TZ).strftime("%H:%M") if v else ""


@router.post("/meds/confirm")
async def confirm(body: ConfirmIn, member: dict = Depends(require_perm("meds.confirm"))):
    from portals import _day
    _day(body.date)
    if body.status == "not_given" and len((body.reason or "").strip()) < 3:
        raise HTTPException(422, "Say why it was not given")
    old = await db.administrations.find_one({"client_id": body.client_id}, {"_id": 0})
    if old:
        if old.get("effects"):  # saved, but its horse history / operation link was interrupted: finish it now
            await _adm_effects(old)
        return {"ok": True, "repeat": True, "administration": _adm_view(old)}  # the same tick sent again (retry after no signal): one record only
    ins = await _course(member, body.instruction_id)
    halt = halted_from(ins)
    if ins.get("withdrawn") or (halt and body.date >= halt):  # deleted message or stopped instruction: a tick queued on a phone before that is refused, never recorded
        raise HTTPException(409, "This instruction was withdrawn — the course no longer exists" if ins.get("withdrawn") or ins.get("status") == "withdrawn"
                            else f"This course was {ins.get('status')} — nothing more is due")
    if (await horse_states([ins["horse_id"]])).get(ins["horse_id"]) in ("gone", "departed", "left"):
        raise HTTPException(409, "This horse is no longer in the yard register — nothing more is due on this course")
    _d(body.date)
    if ins["course"]["status"] != "scheduled" or not (first_scheduled(ins) <= body.date <= last_scheduled(ins)):
        raise HTTPException(409, "This course was cancelled — nothing more is due" if ins["course"]["status"] == "cancelled"
                            else "This horse is no longer scheduled for that day — the course was changed or cancelled")
    if body.date > today_local():
        raise HTTPException(422, "A dose can only be confirmed on or after its day")
    doses = ins["course"].get("doses") or 1
    if body.dose > doses:
        raise HTTPException(422, f"This course has {doses} dose{'s' if doses > 1 else ''} a day")
    other = ins["course"]["type"] == "other"
    others = await db.treatment_instructions.count_documents({"id": {"$ne": ins["id"]}, "horse_id": ins["horse_id"], "course.type": ins["course"]["type"],
                                                              "course.status": "scheduled", **_runs_on(body.date),
                                                              "withdrawn": {"$ne": True}, "status": {"$nin": ["stopped", "withdrawn", "cancelled"]},
                                                              **({"product": ins["product"]} if other else {})})
    if others:
        raise HTTPException(409, "Two instructions overlap for this horse — ask the trainer, vet or barn manager to cancel one first")
    # when it was given vs when it was entered: a dose ticked later for an earlier day gets that day, never the recording time
    late = not body.administered_at and body.date < today_local()
    at = body.administered_at or (None if late else now_iso())
    p = parse_dt(at) if at else None
    if at and (not p or p > now_dt() + timedelta(minutes=5) or p.astimezone(TZ).strftime("%Y-%m-%d") > body.date):
        raise HTTPException(422, "Administration time is not valid")
    label = label_of(ins)
    tubes = body.tubes if body.status == "given" and not COURSES[ins["course"]["type"]].get("no_tubes") else None  # antibiotics and other medication aren't given in tubes
    med_key = _dk(f"{ins['id']}:{body.date}", body.dose)
    # The claim is taken on the course itself, atomically and only while it is still scheduled. A cancellation is a write on the same
    # record, so the two are strictly ordered: a dose claimed first is genuine history; one arriving after the cancellation is refused.
    claimed = await db.treatment_instructions.find_one_and_update(
        {"id": ins["id"], "course.status": "scheduled", "withdrawn": {"$ne": True}, "start_date": {"$lte": body.date},
         "$and": [{"$or": [{"end_date": {"$gte": body.date}}, {"end_date": None}]},
                  {"$or": [{f"course.claims.{med_key}": {"$exists": False}}, {f"course.claims.{med_key}.c": body.client_id}]}]},
        {"$set": {f"course.claims.{med_key}": {"c": body.client_id, "at": now_iso()}}}, projection={"_id": 0, "id": 1})
    if not claimed:
        ex = await db.administrations.find_one({"med_key": med_key}, {"_id": 0})
        if ex:
            raise HTTPException(409, f"Already recorded by {ex.get('confirmed_by_name') or 'someone else'} at {_clock(ex.get('administered_at'))}")
        cur = await db.treatment_instructions.find_one({"id": ins["id"]}, {"_id": 0, "course.status": 1, "withdrawn": 1})
        if cur and cur.get("course", {}).get("status") == "scheduled" and not cur.get("withdrawn"):
            raise HTTPException(409, "Someone else is recording this dose right now")
        raise HTTPException(409, "This horse is no longer scheduled for that day — the course was changed or cancelled")
    src = {**{k: (ins.get("source") or {}).get(k) for k in ("channel_id", "message_id", "item_idx")}, "instruction_id": ins["id"]}
    doc = base_doc(member["user_id"], instruction_id=ins["id"], horse_id=ins["horse_id"], product=label, medication=ins["course"]["type"],
                   planned_dose=str(tubes) if tubes else "", unit=(" tube" if tubes == 1 else " tubes") if tubes else "", route="",
                   tubes=tubes, due_at=f"{body.date}T12:00:00+00:00", local_date=body.date, scheduled_date=body.date,
                   status="given" if body.status == "given" else "omitted", administered_at=at, administered_on=body.date, time_known=bool(at), administered_by=member["user_id"],
                   confirmed_by_name=member.get("name"), recorded_at=now_iso(), reason=body.reason, client_id=body.client_id,
                   occurrence_key=f"med:{ins['id']}:{body.date}:{uid()}", med_key=med_key, dose=body.dose, source=src,
                   effects="pending", doses_per_day=doses, day_no=(_d(body.date) - _d(ins['start_date'])).days + 1, course_days=_days(ins['start_date'], ins.get('end_date')))
    try:
        await db.administrations.insert_one(doc)
    except DuplicateKeyError:
        ex = await db.administrations.find_one({"$or": [{"med_key": doc["med_key"]}, {"client_id": body.client_id}]}, {"_id": 0})
        if ex and ex.get("client_id") == body.client_id:
            return {"ok": True, "repeat": True, "administration": _adm_view(ex)}
        raise HTTPException(409, f"Already recorded by {(ex or {}).get('confirmed_by_name') or 'someone else'} at {_clock((ex or {}).get('administered_at'))}")
    await _adm_effects(doc)
    return {"ok": True, "administration": _adm_view(doc)}


async def _adm_effects(doc: dict):
    """Idempotent follow-on of a confirmed dose: horse history, operation link and audit. Repeated safely after an interruption."""
    ins = await db.treatment_instructions.find_one({"id": doc["instruction_id"]}, {"_id": 0}) or {}
    tubes, doses, by = doc.get("tubes"), doc.get("doses_per_day") or 1, doc.get("confirmed_by_name")
    what = (f"given ({tubes_txt(tubes)})" if tubes else "given") if doc["status"] == "given" else "not given"
    part = f" (dose {doc['dose']} of {doses})" if doses > 1 else ""
    when = doc.get("administered_at") or f"{doc.get('administered_on') or doc['scheduled_date']}T12:00:00+00:00"  # time not given: placed on its day
    late = "" if doc.get("administered_at") else f" — given on {doc.get('administered_on') or doc['scheduled_date']}, time not recorded, entered {str(doc.get('recorded_at'))[:16].replace('T', ' ')} UTC"
    await record_event(doc["administered_by"], f"administration.{doc['status']}", [doc["horse_id"]], when,
                       f"{doc['product']} {what}{part} — confirmed by {by} (day {doc.get('day_no')}{(' of ' + str(doc['course_days'])) if doc.get('course_days') else ', ongoing'}){late}",
                       ref={"collection": "administrations", "id": doc["id"]}, source=doc.get("source"), status="confirmed" if doc["status"] == "given" else "observed",
                       idem_key=f"adm|{doc['id']}")
    if ins.get("op_id"):
        await db.operations.update_one({"id": ins["op_id"], "history.administration.id": {"$ne": doc["id"]}},
                                       {"$addToSet": {"links": {"collection": "administrations", "id": doc["id"], "role": "administration"}},
                                        "$push": {"history": {"at": when, "processed_at": now_iso(), "by": doc["administered_by"],
                                                              "administration": {"id": doc["id"], "status": doc["status"], "date": doc["scheduled_date"]}}}})
    if not await db.audit.find_one({"action": "medication.confirm", "entity_id": doc["id"]}, {"_id": 1}):
        await audit(doc["administered_by"], "medication.confirm", "administration", doc["id"], {"instruction_id": doc["instruction_id"], "date": doc["scheduled_date"], "status": doc["status"]})
    await db.administrations.update_one({"id": doc["id"]}, {"$unset": {"effects": ""}})


async def recover_effects(stale_s: int = 60) -> int:
    """Doses saved whose follow-on writes never finished, and claims whose dose was never saved (released so the dose can be ticked)."""
    cut, n = (now_dt() - timedelta(seconds=stale_s)).isoformat(), 0
    for a in await find_all("administrations", {"effects": "pending", "recorded_at": {"$lt": cut}}, limit=500):
        await _adm_effects(a)
        n += 1
    for ins in await find_all("treatment_instructions", {"course.claims": {"$exists": True, "$ne": {}}}, proj={"_id": 0, "id": 1, "course.claims": 1}, limit=2000):
        for k, c in (ins["course"].get("claims") or {}).items():
            if c.get("at", "") < cut and not await db.administrations.find_one({"client_id": c.get("c")}, {"_id": 1}):
                await db.treatment_instructions.update_one({"id": ins["id"], f"course.claims.{k}.c": c.get("c")}, {"$unset": {f"course.claims.{k}": ""}})
                n += 1
    return n


class ReasonIn(BaseModel):
    reason: str

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = " ".join((v or "").split())
        if not v:
            raise ValueError("Give a reason")
        return v[:300]


@router.post("/meds/administrations/{adm_id}/correct")
async def correct(adm_id: str, body: ReasonIn, member: dict = Depends(active_member)):
    """An accidental tick is withdrawn, not deleted: the original confirmation and the correction both stay in the record."""
    a = await db.administrations.find_one({"id": adm_id, "med_key": {"$type": "string"}}, {"_id": 0})
    if not a:
        raise HTTPException(404, "Confirmation not found")
    await _course(member, a["instruction_id"])
    if not (has_perm(member, "meds.manage") or a.get("administered_by") == member["user_id"]):
        raise HTTPException(403, "Only the person who ticked it, or a trainer, vet or barn manager, can correct it")
    fix = {"by": member["user_id"], "by_name": member.get("name"), "at": now_iso(), "reason": body.reason, "previous_status": a["status"]}
    r = await db.administrations.update_one({"id": adm_id, "med_key": a["med_key"]}, {"$set": {"status": "corrected", "correction": fix, "updated_at": now_iso(),
                                                                                                "med_key_void": a["med_key"]}, "$unset": {"med_key": ""}})
    if not r.modified_count:
        raise HTTPException(409, "Already corrected")
    # the corrected day can be ticked again: its claim on the course is released (only if still held by this confirmation)
    await db.treatment_instructions.update_one({"id": a["instruction_id"], f"course.claims.{a['med_key']}.c": a.get("client_id")}, {"$unset": {f"course.claims.{a['med_key']}": ""}})
    await record_event(member["user_id"], "administration.corrected", [a["horse_id"]], now_iso(),
                       f"{a['product']} confirmation for {a['scheduled_date']} withdrawn by {member.get('name')}: {body.reason}",
                       ref={"collection": "administrations", "id": adm_id}, source=a.get("source"), status="observed", idem_key=f"adm|{adm_id}|corrected")
    await audit(member["user_id"], "medication.correct", "administration", adm_id, fix)
    return {"ok": True}


class AmendIn(BaseModel):
    start_date: str
    last_date: Optional[str] = None  # antibiotics and other medication may stay open until the vet decides
    reason: Optional[str] = None

    @field_validator("start_date", "last_date")
    @classmethod
    def _dd(cls, v):
        if v is not None:
            _date.fromisoformat(v)
        return v


async def _resync(member, ins_id: str):
    from treatments import _sync_ins
    await _sync_ins(member, ins_id, "amendment")


async def _clarify_rows(day: str, member: dict, allowed) -> list[dict]:
    """Medication instructions whose frequency isn't clear: shown on their days as needing clarification, never as doses to tick."""
    q = {"course.status": "frequency_unclear", "withdrawn": {"$ne": True}, **_runs_on(day)}
    cs = [c for c in await find_all("treatment_instructions", q, limit=2000) if allowed is None or c["horse_id"] in allowed]
    hs = await horses_by_id({c["horse_id"] for c in cs})
    can = has_perm(member, "meds.manage")
    return [{"instruction_id": c["id"], "horse": {"id": c["horse_id"], "name": hs.get(c["horse_id"], {}).get("name", "?")}, "product": c.get("product"),
             "dose_text": c.get("dose"), "frequency": c.get("frequency"), "start_date": c["start_date"], "last_date": c.get("end_date"), "note": c.get("notes"),
             "author": c["course"].get("issued_by_name"), "reason": c["course"].get("unscheduled_reason"), "can_clarify": can,
             "source": {k: (c.get("source") or {}).get(k) for k in ("channel_id", "message_id")}} for c in cs]


class ClarifyIn(BaseModel):
    frequency: str
    dose: Optional[str] = None


@router.post("/meds/courses/{ins_id}/clarify")
async def clarify(ins_id: str, body: ClarifyIn, member: dict = Depends(require_perm("meds.manage"))):
    """An authorised person states the frequency (and dose if missing); only then do the daily doses appear. No charge is made by this."""
    ins = await _course(member, ins_id)
    if ins["course"]["status"] != "frequency_unclear":
        raise HTTPException(409, "This instruction no longer needs clarifying")
    n = doses_per_day(body.frequency)
    if n is None:
        raise HTTPException(422, "Give a clear frequency, e.g. once daily, twice daily or every 8 hours")
    last = ins.get("end_date")  # none given: the course stays open until the vet stops it
    dose = (body.dose or "").strip()[:60] or ins.get("dose")
    h = {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "action": "clarified", "status": "scheduled",
         "from": {"frequency": ins.get("frequency"), "dose": ins.get("dose"), "last_date": ins.get("end_date")}, "frequency": body.frequency.strip()[:60], "dose": dose, "last_date": last}
    r = await db.treatment_instructions.update_one({"id": ins_id, "course.status": "frequency_unclear"},
                                                   {"$set": {"frequency": h["frequency"], "dose": dose, "end_date": last, "course.status": "scheduled", "course.clarified_on": today_local(), "course.doses": n, "updated_at": now_iso()},
                                                    "$unset": {"course.unscheduled_reason": ""}, "$inc": {"version": 1}, "$push": {"course.history": h}})
    if not r.modified_count:
        raise HTTPException(409, "Someone else clarified this just now")
    await record_event(member["user_id"], "treatment.clarified", [ins["horse_id"]], now_iso(), f"{label_of(ins)}: {h['frequency']} (clarified by {member.get('name')})",
                       ref={"collection": "treatment_instructions", "id": ins_id}, source=ins.get("source"), status="planned")
    await audit(member["user_id"], "medication.clarify", "treatment_instruction", ins_id, h)
    await _resync(member, ins_id)
    return {"ok": True, "doses_per_day": n}


@router.post("/meds/courses/{ins_id}/amend")
async def amend(ins_id: str, body: AmendIn, member: dict = Depends(require_perm("meds.manage"))):
    ins = await _course(member, ins_id)
    if ins["course"]["status"] != "scheduled":
        raise HTTPException(409, "Only a scheduled course can be changed")
    if not body.last_date and not (COURSES[ins["course"]["type"]].get("antibiotic") or ins["course"]["type"] == "other"):
        raise HTTPException(422, "Give the last day of the course")
    if body.last_date and body.last_date < body.start_date:
        raise HTTPException(422, "Last day is before the start date")
    if body.last_date and _days(body.start_date, body.last_date) > 120:
        raise HTTPException(422, "A course can be at most 120 days")
    if (body.start_date, body.last_date) == (ins["start_date"], ins.get("end_date")):
        return {"ok": True, "unchanged": True}
    h = {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "action": "amended", "reason": body.reason,
         "from": {"start_date": ins["start_date"], "last_date": ins.get("end_date")}, "start_date": body.start_date, "last_date": body.last_date}
    r = await db.treatment_instructions.update_one({"id": ins_id, "version": ins.get("version", 1)},
                                                   {"$set": {"start_date": body.start_date, "end_date": body.last_date, "updated_at": now_iso()},
                                                    "$inc": {"version": 1}, "$push": {"course.history": h}})
    if not r.modified_count:
        raise HTTPException(409, "Someone else changed this course just now — reopen it and try again")
    await record_event(member["user_id"], "treatment.amended", [ins["horse_id"]], now_iso(),
                       f"{label_of(ins)} course changed by {member.get('name')}: {ins['start_date']}–{ins.get('end_date') or 'ongoing'} → {body.start_date}–{body.last_date or 'ongoing'}",
                       ref={"collection": "treatment_instructions", "id": ins_id}, source=ins.get("source"), status="planned")
    await audit(member["user_id"], "medication.amend", "treatment_instruction", ins_id, h)
    await _resync(member, ins_id)
    return {"ok": True}


@router.post("/meds/courses/{ins_id}/cancel")
async def cancel(ins_id: str, body: ReasonIn, member: dict = Depends(require_perm("meds.manage"))):
    """Stops future days; every day already confirmed stays in the record."""
    ins = await _course(member, ins_id)
    return await _cancel(member, ins, body.reason)


async def _cancel(member: dict, ins: dict, reason: str):
    ins_id = ins["id"]
    st = ins["course"]["status"]
    if st not in ("scheduled", "frequency_unclear"):  # awaiting clarification can be withdrawn without inventing a dose or frequency
        raise HTTPException(409, "This course is not scheduled")
    t = now_iso()
    h = {"at": t, "by": member["user_id"], "by_name": member.get("name"), "action": "cancelled", "reason": reason, **({"before": st} if st != "scheduled" else {})}
    r = await db.treatment_instructions.update_one({"id": ins_id, "course.status": st},
                                                   {"$set": {"course.status": "cancelled", "course.cancelled_at": t, "status": "cancelled", "updated_at": t},
                                                    "$inc": {"version": 1}, "$push": {"course.history": h}})
    if not r.modified_count:
        raise HTTPException(409, "Already cancelled")
    await record_event(member["user_id"], "treatment.cancelled", [ins["horse_id"]], t,
                       f"{label_of(ins)} course cancelled by {member.get('name')}: {reason}",
                       ref={"collection": "treatment_instructions", "id": ins_id}, source=ins.get("source"), status="observed")
    await audit(member["user_id"], "medication.cancel", "treatment_instruction", ins_id, h)
    await _resync(member, ins_id)
    await db.operations.update_one({"links": {"$elemMatch": {"collection": "treatment_instructions", "id": ins_id}}},  # the horse overview shows who and why too
                                   {"$push": {"outcomes": {"action": "cancel", "reason": reason, "by_name": member.get("name"), "at": t, "horse_ids": [ins["horse_id"]]}}})
    return {"ok": True}


async def stop_from_chat(member: dict, horse_id: str, product: str, status: str, day: str, src: dict):
    """Other Medication sent as Stopped / On hold / Finished by someone allowed to change courses: the horse's running course of the
    same product stops from that day (days already confirmed stay). From anyone else it is only recorded, the course is unchanged."""
    if not has_perm(member, "meds.manage"):
        return
    ins = await db.treatment_instructions.find_one({"horse_id": horse_id, "course.type": "other", "course.status": {"$in": ["scheduled", "frequency_unclear"]}, "withdrawn": {"$ne": True},
                                                   "product": {"$regex": f"^{re.escape(product.strip())}$", "$options": "i"}, "start_date": {"$lte": day}},
                                                  {"_id": 0}, sort=[("start_date", -1)])
    if ins:
        await _cancel(member, ins, f"{status} in chat (message {src.get('message_id')})")
