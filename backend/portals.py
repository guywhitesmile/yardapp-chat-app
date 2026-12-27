"""Vet, Farrier, Clipping and Transport portals (their own dailies, ticked by the visiting vet / lorry driver), racecourse distances,
and the day-by-day Accounts summary of chargeable items for Henry."""
import functools
from collections import defaultdict
from datetime import date as _date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, now_iso, uid, find_all, require_perm, active_member, has_perm, get_config, set_config, horses_by_id, today_local, record_event, base_doc, require_active

router = APIRouter(prefix="/api")

# every racecourse in Ireland; distances (one way, km) are set once in Accounts
# kept for display/evidence; only ESTABLISHED products are owner charges today (antibiotics / other medication: rule to agree)
ESTABLISHED = {"peptizole", "antepsin"}
IRISH_COURSES = ["Ballinrobe", "Bellewstown", "Clonmel", "Cork", "Curragh", "Down Royal", "Downpatrick", "Dundalk", "Fairyhouse", "Galway",
                 "Gowran Park", "Kilbeggan", "Killarney", "Laytown", "Leopardstown", "Limerick", "Listowel", "Naas", "Navan", "Punchestown",
                 "Roscommon", "Sligo", "Thurles", "Tipperary", "Tramore", "Wexford"]
PRICES = {"peptizole": 18.0, "antepsin": 6.25}  # per tube, until the price lists are added


def _day(d: Optional[str]) -> str:
    d = d or today_local()
    try:
        _date.fromisoformat(d)
    except ValueError:
        raise HTTPException(422, "Date is not valid")
    return d


MI_KM = 1.609344


def _km(km=None, miles=None):
    """Distances are kilometres. Figures entered as miles before 2026-12-24 are converted when read; the stored miles stay as entered."""
    if km is not None:
        return km
    return round(miles * MI_KM, 1) if miles is not None else None


def _driver_km(st: dict):
    if st.get("driver_km"):
        return st["driver_km"]
    m = st.get("driver_miles")
    return {**m, "value": _km(miles=m["value"]), "entered_miles": m["value"]} if m else None


async def courses() -> list[dict]:
    km, miles = await get_config("racecourse_km", {}), await get_config("racecourse_miles", {})
    extra = sorted({c for c in [*km, *miles] if c not in IRISH_COURSES})
    return [{"name": c, "km": km[c] if c in km else _km(miles=miles.get(c))} for c in IRISH_COURSES + extra]


async def course_names() -> set:
    return {c["name"] for c in await courses()} | set(await db.hri_declarations.distinct("racecourse"))


STAFF_Q = {"role": {"$nin": ["pending", "visiting_vet"]}, "active": {"$ne": False}}  # yard staff and lorry drivers


async def staff_named(ids: list) -> list[dict]:
    if len(set(ids)) > 40:
        raise HTTPException(422, "Too many staff")
    by = {s["user_id"]: s["name"] for s in await racing_staff_list()}
    if any(i not in by for i in ids):
        raise HTTPException(422, "Choose staff from the list")
    return [{"id": i, "name": by[i]} for i in dict.fromkeys(ids)]


async def driver_named(uid_: str) -> dict:
    """Anyone on the Going Racing staff list can drive a journey: YardApp employees and When I Work staff (Driver need not be their role)."""
    u = next((s for s in await racing_staff_list() if s["user_id"] == uid_), None) if uid_ else None
    if not u:
        raise HTTPException(422, "Choose the driver from the list")
    return {"id": u["user_id"], "name": u["name"]}


async def has_assigned_journey(member: dict) -> bool:
    """An employee without the transport portal whose effective journeys (after any reassignment) include one assigned to or driven by them."""
    me = member["user_id"]
    days = {t.get("date") or t["id"].split("|")[0] for t in await find_all("transport_trips", {"$or": [{"assigned_driver.id": me}, {"driver_id": me}, {"snapshot.assigned_driver.id": me}]},
                                                                           proj={"_id": 0, "date": 1, "id": 1}, limit=500)}
    days |= {e.get("values", {}).get("race_date") for e in await find_all("structured_entries", {"type": "going_racing", "values.driver.id": me, "withdrawn": {"$ne": True}},
                                                                             proj={"_id": 0, "values.race_date": 1}, limit=500)}
    for day in sorted((d for d in days if d and d[:4].isdigit()), reverse=True)[:60]:  # the instruction alone is not enough: the current journey must still be theirs
        if any(_mine(t, member) for t in await trips(day)):
            return True
    return False


async def transport_member(member: dict = Depends(active_member)) -> dict:
    """Drivers, Henry and the office see every journey; anyone else only the journeys assigned to them, and only while they are."""
    if has_perm(member, "portal.transport"):
        return member
    if member.get("role") != "pending" and await has_assigned_journey(member):
        return {**member, "journey_only": True}
    raise HTTPException(403, "Not allowed")


def _mine(t: dict, member: dict) -> bool:
    return (t.get("assigned_driver") or {}).get("id") == member["user_id"] or t.get("driver_id") == member["user_id"]


async def racing_staff_list() -> list[dict]:
    """YardApp users (incl. lorry drivers) plus When I Work staff who have no YardApp login."""
    us = await find_all("users", STAFF_Q, proj={"_id": 0, "user_id": 1, "name": 1, "role": 1, "extra_roles": 1}, limit=5000)
    for u in us:  # Driver may be someone's main or second role
        u["is_driver"] = "driver" in {u.get("role"), *(u.pop("extra_roles", None) or [])}
    linked = {u["user_id"] for u in us}
    ds = await find_all("staff_directory", {"active": True}, proj={"_id": 0, "id": 1, "name": 1, "user_id": 1, "positions": 1}, limit=5000)
    extra = [{"user_id": d["id"], "name": d["name"], "role": "wheniwork", "positions": d.get("positions") or []} for d in ds if d.get("user_id") not in linked]
    return sorted(us + extra, key=lambda x: x["name"].casefold())


@router.get("/portal/racecourses")
async def get_courses(member: dict = Depends(require_perm("chat.use"))):
    return await courses()


@router.get("/portal/staff")
async def racing_staff(member: dict = Depends(require_perm("chat.use"))):
    return await racing_staff_list()


class MilesIn(BaseModel):
    name: str
    km: Optional[float] = None
    miles: Optional[float] = None  # an older app version on a phone may still send miles: converted


@router.post("/accounts/racecourses")
async def set_miles(body: MilesIn, member: dict = Depends(require_perm("accounts.daily"))):
    name = " ".join(body.name.split())[:60]
    km = _km(body.km, body.miles)
    if not name or (km is not None and not 0 < km < 1600):
        raise HTTPException(422, "Enter the racecourse and a distance in kilometres (one way)")
    cfg = await get_config("racecourse_km", {})
    cfg[name] = km
    await set_config("racecourse_km", cfg, member["user_id"])
    return await courses()


# ---------------- Vet and Farrier portals ----------------
# kind -> (ticks collection, Dailies group, category within the group, word used in messages)
JOBS = {"vet": ("vet_jobs", "veterinary", None, "Vet"), "farrier": ("farrier_jobs", "services", "farriery", "Farrier"),
        "clipping": ("clipping_jobs", "services", "clipping", "Clipper"), "chiropractor": ("chiropractor_jobs", "services", "chiropractor", "Chiropractor"),
        "physio": ("physio_jobs", "services", "physio", "Physio")}
PROFESSIONS = ("chiropractor", "physio")
# provisional, to be refined with Henry and the vet: which work needs a written result before it can be completed
RESULTS_DEFAULT = {"vet": ["Stomach scope", "Bloods", "X-ray", "Tracheal wash", "Xray back", "Xray + treat back", "Scope"], "chiropractor": False, "physio": False}


async def results_rules() -> dict:
    return {**RESULTS_DEFAULT, **(await get_config("portal_results_required", {}) or {})}


def _procedure(plan: dict) -> str:
    return "Stomach scope" if plan.get("form") == "stomach_scope" else (plan.get("text") or "").split(" · ")[0]


def _needs_result(kind: str, plan: dict, rules: dict) -> bool:
    r = rules.get(kind)
    if isinstance(r, list):
        return _procedure(plan).strip().lower() in {x.strip().lower() for x in r}
    return bool(r)


async def last_seen(kind: str, horse_ids: list | None = None) -> dict:
    """Latest genuinely completed visit per horse (portal tick, completion reported in Chats, or an imported historical visit).
    Requests, postponements and cancellations never count."""
    coll, _, cat, _ = JOBS[kind]
    hq = {"$in": horse_ids} if horse_ids is not None else {"$exists": True}
    out = {}

    def put(h, d, src):
        if d and (h not in out or d > out[h]["date"]):
            out[h] = {"date": d, "source": src}
    for j in await find_all(coll, {"done": True, "horse_ids": hq}, proj={"_id": 0, "date": 1, "horse_ids": 1}, limit=20000):
        for h in j.get("horse_ids") or []:
            put(h, j["date"], "portal")
    for p in await find_all("plans", {"category": cat or "vet", "status": "reported_completed", "withdrawn": {"$ne": True}, "horse_ids": hq},
                            proj={"_id": 0, "horse_ids": 1, "completed_date": 1, "planned_date": 1}, limit=20000):
        for h in p.get("horse_ids") or []:
            put(h, p.get("completed_date") or p.get("planned_date"), "chats")
    for v in await find_all("professional_history", {"profession": kind, "horse_id": hq, "void": {"$ne": True}}, proj={"_id": 0, "horse_id": 1, "date": 1}, limit=50000):
        put(v["horse_id"], v["date"], "imported")
    return out


async def job_rows(kind: str, day: str, member: dict) -> list[dict]:
    from ledger import dailies2
    coll, group, cat, _ = JOBS[kind]
    d = await dailies2(day, {**member, "role": "vet", "_portal": True})  # the visiting vet / farrier sees every horse with their kind of work that day
    ticks = {j["row_id"]: j for j in await find_all(coll, {"date": day, "$or": [{"done": True}, {"pending": True}]})}
    rows = [r for r in d["groups"].get(group, []) if (not cat or r.get("category") == cat) and (r["state"] != "cancelled" or (ticks.get(r["row_id"]) or {}).get("done"))]
    plans = {}
    for o in await find_all("operations", {"id": {"$in": [r["op_id"] for r in rows]}}, proj={"_id": 0, "id": 1, "links": 1}, limit=2000):
        pid = next((l["id"] for l in o.get("links") or [] if l["collection"] == "plans"), None)
        if pid:
            plans[o["id"]] = await db.plans.find_one({"id": pid}, {"_id": 0, "notes": 1, "text": 1, "form": 1, "planned_date": 1, "status": 1, "result": 1, "history": 1})
    rules = await results_rules()
    seen = await last_seen(kind, sorted({h for r in rows for h in r.get("horse_ids") or []})) if kind in PROFESSIONS else {}
    out = []
    for r in rows:
        p = plans.get(r["op_id"]) or {}
        t = ticks.get(r["row_id"])
        chat = next((h for h in reversed(p.get("history") or []) if h.get("to") == "reported_completed" and h.get("source")), None)
        done = t if t and t.get("done") else ({"via": "chats", "done_by_name": chat.get("by_name"), "done_at": chat.get("at"), "result": p.get("result")}
                                               if p.get("status") == "reported_completed" and chat else None)
        out.append({"row_id": r["row_id"], "op_id": r["op_id"], "title": r["title"], "horses": r["horses"], "horse_ids": r.get("horse_ids") or [],
                    "state": r["state"], "done": done, "pending": t if t and t.get("pending") and not t.get("done") and not done else None,
                    "moved_to": r.get("moved_to"), "moved_from": r.get("moved_from"), "last_outcome": r.get("last_outcome"), "options": __import__("outcomes").options_for(r, member, day), "version": r.get("version"),
                    "procedure": _procedure(p) if kind == "vet" else None, "instructions": p.get("notes"), "requested_date": p.get("planned_date"),
                    "result_required": _needs_result(kind, p, rules), "last_seen": {h: seen.get(h) for h in r.get("horse_ids") or []} if kind in PROFESSIONS else None})
    return out


async def _mark_source(op_id: str, to: str, frm: str, member: dict, note: str, extra: dict | None = None, horse_ids: list | None = None):
    """The portal tick is the completion of the same activity: its plan / service request (and so Dailies and the horse record) move with it.
    Only the records for the ticked row's horses move: another horse of the same instruction keeps its own outcome."""
    import ledger
    op = await db.operations.find_one({"id": op_id}, {"_id": 0, "links": 1})
    for l in (op or {}).get("links") or []:
        if l["collection"] in ("plans", "service_requests"):
            hq = {"$or": [{"horse_ids": {"$in": horse_ids}}, {"horse_id": {"$in": horse_ids}}]} if horse_ids else {}
            r = await db[l["collection"]].update_one({"id": l["id"], "status": frm, "withdrawn": {"$ne": True}, **hq},
                                                     {"$set": {"status": to, "updated_at": now_iso(), **(extra or {})}, "$inc": {"version": 1},
                                                      "$push": {"history": {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "from": frm, "to": to, "note": note}}})
            # re-sync when already moved too: an interrupted earlier attempt may have changed the source without its operation
            if r.modified_count or await db[l["collection"]].find_one({"id": l["id"], "status": to, **hq}, {"_id": 1}):
                await ledger.sync(member["user_id"], l["collection"], await db[l["collection"]].find_one({"id": l["id"]}, {"_id": 0}))


async def _day_view(kind: str, date: str, member: dict):
    day = _day(date)
    rows = await job_rows(kind, day, member)
    return {"date": day, "today": today_local(), "rows": rows, "done": sum(1 for r in rows if r["done"]), "pending": sum(1 for r in rows if r["pending"])}


@router.get("/portal/vet")
async def vet_day(date: str = "", member: dict = Depends(require_perm("portal.vet"))):
    return await _day_view("vet", date, member)


@router.get("/portal/farrier")
async def farrier_day(date: str = "", member: dict = Depends(require_perm("portal.farrier"))):
    return await _day_view("farrier", date, member)


@router.get("/portal/clipping")
async def clipping_day(date: str = "", member: dict = Depends(require_perm("portal.clipping"))):
    return await _day_view("clipping", date, member)


class VetDoneIn(BaseModel):
    date: str
    row_id: str
    done: bool = True
    stage: str = "done"  # done | pending (performed / sample taken, result to follow)
    result: Optional[str] = None
    notes: Optional[str] = None


def _pending(member: dict) -> dict:
    """Written in the same update as the tick: the follow-on writes still owed. Cleared only after they all succeed."""
    return {"effects": uid(), "effects_at": now_iso(), "effects_by": member["user_id"], "effects_by_name": member.get("name")}


async def _tick_effects(kind: str, j: dict):
    """Idempotent follow-on of a tick (horse history event + source activity + its operation). Safe to repeat after an interruption."""
    coll, _, _, word = JOBS[kind]
    actor = {"user_id": j["effects_by"], "name": j.get("effects_by_name")}
    ref = {"collection": coll, "id": j["row_id"]}
    if j.get("done"):
        res = f" — result: {j['result']}" if j.get("result") else ""
        nts = f" — notes: {j['notes']}" if j.get("notes") else ""
        await record_event(actor["user_id"], f"{kind}.done", j.get("horse_ids") or [], j["done_at"], f"{word} work done: {j['title']} — {j.get('done_by_name')}{res}{nts}",
                           ref=ref, idem_key=f"{coll}|{j['date']}|{j['row_id']}|{j['effects']}", data={k: j.get(k) for k in ("result", "notes") if j.get(k)})
        await _mark_source(j["op_id"], "reported_completed", "planned", actor, f"Ticked done in the {word} portal{res}{nts}",
                           {"completed_date": j["date"], **{f"portal_{k}": j[k] for k in ("result", "notes") if j.get(k)}, **({"result": j["result"]} if j.get("result") else {})},
                           j.get("horse_ids"))
    elif j.get("pending"):
        await record_event(actor["user_id"], f"{kind}.results_pending", j.get("horse_ids") or [], j["pending_at"],
                           f"{word}: {j['title']} performed — results pending ({j.get('pending_by_name')})" + (f" — notes: {j['notes']}" if j.get("notes") else ""),
                           ref=ref, status="observed", idem_key=f"{coll}|{j['date']}|{j['row_id']}|{j['effects']}")
    else:
        await record_event(actor["user_id"], f"{kind}.undone", j.get("horse_ids") or [], j["undone_at"], f"{word} work un-ticked (not done): {j['title']} — {j.get('undone_by_name')}",
                           ref=ref, status="observed", idem_key=f"{coll}|{j['date']}|{j['row_id']}|{j['effects']}")
        await _mark_source(j["op_id"], "planned", "reported_completed", actor, f"{word} tick removed", None, j.get("horse_ids"))
    await db[coll].update_one({"date": j["date"], "row_id": j["row_id"], "effects": j["effects"]}, {"$unset": {"effects": "", "effects_at": ""}})


async def pending_from_chat(kind: str, plan_id: str, member: dict, notes: str | None, src: dict):
    """'Result pending' sent from Chats marks the request's own portal row, exactly as the professional's Results pending tick would."""
    plan = await db.plans.find_one({"id": plan_id}, {"_id": 0, "planned_date": 1})
    op = await db.operations.find_one({"links.id": plan_id}, {"_id": 0, "id": 1})
    day = min((plan or {}).get("planned_date") or today_local(), today_local())
    row = next((r for r in await job_rows(kind, day, member) if op and r["op_id"] == op["id"]), None) if op else None
    await db.plans.update_one({"id": plan_id}, {"$push": {"history": {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "from": "planned", "to": "planned",
                                                                     "status_text": "Result pending", "source": {k: src.get(k) for k in ("message_id", "channel_id", "item_idx")}}},
                                                "$set": {"results_pending": True, "updated_at": now_iso()}})
    if row:
        await _tick(kind, VetDoneIn(date=day, row_id=row["row_id"], stage="pending", notes=notes), member)


async def _tick(kind: str, body: VetDoneIn, member: dict):
    coll, _, _, word = JOBS[kind]
    day = _day(body.date)
    if day > today_local():
        raise HTTPException(422, "Work can only be ticked on or after its day")
    if not body.done:  # untick: kept as a record, just no longer done; the horse record says so too
        from pymongo import ReturnDocument
        j = await db[coll].find_one_and_update({"date": day, "row_id": body.row_id, "done": True},
                                               {"$set": {"done": False, "undone_by": member["user_id"], "undone_by_name": member.get("name"), "undone_at": now_iso(), **_pending(member)}},
                                               projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not j:
            j = await db[coll].find_one({"date": day, "row_id": body.row_id}, {"_id": 0})
            if not j:
                raise HTTPException(404, "That job was not ticked")
            if j.get("effects"):  # a repeat after an interrupted untick finishes it
                await _tick_effects(kind, j)
            return {"ok": True, "repeat": True}
        await _tick_effects(kind, j)
        return {"ok": True}
    row = next((r for r in await job_rows(kind, day, member) if r["row_id"] == body.row_id), None)
    if not row:
        raise HTTPException(404, "That job is not on this day's list")
    if row["done"]:
        if row["done"].get("effects"):  # the earlier tick was saved but its follow-on was interrupted: repair, don't just say yes
            await _tick_effects(kind, row["done"])
        if row["done"].get("via") == "chats":
            raise HTTPException(409, "Already completed in Chats")
        await _clash(kind, row, row["done"], body, member)
        return {"ok": True, "repeat": True}
    if row["state"] == "cancelled":
        raise HTTPException(409, "This request was cancelled")
    if row.get("moved_to"):
        raise HTTPException(409, f"This work was moved to {row['moved_to'].get('to_date')} — tick it on that day")
    if body.stage not in ("done", "pending") or len(body.result or "") > 2000 or len(body.notes or "") > 2000:
        raise HTTPException(422, "Invalid completion")
    result, notes = (body.result or "").strip() or None, (body.notes or "").strip() or None
    from pymongo.errors import DuplicateKeyError
    if body.stage == "pending":
        if row["pending"]:
            if row["pending"].get("effects"):
                await _tick_effects(kind, row["pending"])
            return {"ok": True, "repeat": True}
        doc = {"date": day, "row_id": body.row_id, "op_id": row["op_id"], "title": row["title"], "horses": row["horses"], "horse_ids": row["horse_ids"],
               "done": False, "pending": True, "pending_by": member["user_id"], "pending_by_name": member.get("name"), "pending_at": now_iso(), "notes": notes, **_pending(member)}
        try:
            r = await db[coll].update_one({"date": day, "row_id": body.row_id, "done": {"$ne": True}, "pending": {"$ne": True}}, {"$set": doc}, upsert=True)
        except DuplicateKeyError:
            return {"ok": True, "repeat": True}
        if r.modified_count or r.upserted_id:
            await _tick_effects(kind, doc)
        return {"ok": True, "pending": True}
    if row["result_required"] and (not result or result.lower() in ("result pending", "pending", "tbc", "to follow")):
        raise HTTPException(422, f"A result is required for {row.get('procedure') or row['title']} before it can be completed (use Results pending if it is not back yet)")
    doc = {"date": day, "row_id": body.row_id, "op_id": row["op_id"], "title": row["title"], "horses": row["horses"], "horse_ids": row["horse_ids"],
           "done": True, "pending": False, "result": result, "notes": notes if notes else (row["pending"] or {}).get("notes"),
           "done_by": member["user_id"], "done_by_name": member.get("name"), "done_at": now_iso(), **_pending(member)}
    try:  # only one tick wins when two phones tick at the same moment (unique date + row)
        r = await db[coll].update_one({"date": day, "row_id": body.row_id, "done": {"$ne": True}}, {"$set": doc}, upsert=True)
    except DuplicateKeyError:
        r = None
    if not (r and (r.modified_count or r.upserted_id)):
        await _clash(kind, row, await db[coll].find_one({"date": day, "row_id": body.row_id}, {"_id": 0}) or {}, body, member)
        return {"ok": True, "repeat": True}
    await _tick_effects(kind, doc)
    if await db.operations.find_one({"id": row["op_id"], "withdrawn": True}, {"_id": 1}):
        # the instruction was deleted while this was being saved: the professional's findings are kept and shown on the horse, never lost
        await db[coll].update_one({"date": day, "row_id": body.row_id}, {"$set": {"instruction_withdrawn": True}})
        await record_event(member["user_id"], f"{kind}.findings_kept", row["horse_ids"], now_iso(),
                           f"{row['title']}: {word} by {member.get('name')} after the instruction was withdrawn" + (f" — result: {result}" if result else "") + (f" — notes: {notes}" if notes else ""),
                           ref={"collection": coll, "id": f"{day}|{body.row_id}"}, status="observed", idem_key=f"kept|{coll}|{day}|{body.row_id}")
        raise HTTPException(409, "This instruction was withdrawn while you were saving — your findings were kept on the horse's record")
    return {"ok": True}


async def _clash(kind: str, row: dict, existing: dict, body, member: dict):
    """A second, different result for work already completed is refused and kept on the horse record, never silently dropped."""
    new = (body.result or "").strip()
    if not new or new == (existing.get("result") or "").strip():
        return
    await record_event(member["user_id"], f"{kind}.result_conflict", row["horse_ids"], now_iso(),
                       f"{row['title']}: a different result from {member.get('name')} was not applied — {new[:500]}",
                       ref={"collection": JOBS[kind][0], "id": f"{row.get('row_id')}"}, status="observed", idem_key=f"clash|{kind}|{row.get('row_id')}|{member['user_id']}|{new[:80]}")
    raise HTTPException(409, f"Already completed by {existing.get('done_by_name') or 'someone else'}" + (f" with result: {existing['result'][:200]}" if existing.get("result") else "")
                        + " — your text was kept on the horse's record; untick to correct")


async def recover_effects(stale_s: int = 60) -> int:
    """Finishes any tick whose follow-on writes were interrupted (process stopped, connection lost) and never repeated."""
    from datetime import timedelta
    from core import now_dt
    cut, n = (now_dt() - timedelta(seconds=stale_s)).isoformat(), 0
    for kind, (coll, *_r) in JOBS.items():
        for j in await find_all(coll, {"effects": {"$exists": True}, "effects_at": {"$lt": cut}}, limit=500):
            await _tick_effects(kind, j)
            n += 1
    for t in await find_all("transport_trips", {"pending.0": {"$exists": True}, "pending.at": {"$lt": cut}}, limit=500):
        for p in t["pending"]:
            await _travel_effects(t["id"], p)
            n += 1
    return n


@router.post("/portal/vet/done")
async def vet_done(body: VetDoneIn, member: dict = Depends(require_perm("portal.vet"))):
    return await _tick("vet", body, member)


@router.post("/portal/farrier/done")
async def farrier_done(body: VetDoneIn, member: dict = Depends(require_perm("portal.farrier"))):
    return await _tick("farrier", body, member)


@router.post("/portal/clipping/done")
async def clipping_done(body: VetDoneIn, member: dict = Depends(require_perm("portal.clipping"))):
    return await _tick("clipping", body, member)


@router.get("/portal/vet/treatments")
async def vet_treatments(date: str = "", member: dict = Depends(require_perm("portal.vet"))):
    """Read-only: the same daily treatment lists as the main Dailies, from the same courses and administrations. No confirm / amend here."""
    import meds
    m = await meds.meds_day(_day(date), {**member, "role": "vet"})
    for s in m["sections"]:  # view only: the visiting vet cannot confirm, correct or change a course from here
        for r in s["rows"]:
            r["can_confirm"] = r["can_correct"] = False
    m["can_manage"] = False
    for c in m.get("clarify") or []:
        c["can_clarify"] = False
    return {"date": _day(date), "today": today_local(), "read_only": True, "meds": m}


@router.get("/portal/horses")
async def portal_horses(member: dict = Depends(require_perm("portal.transport"))):
    """Names only, for choosing horses on a driver's custom trip."""
    return await find_all("horses", {"status": {"$nin": ["departed", "left", "archived"]}}, proj={"_id": 0, "id": 1, "name": 1}, sort=[("name", 1)], limit=2000)


@router.get("/admin/portal-results")
async def get_results_rules(member: dict = Depends(require_perm("system.admin"))):
    return await results_rules()


@router.put("/admin/portal-results")
async def put_results_rules(body: dict, member: dict = Depends(require_perm("system.admin"))):
    """Provisional and configurable: {"vet": [procedures needing a result], "chiropractor": bool, "physio": bool}."""
    clean = {}
    for k, v in body.items():
        if k not in JOBS or not (isinstance(v, bool) or (isinstance(v, list) and all(isinstance(x, str) and len(x) < 60 for x in v))):
            raise HTTPException(422, "Invalid rule")
        clean[k] = v
    await set_config("portal_results_required", {**(await get_config("portal_results_required", {}) or {}), **clean}, member["user_id"])
    return await results_rules()


@router.get("/visits/last-seen")
async def visits_last_seen(profession: str, member: dict = Depends(require_perm("horses.read_all"))):
    if profession not in PROFESSIONS:
        raise HTTPException(404, "Unknown profession")
    return await last_seen(profession)


# ---------------- Transport portal ----------------
def _trip_id(day: str, course: str, journey: int = 1) -> str:
    return f"{day}|{course}" if journey == 1 else f"{day}|{course}|{journey}"


async def trips(day: str) -> list[dict]:
    """Going Racing messages for the day: one trip per racecourse, or per separate lorry when the driver splits the horses, with what the driver ticked."""
    ents = await find_all("structured_entries", {"type": "going_racing", "values.race_date": day, "withdrawn": {"$in": [True, False, None]}}, sort=[("reported_at", 1)], limit=500)
    state = {t["id"]: t for t in await find_all("transport_trips", {"date": day})}
    lorry = {(j["racecourse"], j["horse_id"]): j["journey"] for j in await find_all("transport_journeys", {"date": day})}  # pinned: a horse stays on the journey it was recorded on
    plan, drivers = {}, {}  # the planned driver per horse (latest instruction wins); each planned driver at a course keeps one permanent journey number
    for e in ents:
        if not e.get("withdrawn"):
            plan[(e["values"]["racecourse"], e["horse_id"])] = e["values"].get("driver")
    for (c, _h), dv in plan.items():
        if dv:
            drivers.setdefault(c, [])
            if dv["id"] not in drivers[c]:
                drivers[c].append(dv["id"])
    slot = await _slots(day, {c: [d for d in ds] for c, ds in drivers.items()}, lorry, state)
    kms = {c["name"]: c["km"] for c in await courses()}
    out = {}
    for e in ents:
        c = e["values"]["racecourse"]
        dv = plan.get((c, e["horse_id"]))
        n = lorry.get((c, e["horse_id"]))
        if not n:  # the driver's journey here (unassigned horses: journey 1); once completed or cancelled, newly planned horses start the next journey
            k = dv["id"] if dv else "-"
            n = slot[(c, k)] if dv else 1
            while (st0 := state.get(_trip_id(day, c, n), {})).get("completed") or st0.get("cancelled"):
                k = f"{k.split('#')[0]}#{int(k.split('#')[1]) + 1 if '#' in k else 2}"
                if (c, k) not in slot:
                    slot = await _slots(day, {c: [k]}, lorry, state, slot)
                n = slot[(c, k)]
        by_n = {(cc, m): d.split("#")[0] for (cc, d), m in slot.items() if not d.startswith("-")}
        tid = _trip_id(day, c, n)
        st = state.get(tid, {})
        ticked = (st.get("horses") or {}).get(e["horse_id"], {}).get("went") is not None
        if e.get("withdrawn") and not ticked:
            continue  # a withdrawn plan drops off; a journey the driver already confirmed stays (marked for review)
        snap = _km(st.get("km_one_way"), st.get("miles_one_way"))  # the distance at the time of travel, so later changes don't rewrite old days
        t = out.setdefault(tid, {"id": tid, "date": day, "racecourse": c, "journey": n, "km_one_way": snap if snap is not None else kms.get(c), "horses": {}, "staff": {}, "notes": [], "messages": []})
        if e.get("message_id") and e["message_id"] not in t["messages"]:  # the original instructions, unchanged
            t["messages"].append(e["message_id"])
        v = e["values"]  # the verified HRI off-time and reserve number as posted, so the Driver Portal shows the race time under the horse
        t["horses"].setdefault(e["horse_id"], {"id": e["horse_id"], "name": e["horse_name"], **({"source_withdrawn": True} if e.get("withdrawn") else {}),
                                               **({"off_time": v["off_time"]} if v.get("off_time") else {}), **({"reserve": v["reserve"]} if v.get("reserve") else {})})
        if not t.get("planned_driver") and (c, n) in by_n:
            p = next((x for x in plan.values() if x and x["id"] == by_n[(c, n)]), None)
            if p:
                t["planned_driver"] = p
        for s in e["values"].get("staff") or []:
            t["staff"].setdefault(s["id"], {"id": s["id"], "name": s["name"]})
        if e["values"].get("note") and e["values"]["note"] not in t["notes"]:  # a trip note on every horse shows once
            t["notes"].append(e["values"]["note"])
    res = []
    import hri_results
    ran = await hri_results.ran_on(day)
    custom = [t for t in state.values() if t.get("kind") == "custom" and not t.get("withdrawn")]
    hn = await horses_by_id({h for t in custom for h in (t.get("horse_ids") or []) + (t.get("horses_added") or [])})
    un = {s["user_id"]: {"name": s["name"]} for s in await racing_staff_list()} if custom else {}
    for t in custom:  # a driver's own non-racing journey: same trip record, same ticks, same Dailies / Accounts path
        out[t["id"]] = {"id": t["id"], "date": day, "racecourse": t["destination"], "destination": t["destination"], "kind": "custom", "journey": 1, "km_one_way": None,
                        "horses": {h: {"id": h, "name": hn.get(h, {}).get("name", "?")} for h in [*(t.get("horse_ids") or []), *(t.get("horses_added") or [])] if h not in (t.get("horses_removed") or [])},
                        "staff": {s: {"id": s, "name": un.get(s, {}).get("name", "?")} for s in t.get("staff_ids") or []},
                        "notes": [t["notes"]] if t.get("notes") else [], "completed": t.get("completed"), "created_by_name": t.get("created_by_name"), "rev_horses": t.get("rev_horses")}
    for st in state.values():  # a completed or cancelled journey shows who and what it was then; later instructions or directory changes never alter it
        snap = st.get("snapshot")
        if snap and (st.get("completed") or st.get("cancelled")) and not st.get("withdrawn"):
            base = out.get(st["id"]) or {"id": st["id"], "date": day, "racecourse": st.get("racecourse"), "journey": snap.get("journey", 1)}
            rc = base["racecourse"]
            out[st["id"]] = {**base, **{k: snap[k] for k in ("km_one_way", "notes", "messages") if k in snap},
                              "horses": {h["id"]: {**{k: v for k, v in h.items() if k != "source_withdrawn"},  # the review flag follows the instructions as they stand now
                                                   **({"source_withdrawn": True} if base.get("kind") != "custom" and (rc, h["id"]) not in plan else {})} for h in snap["horses"]},
                              "staff": {s["id"]: dict(s) for s in snap["staff"]}}
            if base.get("kind") == "custom":  # an office correction of the trip's horses still applies
                for h in st.get("horses_removed") or []:
                    out[st["id"]]["horses"].pop(h, None)
                for h in st.get("horses_added") or []:
                    out[st["id"]]["horses"].setdefault(h, {"id": h, "name": (st.get("names") or {}).get(h) or hn.get(h, {}).get("name", "?")})
    for t in out.values():
        st = state.get(t["id"], {})
        for sid in st.get("staff_removed") or []:  # the driver's staff changes on this journey (the planned list in the instruction is kept)
            t["staff"].pop(sid, None)
        if st.get("staff_added"):
            nm = {s["user_id"]: s["name"] for s in await racing_staff_list()}
            for sid in st["staff_added"]:  # the name as it was when added, so a later directory rename never rewrites the record
                t["staff"].setdefault(sid, {"id": sid, "name": (st.get("names") or {}).get(sid) or nm.get(sid, "?"), "added": True})
        hs = [{**h, **(st.get("horses") or {}).get(h["id"], {}), "hri": ran(t["racecourse"], h["name"])} for h in t["horses"].values()]
        sf = [{**s, **(st.get("staff") or {}).get(s["id"], {})} for s in t["staff"].values()]
        m = t["km_one_way"]
        res.append({**t, "kind": t.get("kind", "racing"), "horses": hs, "staff": sf, "km_return": round(m * 2, 1) if m else None, "driver": st.get("driver_name"), "updated_at": st.get("updated_at"),
                    "driver_km": _driver_km(st), "driver_id": st.get("driver_id"),
                    "assigned_driver": st.get("assigned_driver") or (st.get("snapshot") or {}).get("assigned_driver") if st.get("cancelled") else st.get("assigned_driver") or (None if st.get("completed") else t.get("planned_driver")),
                    "completed": st.get("completed"), "cancelled": st.get("cancelled"), "history": st.get("history") or [], "driver_note": st.get("driver_note"),
                    "notes": [*t["notes"], *([st["driver_note"]] if st.get("driver_note") else [])]})
        if (st.get("completed") or st.get("cancelled")) and not st.get("snapshot"):  # journeys closed before snapshots existed: fixed from now on
            await db.transport_trips.update_one({"id": t["id"], "snapshot": None}, {"$set": {"snapshot": _snapshot(res[-1])}})
    return sorted(res, key=lambda t: (t.get("kind") == "custom", t["racecourse"], t["journey"]))


def _snapshot(t: dict) -> dict:
    """Who and what the journey was when it was completed or cancelled (the recorded ticks, weights and km stay on the record itself)."""
    return {"at": now_iso(), "journey": t.get("journey", 1), "km_one_way": t.get("km_one_way"), "messages": t.get("messages") or [], "assigned_driver": t.get("assigned_driver"),
            "notes": [n for n in t.get("notes") or [] if n != t.get("driver_note")],
            "horses": [{k: h[k] for k in ("id", "name", "source_withdrawn", "off_time", "reserve") if k in h} for h in t["horses"]],
            "staff": [{k: s[k] for k in ("id", "name", "added") if k in s} for s in t["staff"]]}


async def _slots(day: str, drivers: dict, lorry: dict, state: dict, have: dict | None = None) -> dict:
    """Each planned driver's journey number at a racecourse, kept once given: later instructions, driver order or
    reassignment never renumber a journey (its trip ID is permanent)."""
    from pymongo.errors import DuplicateKeyError
    if have is None:
        have = {(s["racecourse"], s["driver_id"]): s["journey"] for s in await find_all("transport_slots", {"date": day})}
    for c, ds in drivers.items():
        for d in ds:
            while (c, d) not in have:
                used = {n for (cc, _), n in have.items() if cc == c} | {n for (cc, _), n in lorry.items() if cc == c} \
                    | {int(i.rsplit("|", 1)[1]) for i in state if i.startswith(f"{day}|{c}|") and i.rsplit("|", 1)[1].isdigit()}
                n = min(k for k in range(2, 100) if k not in used)
                try:
                    await db.transport_slots.insert_one({"date": day, "racecourse": c, "driver_id": d, "journey": n, "at": now_iso()})
                    have[(c, d)] = n
                except DuplicateKeyError:  # given at the same moment by another request: use theirs
                    have = {(s["racecourse"], s["driver_id"]): s["journey"] for s in await find_all("transport_slots", {"date": day})}
    return have


async def _pin(t: dict, horse_ids):
    """A horse recorded on a journey stays on it, whatever later instructions say (only an authorised correction changes it)."""
    if t.get("kind") == "custom":
        return
    for h in horse_ids:
        await db.transport_journeys.update_one({"date": t["date"], "racecourse": t["racecourse"], "horse_id": h},
                                               {"$setOnInsert": {"journey": t["journey"], "at": now_iso(), "pinned": True}}, upsert=True)


class JourneyIn(BaseModel):
    date: str
    racecourse: str
    horse_id: str
    journey: int


@router.post("/portal/transport/journey")
async def set_journey(body: JourneyIn, member: dict = Depends(require_perm("portal.transport"))):
    """Retired with the numbered lorries: journeys now follow who is assigned and who records each horse. Historical lorry placements are kept."""
    raise HTTPException(410, "Lorry numbers are no longer used — each driver records the horses they carried")



# ---------------- journey amendments: the office plans, the driver records what happened, Accounts follows confirmed travel ----------------
OFFICE = {"admin", "trainer", "racing_office"}
RACING_CONFIRM_FROM = "2026-12-25"  # racing journeys from this day count in Accounts once the driver confirms the trip; earlier ones counted on ticks


def _is_office(member: dict) -> bool:
    return bool({member.get("role"), *(member.get("extra_roles") or [])} & OFFICE)


def _guard(t: dict, member: dict, ticks: bool = False) -> bool:
    """Who may change this journey now. Returns True when the change is an office correction of a completed journey."""
    if t.get("cancelled"):
        raise HTTPException(409, "This journey was cancelled")
    if member.get("journey_only") and not _mine(t, member):
        raise HTTPException(403, "This journey isn't assigned to you")
    if _is_office(member):
        return bool(t.get("completed"))
    if t.get("completed"):
        raise HTTPException(409, "This journey is already completed — the racing office can correct it")
    a = t.get("assigned_driver")
    if a and a["id"] != member["user_id"]:
        raise HTTPException(403, f"This journey is assigned to {a['name']}")
    if (not ticks or t.get("kind") == "custom") and t.get("driver_id") and t["driver_id"] != member["user_id"]:
        raise HTTPException(403, f"This journey is being recorded by {t.get('driver') or 'another driver'}")
    return False


def _ann(t: dict, member: dict) -> dict:
    try:
        _guard(t, member, ticks=True)
        ok = True
    except HTTPException:
        ok = False
    return {**t, "can_edit": ok, "office": _is_office(member)}


async def _out(day: str, member: dict) -> dict:
    return {"date": day, "today": today_local(), "trips": [_ann(t, member) for t in await trips(day) if not member.get("journey_only") or _mine(t, member)]}


async def _one(day: str, trip_id: str, member: dict) -> dict:
    t = next(x for x in await trips(day) if x["id"] == trip_id)
    if member.get("journey_only") and not _mine(t, member):
        raise HTTPException(403, "This journey isn't assigned to you")
    return _ann(t, member)


async def _trip(day: str, trip_id: str) -> dict:
    t = next((x for x in await trips(day) if x["id"] == trip_id), None)
    if not t:
        raise HTTPException(404, "Journey not found — it may have moved or been changed, refresh")
    return t


def _hist(member: dict, action: str, detail: str, correction: bool = False) -> dict:
    return {"at": now_iso(), "by": member.get("name"), "by_id": member["user_id"], "action": action, "detail": detail, **({"correction": True} if correction else {})}


def _once(fn):
    """Atomic idempotency for Driver Portal changes. The first request with an operation ID claims it (unique index); repeats,
    parallel copies and offline replays wait for it and return the current journey without applying it again. An ID reused for a
    different user, journey, operation or payload is refused. A claim left by an interrupted request is taken over after 20 s."""
    import asyncio
    import hashlib
    import json
    from pymongo.errors import DuplicateKeyError

    @functools.wraps(fn)
    async def run(body, member):
        cid = (body.client_id or "")[:80]
        if not cid:
            return await fn(body, member)
        fp = hashlib.sha256(json.dumps(body.model_dump(exclude={"client_id"}), sort_keys=True, default=str).encode()).hexdigest()
        me = {"by": member["user_id"], "op": fn.__name__, "trip_id": getattr(body, "trip_id", None), "fp": fp}
        lease = now_iso()
        try:
            await db.transport_ops.insert_one({"client_id": cid, **me, "status": "running", "lease": lease, "at": lease})
        except DuplicateKeyError:
            for _ in range(120):
                d = await db.transport_ops.find_one({"client_id": cid}, {"_id": 0}) or {}
                if any(d.get(k) != v for k, v in me.items() if k in d):
                    raise HTTPException(409, "This change ID was already used for a different change")
                if d.get("status", "done") == "done":
                    return await _out(_day(body.date), member)
                if d["status"] == "released" and await db.transport_ops.find_one_and_update({"client_id": cid, "status": "released"}, {"$set": {"status": "running", "lease": now_iso()}}):
                    break  # the first attempt failed without applying anything: this copy applies it
                stale = (datetime.now(timezone.utc) - datetime.fromisoformat(d["lease"])).total_seconds() > 20
                if stale and await db.transport_ops.find_one_and_update({"client_id": cid, "status": "running", "lease": d["lease"]}, {"$set": {"lease": now_iso()}}):
                    break  # the earlier request was interrupted: finish it now (each step below is safe to repeat)
                await asyncio.sleep(0.1)
            else:
                raise HTTPException(409, "This change is still being saved \u2014 try again in a moment")
        try:
            r = await fn(body, member)
        except BaseException:
            await db.transport_ops.update_one({"client_id": cid, "status": "running"}, {"$set": {"status": "released", "released_at": now_iso()}})  # not applied: the same ID may be sent again
            raise
        await db.transport_ops.update_one({"client_id": cid}, {"$set": {"status": "done", "done_at": now_iso()}})
        return r
    return run


async def _save(t: dict, op: dict, entry: dict | None = None, extra_filter: dict | None = None):
    """One update to the journey's own record (created on first change for a racing journey), with its history line."""
    op.setdefault("$set", {}).update({"date": t["date"], "updated_at": now_iso(), **({} if t.get("kind") == "custom" else {"racecourse": t["racecourse"]})})
    if t.get("kind") != "custom":
        op.setdefault("$setOnInsert", {})["km_one_way"] = t["km_one_way"]
    if entry:
        op.setdefault("$push", {})["history"] = entry
    return await db.transport_trips.update_one({"id": t["id"], **(extra_filter or {})}, op, upsert=not extra_filter)


def _open(t: dict) -> dict:
    """The journey is still in the state the change was decided on: not cancelled since, and not completed since (unless it
    already was, for an office correction)."""
    return {"cancelled": None, **({} if t.get("completed") else {"completed": None})}


class StaffEditIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    trip_id: str
    action: str  # add | remove
    staff_id: str


@router.post("/portal/transport/staff")
@_once
async def edit_trip_staff(body: StaffEditIn, member: dict = Depends(transport_member)):
    """The driver changes who travels (e.g. a sick groom replaced) on the same journey, before it is completed; every change is kept."""
    day = _day(body.date)
    t = await _trip(day, body.trip_id)
    if body.action not in ("add", "remove"):
        raise HTTPException(422, "Unknown change")
    fix = _guard(t, member)
    on = {s["id"] for s in t["staff"]}
    if body.action == "add":
        if body.staff_id in on:
            raise HTTPException(409, "Already on this journey")
        name = (await staff_named([body.staff_id]))[0]["name"]
        op, cond = {"$addToSet": {"staff_added": body.staff_id}, "$pull": {"staff_removed": body.staff_id}, "$set": {f"names.{body.staff_id}": name}}, {"staff_added": {"$ne": body.staff_id}}
    else:
        if body.staff_id not in on:
            raise HTTPException(404, "Not on this journey")
        name = next(s["name"] for s in t["staff"] if s["id"] == body.staff_id)
        op, cond = {"$addToSet": {"staff_removed": body.staff_id}, "$pull": {"staff_added": body.staff_id}, "$unset": {f"staff.{body.staff_id}": ""}}, {"staff_removed": {"$ne": body.staff_id}}
    await _save(t, {})
    r = await _save(t, op, {**_hist(member, f"staff_{body.action}", f"{'Added' if body.action == 'add' else 'Removed'} {name} (staff)", fix), "id": body.staff_id, "name": name},
                    {**cond, **_open(t)})
    if not r.modified_count:  # someone made the same change at the same moment (or the journey changed): nothing applied twice
        raise HTTPException(409, f"{name} was just {'added' if body.action == 'add' else 'removed'} by someone else — showing the current journey")
    return await _one(day, t["id"], member)


class HorseEditIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    trip_id: str
    action: str  # add | remove
    horse_id: str


@router.post("/portal/transport/horse")
@_once
async def edit_trip_horse(body: HorseEditIn, member: dict = Depends(transport_member)):
    """A custom trip's horses can change before it is confirmed (or be corrected by the office). Racing runners come from the
    declarations and Going Racing: a runner that stayed home is ticked Didn't go, never removed."""
    day = _day(body.date)
    t = await _trip(day, body.trip_id)
    if t.get("kind") != "custom":
        raise HTTPException(422, "Racing runners come from Going Racing — tick Didn't go for a horse that stayed home")
    if body.action not in ("add", "remove"):
        raise HTTPException(422, "Unknown change")
    fix = _guard(t, member)
    on = {h["id"] for h in t["horses"]}
    if body.action == "add":
        if body.horse_id in on:
            raise HTTPException(409, "Already on this journey")
        hs = await horses_by_id({body.horse_id})
        if not hs:
            raise HTTPException(422, "Unknown horse")
        await require_active([body.horse_id])
        name = hs[body.horse_id]["name"]
        op, cond = {"$pull": {"horses_removed": body.horse_id}, "$addToSet": {"horses_added": body.horse_id}, "$set": {f"names.{body.horse_id}": name}}, {"horses_added": {"$ne": body.horse_id}}
    else:
        if body.horse_id not in on:
            raise HTTPException(404, "Not on this journey")
        if len(on) == 1:
            raise HTTPException(409, "A trip needs at least one horse — cancel the trip instead")
        name = next(h["name"] for h in t["horses"] if h["id"] == body.horse_id)
        op, cond = {"$addToSet": {"horses_removed": body.horse_id}, "$pull": {"horses_added": body.horse_id}, "$unset": {f"horses.{body.horse_id}": ""}}, \
            {"horses_removed": {"$ne": body.horse_id}, "rev_horses": t.get("rev_horses")}  # two removals at once cannot empty the trip
    op.setdefault("$inc", {})["rev_horses"] = 1
    r = await _save(t, op, {**_hist(member, f"horse_{body.action}", f"{'Added' if body.action == 'add' else 'Removed'} {name}", fix), "id": body.horse_id}, {**cond, **_open(t)})
    if not r.modified_count:
        raise HTTPException(409, "The horses on this trip were just changed by someone else — showing the current trip")
    if fix or body.action == "remove":
        await record_event(member["user_id"], "transport.amended", [body.horse_id], now_iso(),
                           f"{'Added to' if body.action == 'add' else 'Removed from'} the trip to {t['racecourse']} on {day}{' (correction)' if fix else ''} — {member.get('name')}",
                           ref={"collection": "transport_trips", "id": t["id"]}, status="observed")
    return await _one(day, t["id"], member)


class TripTextIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    trip_id: str
    text: str = ""


@router.post("/portal/transport/note")
@_once
async def trip_note(body: TripTextIn, member: dict = Depends(transport_member)):
    """The driver's own note on the journey, kept beside (never replacing) the note in the Going Racing instruction."""
    day = _day(body.date)
    t = await _trip(day, body.trip_id)
    fix = _guard(t, member)
    text = " ".join(body.text.split())[:500]
    if text == (t.get("driver_note") or ""):
        return await _one(day, t["id"], member)
    await _save(t, {"$set": {"driver_note": text or None}}, _hist(member, "note", f"Note: {text}" if text else "Note cleared", fix), {"driver_note": {"$ne": text or None}, **_open(t)})
    return await _one(day, t["id"], member)


@router.post("/portal/transport/destination")
@_once
async def trip_destination(body: TripTextIn, member: dict = Depends(transport_member)):
    day = _day(body.date)
    t = await _trip(day, body.trip_id)
    if t.get("kind") != "custom":
        raise HTTPException(422, "A racing journey's racecourse comes from Going Racing")
    fix = _guard(t, member)
    dest = " ".join(body.text.split())[:120]
    if not dest:
        raise HTTPException(422, "Enter the destination")
    if dest != t["destination"]:
        await _save(t, {"$set": {"destination": dest, "racecourse": dest}}, _hist(member, "destination", f"Destination changed from {t['destination']} to {dest}", fix), {"destination": {"$ne": dest}, **_open(t)})
    return await _one(day, t["id"], member)


class JourneyActionIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    trip_id: str
    action: str  # complete | cancel | reinstate | reschedule | reassign
    reason: Optional[str] = None
    new_date: Optional[str] = None
    driver_id: Optional[str] = None


async def _complete(day: str, t: dict, member: dict):
    c = t.get("completed")
    if c and c.get("by_id") == member["user_id"]:
        return  # the same confirmation sent twice (no signal, double tap)
    _guard(t, member)
    if c:
        raise HTTPException(409, f"Already completed by {c.get('by')}")
    if day > today_local():
        raise HTTPException(422, "A trip can only be completed on or after its date")
    went = [h for h in t["horses"] if h.get("went")]
    if not went:
        raise HTTPException(409, "Tick at least one horse that travelled before completing the trip")
    left = [h["name"] for h in t["horses"] if h.get("went") is None] + [s["name"] for s in t["staff"] if s.get("went") is None]
    if left:  # nobody is taken as having stayed home just because they were not ticked
        raise HTTPException(409, f"Mark travelled or didn't go first: {', '.join(left)}")
    await _save(t, {})
    done = {"by": member.get("name"), "by_id": member["user_id"], "at": now_iso()}
    a = t.get("assigned_driver") or ({"id": t["driver_id"], "name": t.get("driver")} if t.get("driver_id") else None)
    r = await _save(t, {"$set": {"completed": done, "snapshot": _snapshot(t), **({"assigned_driver": a} if a else {})}}, _hist(member, "complete", "Trip completed"), {"completed": None, "cancelled": None})
    if not r.modified_count:
        now = await db.transport_trips.find_one({"id": t["id"]}, {"_id": 0, "completed": 1, "cancelled": 1}) or {}
        if (now.get("completed") or {}).get("by_id") == member["user_id"]:
            return
        raise HTTPException(409, "This journey was cancelled" if now.get("cancelled") else f"Already completed by {(now.get('completed') or {}).get('by')}")
    await _pin(t, [h["id"] for h in t["horses"]])  # completed travel stays on this journey whatever later instructions say
    await record_event(member["user_id"], "transport.trip_completed", [h["id"] for h in went], now_iso(), f"Trip to {t['racecourse']} completed — {member.get('name')}",
                       ref={"collection": "transport_trips", "id": t["id"]}, idem_key=f"tripdone|{t['id']}")


@router.post("/portal/transport/action")
@_once
async def journey_action(body: JourneyActionIn, member: dict = Depends(transport_member)):
    """Completing a journey (its driver), and the office's reassign, cancel, reinstate and reschedule — always on the same journey record."""
    import notify_ops
    day = _day(body.date)
    t = await _trip(day, body.trip_id)
    if body.action == "complete":
        await _complete(day, t, member)
        return await _out(day, member)
    if body.action not in ("cancel", "reinstate", "reschedule", "reassign"):
        raise HTTPException(422, "Unknown action")
    if not _is_office(member):
        raise HTTPException(403, "Only Henry, an admin or the racing office can do this")
    reason = " ".join((body.reason or "").split())[:300]
    hids = [h["id"] for h in t["horses"]]
    a = t.get("assigned_driver") or ({"id": t["driver_id"], "name": t.get("driver")} if t.get("driver_id") else None)
    if body.action == "cancel":
        if t.get("cancelled"):
            return await _out(day, member)
        if t.get("completed"):
            raise HTTPException(409, "This journey is completed — correct it instead")
        if not reason:
            raise HTTPException(422, "Give a reason for cancelling")
        await _save(t, {})
        r = await _save(t, {"$set": {"cancelled": {"by": member.get("name"), "by_id": member["user_id"], "at": now_iso(), "reason": reason}, "snapshot": _snapshot(t)}}, _hist(member, "cancel", f"Cancelled — {reason}"),
                        {"completed": None, "cancelled": None})
        if not r.modified_count:  # completed or cancelled by someone else a moment ago
            now = await db.transport_trips.find_one({"id": t["id"]}, {"_id": 0, "completed": 1}) or {}
            if now.get("completed"):
                raise HTTPException(409, "This journey was just completed — correct it instead")
            return await _out(day, member)
        await _pin(t, hids)
        await record_event(member["user_id"], "transport.cancelled", hids, now_iso(), f"Trip to {t['racecourse']} on {day} cancelled — {reason} ({member.get('name')})",
                           ref={"collection": "transport_trips", "id": t["id"]}, status="observed", idem_key=f"tripcancel|{t['id']}|{len(t['history'])}")
        await notify_ops.trip_changed(t, f"cancelled — {reason}", {a["id"]} if a else None, member, f"cancel:{len(t['history'])}")
    elif body.action == "reinstate":
        if not t.get("cancelled"):
            raise HTTPException(409, "This journey is not cancelled")
        r = await db.transport_trips.update_one({"id": t["id"], "cancelled": {"$ne": None}}, {"$unset": {"cancelled": "", "snapshot": ""}, "$set": {"updated_at": now_iso()},
                                                                                         "$push": {"history": _hist(member, "reinstate", "Reinstated" + (f" — {reason}" if reason else ""))}})
        if not r.modified_count:
            raise HTTPException(409, "This journey was just reinstated by someone else")
    elif body.action == "reschedule":
        _guard(t, member)
        if t.get("kind") != "custom":
            raise HTTPException(422, "A racing journey follows its race date — post a new Going Racing instruction for another race")
        if t.get("completed"):
            raise HTTPException(409, "This journey is completed — correct it instead")
        nd = _day(body.new_date or "")
        if nd == day or not reason:
            raise HTTPException(422, "Choose a different date and give a reason")
        r = await db.transport_trips.update_one({"id": t["id"], "date": day, "completed": None, "cancelled": None},
                                                {"$set": {"date": nd, "updated_at": now_iso()}, "$push": {"history": _hist(member, "reschedule", f"Moved from {day} to {nd} — {reason}")}})
        if not r.modified_count:
            raise HTTPException(409, "This trip was just changed by someone else — showing the current day")
        await record_event(member["user_id"], "transport.rescheduled", hids, now_iso(), f"Trip to {t['racecourse']} moved from {day} to {nd} — {reason} ({member.get('name')})",
                           ref={"collection": "transport_trips", "id": t["id"]}, status="observed", idem_key=f"tripmove|{t['id']}|{len(t['history'])}")
        await notify_ops.trip_changed({**t, "date": nd}, f"moved to {nd} — {reason}", {a["id"]} if a else None, member, f"move:{len(t['history'])}")
    else:
        if t.get("cancelled"):
            raise HTTPException(409, "This journey was cancelled")
        d = await driver_named(body.driver_id or "")
        if a and a["id"] == d["id"]:
            return await _out(day, member)
        fix = bool(t.get("completed"))
        was = (a or {}).get("name") or "nobody"
        st = {"assigned_driver": d, **({"driver_id": d["id"], "driver_name": d["name"]} if fix else {})}
        op = {"$set": st, **({} if fix else {"$unset": {"driver_id": "", "driver_name": ""}})}
        await _save(t, {})
        r = await _save(t, op, _hist(member, "reassign", f"{'Driver corrected' if fix else 'Reassigned'} from {was} to {d['name']}" + (f" — {reason}" if reason else ""), fix),
                        {"cancelled": None, "completed": {"$ne": None} if fix else None, "assigned_driver.id": {"$ne": d["id"]}})
        if not r.modified_count:
            raise HTTPException(409, "This journey was just changed by someone else — showing the current journey")
        if not fix:
            await notify_ops.trip_changed(t, f"assigned to you (was {was})", {d["id"]}, member, f"assign:{len(t['history'])}")
    return await _out(day, member)


@router.get("/portal/transport")
async def transport_day(date: str = "", member: dict = Depends(transport_member)):
    return await _out(_day(date), member)


class TickIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    racecourse: str
    kind: str  # horse | staff
    id: str
    went: Optional[bool] = None
    weight_kg: Optional[float] = None
    trip_id: Optional[str] = None  # which lorry, when there is more than one to the same racecourse
    reason: Optional[str] = None  # why a planned horse did not travel


async def _own_journey(day: str, t: dict, body, member: dict) -> dict:
    """Each driver ticks the horses they carried: a horse ticked by a second driver at the same racecourse moves to that driver's own journey
    (its own trip id, staff, km and completion). Routine single-lorry trips never move; historical journeys are untouched."""
    if t.get("kind") == "custom" or body.kind != "horse" or (body.went is None and body.weight_kg is None) or not _is_driver(member):
        return t  # office users (trainer, racing office, admin) correct a tick in place, never start a journey
    st = await db.transport_trips.find_one({"id": t["id"]}, {"_id": 0, "driver_id": 1, "driver_name": 1}) or {}
    owner = st.get("driver_id") or (f"name:{st['driver_name']}" if st.get("driver_name") else (t.get("assigned_driver") or {}).get("id"))
    if owner in (member["user_id"], f"name:{member.get('name')}"):
        return t
    h = next(x for x in t["horses"] if x["id"] == body.id)
    if owner and (h.get("went") is not None or h.get("weight_kg") is not None):
        raise HTTPException(409, f"{h['name']} is already recorded by {st.get('driver_name') or 'another driver'} on their journey")
    same = [x for x in await trips(day) if x.get("kind") != "custom" and x["racecourse"] == t["racecourse"]]
    mine = None
    for x in same:
        if x["id"] != t["id"] and not x.get("completed") and not x.get("cancelled") and (await _owned_by(x["id"], member) or (x.get("assigned_driver") or {}).get("id") == member["user_id"]):
            mine = x
            break
    if not owner and (not mine or await db.transport_journeys.find_one({"date": day, "racecourse": t["racecourse"], "horse_id": body.id}, {"_id": 1})):
        return t  # nobody's journey yet and this driver has none here (or it was placed on this journey deliberately): tick in place
    used = {x["journey"] for x in same} | {j["journey"] for j in await find_all("transport_journeys", {"date": day, "racecourse": t["racecourse"]})} \
        | {s["journey"] for s in await find_all("transport_slots", {"date": day, "racecourse": t["racecourse"]})}
    n = mine["journey"] if mine else max(used | {1}) + 1
    await db.transport_journeys.update_one({"date": day, "racecourse": t["racecourse"], "horse_id": body.id},
                                           {"$set": {"journey": n, "by": member.get("name"), "at": now_iso(), "auto": True}}, upsert=True)
    await db.transport_trips.update_one({"id": t["id"]}, {"$unset": {f"horses.{body.id}": ""}})
    return next(x for x in await trips(day) if x["id"] == _trip_id(day, t["racecourse"], n))


def _is_driver(member: dict) -> bool:
    return "driver" in {member.get("role"), *(member.get("extra_roles") or [])} or bool(member.get("journey_only"))  # journey_only: guarded to their own journey


async def _owned_by(trip_id: str, member: dict) -> bool:
    st = await db.transport_trips.find_one({"id": trip_id}, {"_id": 0, "driver_id": 1, "driver_name": 1}) or {}
    return st.get("driver_id") == member["user_id"] or (not st.get("driver_id") and st.get("driver_name") == member.get("name"))


@router.post("/portal/transport/tick")
@_once
async def transport_tick(body: TickIn, member: dict = Depends(transport_member)):
    day = _day(body.date)
    t = next((x for x in await trips(day) if (x["id"] == body.trip_id if body.trip_id else x["racecourse"] == body.racecourse and x["journey"] == 1)), None)
    if not t or t["racecourse"] != body.racecourse or body.kind not in ("horse", "staff") or body.id not in {x["id"] for x in t["horses" if body.kind == "horse" else "staff"]}:
        raise HTTPException(404, "Not on this trip")
    if body.weight_kg is not None and (body.kind != "horse" or not 250 <= body.weight_kg <= 800):
        raise HTTPException(422, "Enter the weight in kg (250–800)")
    if day > today_local():
        raise HTTPException(422, "Tick on the day of racing")
    fix = _guard(t, member, ticks=True)
    t = await _own_journey(day, t, body, member)
    cur = next(x for x in t["horses" if body.kind == "horse" else "staff"] if x["id"] == body.id)
    sent = body.model_fields_set
    clear_w = "weight_kg" in sent and body.weight_kg is None and cur.get("weight_kg") is not None
    reason = " ".join((body.reason or "").split())[:300]
    new_reason = (reason or None) if "reason" in sent and (body.went is False or (body.went is None and cur.get("went") is False)) else cur.get("reason")
    if body.went is not None and body.went:
        new_reason = None
    if ((body.went is None or body.went == cur.get("went")) and (body.weight_kg is None or round(body.weight_kg, 1) == cur.get("weight_kg"))
            and not clear_w and new_reason == cur.get("reason")):
        return await _one(day, t["id"], member)  # nothing new (a repeat or a second tap): no second history line or event
    key = f"{'horses' if body.kind == 'horse' else 'staff'}.{body.id}"
    upd = {f"{key}.by": member.get("name"), f"{key}.at": now_iso(), "updated_at": now_iso(), "date": day, "racecourse": body.racecourse}
    st = await db.transport_trips.find_one({"id": t["id"]}, {"_id": 0, "driver_id": 1, "driver_name": 1}) or {}
    if _is_driver(member) and not fix and (await _owned_by(t["id"], member) or not (st.get("driver_id") or st.get("driver_name")) and (t.get("assigned_driver") or {}).get("id") in (None, member["user_id"])):  # the journey's driver is the one who started it (or was assigned)
        upd.update({"driver_name": member.get("name"), "driver_id": member["user_id"]})
    if body.went is not None:
        upd[f"{key}.went"] = body.went
    unset = {}
    if new_reason:
        upd[f"{key}.reason"] = new_reason
    elif cur.get("reason"):
        unset[f"{key}.reason"] = ""
    if clear_w:
        unset[f"{key}.weight_kg"] = ""
    name = cur["name"]
    entry = None
    if fix or new_reason != cur.get("reason") or clear_w:
        what = ("travelled" if body.went else "did not travel" + (f" — {new_reason}" if new_reason else "")) if body.went is not None and body.went != cur.get("went") \
            else f"weight {body.weight_kg:g} kg" if body.weight_kg is not None else "weight cleared" if clear_w \
            else f"reason: {new_reason}" if new_reason else "reason cleared"
        entry = {**_hist(member, "tick", f"{name}: {what}", fix), "id": body.id}
    if body.weight_kg is not None:
        upd[f"{key}.weight_kg"] = round(body.weight_kg, 1)  # a weight alone is not taken as proof the horse travelled (Went is ticked separately)
    op = {"$set": upd}
    if unset:
        op["$unset"] = unset
    p = None
    if body.kind == "horse" and (body.went is not None and body.went != cur.get("went") or body.weight_kg is not None or clear_w):  # owed to the horse's record, cleared only once written
        p = {"token": uid(), "at": now_iso(), "horse_id": body.id, "went": body.went if body.went != cur.get("went") else None,
             "weight_kg": round(body.weight_kg, 1) if body.weight_kg is not None else None, **({"clear_weight": True} if clear_w else {}),
             "by": member["user_id"], "by_name": member.get("name"), "date": day, "racecourse": t["racecourse"], **({"reason": new_reason} if new_reason and body.went is False else {}),
             **({"correction": True} if fix else {})}
        op["$push"] = {"pending": p}
    if entry:
        op.setdefault("$push", {})["history"] = entry
    await _save(t, {})
    r = await db.transport_trips.update_one({"id": t["id"], **_open(t)}, op)
    if not r.modified_count:
        raise HTTPException(409, "This journey was just completed or cancelled — showing the current journey")
    if body.kind == "horse":
        await _pin(t, [body.id])
    if p:
        await _travel_effects(t["id"], p)
    return await _one(day, t["id"], member)


async def _travel_effects(trip_id: str, p: dict):
    """Idempotent: the horse's travel and racing weight reach its record exactly once per tick, even after an interruption."""
    from pymongo.errors import DuplicateKeyError
    hid, day, course = p["horse_id"], p["date"], p["racecourse"]
    if p.get("went") is not None:
        await record_event(p["by"], "transport.travelled" if p["went"] else "transport.not_travelled", [hid], p["at"],
                           f"{'Corrected: ' if p.get('correction') else ''}{'Travelled' if p['went'] else 'Did not travel'} to {course}{' — ' + p['reason'] if p.get('reason') else ''} — {'corrected' if p.get('correction') else 'confirmed'} by {p.get('by_name')} (lorry portal)",
                           ref={"collection": "transport_trips", "id": trip_id}, status="confirmed" if p["went"] else "observed", idem_key=f"trip|{p['token']}")
    if p.get("weight_kg") is not None:  # the racing weight also goes in the horse's weights (one reading per trip, corrected in place)
        cid, kg = f"trip|{trip_id}|{hid}", p["weight_kg"]
        doc = base_doc(p["by"], horse_id=hid, type="weight", value=str(kg), unit="kg", occurred_at=p["at"], occurred_precision="time",
                       occurred_date=day, local_date=day, client_id=cid, recorder_id=p["by"], notes=f"Racing weight before the lorry — {course}",
                       source={"transport_trip": trip_id, "racecourse": course})
        try:
            r = await db.measurements.update_one({"client_id": cid}, {"$setOnInsert": doc}, upsert=True)
        except DuplicateKeyError:
            r = None
        m = await db.measurements.find_one({"client_id": cid}, {"_id": 0, "id": 1, "value": 1, "withdrawn": 1})
        if not (r and r.upserted_id) and (m["value"] != str(kg) or m.get("withdrawn")):
            await db.measurements.update_one({"client_id": cid, "history.token": {"$ne": p["token"]}},
                                             {"$set": {"value": str(kg), "updated_at": now_iso()}, "$unset": {"withdrawn": "", "withdrawn_reason": ""},
                                              "$push": {"history": {"value": str(kg), "by": p["by"], "at": p["at"], "token": p["token"]}}})
        await record_event(p["by"], "measurement.weight", [hid], p["at"], f"Racing weight {kg}kg — {course}",
                           ref={"collection": "measurements", "id": m["id"]}, idem_key=f"weight|{cid}")
    if p.get("clear_weight"):  # an entered weight that was wrong: the reading is withdrawn (kept, with its history), not deleted
        await db.measurements.update_one({"client_id": f"trip|{trip_id}|{hid}", "history.token": {"$ne": p["token"]}},
                                         {"$set": {"withdrawn": True, "withdrawn_reason": f"Weight cleared by {p.get('by_name')}", "updated_at": now_iso()},
                                          "$push": {"history": {"value": None, "by": p["by"], "at": p["at"], "token": p["token"]}}})
    await db.transport_trips.update_one({"id": trip_id}, {"$pull": {"pending": {"token": p["token"]}}})


# ---------------- Accounts by day ----------------
@router.get("/accounts/day")
async def accounts_day(date: str = "", member: dict = Depends(require_perm("accounts.daily"))):
    import meds
    day = _day(date)
    prices = {**PRICES, **(await get_config("price_list", {}))}
    adms = await find_all("administrations", {"local_date": day, "status": "given", "medication": {"$in": list(meds.COURSES)}}, sort=[("administered_at", 1)], limit=2000)
    hs = await horses_by_id({a["horse_id"] for a in adms})
    from ownership import shares_on, allocation, hri_owner_on, owner_status

    async def own(hid):  # dated shares (if any) and the registered HRI owner for that day, kept separate
        ow, hri = await shares_on(hid, day), await hri_owner_on(hid, day)
        return {"owners": ow, "hri_owner": hri, "allocation": allocation(ow, hri), "owner_status": owner_status(ow, hri)}
    by_h = defaultdict(list)
    for a in adms:
        n = a.get("tubes")  # charged on the tubes actually confirmed; no tube count recorded means no amount
        p = prices.get(a["medication"])
        rule = "established" if a["medication"] in ESTABLISHED else "rule_to_agree"  # only agreed rules are owner charges
        by_h[a["horse_id"]].append({"id": f"adm:{a['id']}", "label": (a.get("product") or meds.COURSES[a["medication"]]["label"]) + (f" · dose {a['dose']}" if a["medication"] == "other" and a.get("dose") else ""),
                                    "qty": n, "unit_price": p if rule == "established" else None,
                                    "amount": round(p * n, 2) if p is not None and n and rule == "established" else None, "chargeability": rule,
                                    "note": "Tubes not recorded" if rule == "established" and not n else None,
                                    "by": a.get("confirmed_by_name"), "at": a.get("administered_at"), "source": {"collection": "administrations", "id": a["id"], "instruction_id": a.get("instruction_id")}})
    treat = []
    for h, it in sorted(by_h.items(), key=lambda x: hs.get(x[0], {}).get("name", "")):
        treat.append({"horse": {"id": h, "name": hs.get(h, {}).get("name", "?")}, **(await own(h)), "items": it})
    jobs = {}
    for k in ("vet", "clipping", "chiropractor", "physio"):  # farrier work is not charged to owners (agreed 2026-12-21): it stays in Dailies, the Farrier portal and horse records only
        rows = []
        for j in await find_all(JOBS[k][0], {"date": day, "done": True}, sort=[("done_at", 1)]):
            op = await db.operations.find_one({"id": j.get("op_id")}, {"_id": 0, "withdrawn": 1, "state": 1})
            ow = {h: await own(h) for h in j.get("horse_ids") or []}
            rows.append({"id": f"{k}:{day}:{j['row_id']}", "title": j["title"], "horses": j["horses"], "horse_ids": j.get("horse_ids") or [], "result": j.get("result"), "notes": j.get("notes"),
                         "owners": {h: o["owners"] for h, o in ow.items()}, "hri_owners": {h: o["hri_owner"] for h, o in ow.items()}, "allocation": {h: o["allocation"] for h, o in ow.items()}, "owner_status": {h: o["owner_status"] for h, o in ow.items()}, "by": j.get("done_by_name"), "at": j.get("done_at"),
                         "amount": None, "chargeability": "rule_to_agree", "source": {"collection": JOBS[k][0], "row_id": j["row_id"], "op_id": j.get("op_id")},
                         "review": "The chat message for this was deleted — check before charging" if not op or op.get("withdrawn") else None})
        jobs[k] = rows
        # work reported done in Chats (no portal tick): the same evidence, from the activity itself
        import ledger
        cat = {"vet": "vet"}.get(k, k)
        ticked = {r["source"]["op_id"] for r in rows}
        for p in await find_all("plans", {"category": cat, "status": "reported_completed", "completed_date": day}, limit=2000):
            chat = next((x for x in reversed(p.get("history") or []) if x.get("to") == "reported_completed" and x.get("source")), None)
            oid = p.get("op_id") or ledger.op_key("plans", p, p.get("source"))
            if not chat or oid in ticked:
                continue
            ow = {h: await own(h) for h in p.get("horse_ids") or []}
            hn = await horses_by_id(set(p.get("horse_ids") or []))
            rows.append({"id": f"{k}:{day}:chat:{p['id']}", "title": p.get("text"), "horses": [hn.get(h, {}).get("name") for h in p.get("horse_ids") or []],
                         "horse_ids": p.get("horse_ids") or [], "result": p.get("result"), "notes": p.get("notes"), "owners": {h: o["owners"] for h, o in ow.items()},
                         "hri_owners": {h: o["hri_owner"] for h, o in ow.items()}, "allocation": {h: o["allocation"] for h, o in ow.items()}, "owner_status": {h: o["owner_status"] for h, o in ow.items()}, "by": chat.get("by_name"), "at": chat.get("at"), "amount": None,
                         "chargeability": "rule_to_agree", "source": {"collection": "plans", "id": p["id"], "row_id": f"chat:{p['id']}", "op_id": oid, "message_id": chat["source"].get("message_id"), "via": "chats"},
                         "review": "Reported done in Chats (no portal tick) — check before charging"})
    # one item per lorry with at least one horse confirmed as travelled: staff, driver, mileage and weights belong to that trip.
    # A trip with no horse confirmed (staff ticks only, or every horse withdrawn) is not a trip for Accounts.
    trip_rows = []
    for t in await trips(day):
        went = []
        for h in t["horses"]:
            if h.get("went"):
                went.append({"id": h["id"], "name": h["name"], "weight_kg": h.get("weight_kg"), "hri": h.get("hri"), **(await own(h["id"]))})
        if went and not t.get("cancelled") and (t.get("completed") or (t.get("kind") != "custom" and day < RACING_CONFIRM_FROM)):  # counts once the driver confirms the trip complete
            trip_rows.append({"id": f"trip:{t['id']}", "racecourse": t["racecourse"], "kind": t.get("kind", "racing"), "journey": t["journey"], "km_return": t["km_return"],
                              "km_set": t["km_one_way"] is not None, "driver_km": t.get("driver_km"), "driver": t["driver"], "horses": went,
                              "staff": [s["name"] for s in t["staff"] if s.get("went")], "notes": t.get("notes") or [], "amount": None, "chargeability": "rule_to_agree",
                              "review": "Going Racing message was deleted after the driver confirmed — check" if any(h.get("source_withdrawn") and h.get("went") for h in t["horses"]) else None})

    def tot(items):
        known = [i["amount"] for i in items if i["amount"] is not None]
        return {"total": round(sum(known), 2), "to_price": sum(1 for i in items if i["amount"] is None), "count": len(items)}
    sections = [
        {"key": "treatments", "label": "Treatments & Medication", "horses": treat, **tot([i for h in treat for i in h["items"]])},
        {"key": "veterinary", "label": "Veterinary", "jobs": jobs["vet"], **tot(jobs["vet"])},
        {"key": "clipping", "label": "Clipping", "jobs": jobs["clipping"], **tot(jobs["clipping"])},
        {"key": "chiropractor", "label": "Chiropractor", "jobs": jobs["chiropractor"], **tot(jobs["chiropractor"])},
        {"key": "physio", "label": "Physio", "jobs": jobs["physio"], **tot(jobs["physio"])},
        {"key": "racing_transport", "label": "Racing / Transport", "trips": trip_rows, **tot(trip_rows)},
    ]
    return {"date": day, "today": today_local(), "sections": sections, "total": round(sum(s["total"] for s in sections), 2),
            "prices": prices, "racecourses": await courses()}


# ---------------- driver's own (non-racing) trips: the same trip record and ticks as racing journeys ----------------
class CustomTripIn(BaseModel):
    client_id: str
    date: str
    destination: str
    horse_ids: list[str]
    staff_ids: list[str] = []
    notes: Optional[str] = None
    total_km: Optional[float] = None
    total_miles: Optional[float] = None  # older app versions: converted


@router.post("/portal/transport/custom")
async def custom_trip(body: CustomTripIn, member: dict = Depends(require_perm("portal.transport"))):
    """A planned journey such as horses to Fethard Veterinary Hospital. Travel is still only confirmed by ticking each horse that went."""
    day = _day(body.date)
    dest = " ".join(body.destination.split())[:120]
    total = _km(body.total_km, body.total_miles)
    if not dest or not body.horse_ids or len(body.horse_ids) > 30 or not 8 <= len(body.client_id) <= 80 or (total is not None and not 0 <= total <= 3200):
        raise HTTPException(422, "A destination and at least one horse are needed")
    known = await horses_by_id(set(body.horse_ids))
    if set(body.horse_ids) - set(known):
        raise HTTPException(422, "Unknown horse")
    await require_active(body.horse_ids)
    tid = f"custom|{body.client_id}"
    doc = {"id": tid, "kind": "custom", "date": day, "racecourse": dest, "destination": dest, "horse_ids": list(dict.fromkeys(body.horse_ids)),
           "staff_ids": list(dict.fromkeys(body.staff_ids)), "notes": (body.notes or "").strip()[:500] or None, "created_by": member["user_id"],
           "created_by_name": member.get("name"), "driver_name": member.get("name"), "driver_id": member["user_id"], "created_at": now_iso(), "updated_at": now_iso(), "km_one_way": None}
    if total is not None:
        doc["driver_km"] = {"value": round(total, 1), "by": member.get("name"), "at": now_iso(), "kind": "total_trip"}
    r = await db.transport_trips.update_one({"id": tid}, {"$setOnInsert": doc}, upsert=True)  # a resend (no signal) is the same trip
    if r.upserted_id is not None:
        import notify_ops
        await notify_ops.trip_requested(doc, member)
    return {"date": day, "today": today_local(), "trips": await trips(day)}


class TripActionIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    trip_id: str
    action: str  # complete | cancel


@router.post("/portal/transport/custom/action")
@_once
async def custom_trip_action(body: TripActionIn, member: dict = Depends(transport_member)):
    day = _day(body.date)
    t = next((x for x in await trips(day) if x["id"] == body.trip_id and x.get("kind") == "custom"), None)
    if not t:
        raise HTTPException(404, "Trip not found")
    went = [h for h in t["horses"] if h.get("went")]
    if body.action == "complete":
        await _complete(day, t, member)
    elif body.action == "cancel":  # the driver withdraws their own trip that never happened
        _guard(t, member)
        if went or t.get("completed"):
            raise HTTPException(409, "Horses are already ticked as travelled — untick them first")
        await db.transport_trips.update_one({"id": t["id"], "completed": None, "cancelled": None, "withdrawn": {"$ne": True}}, {"$set": {"withdrawn": True, "withdrawn_by": member.get("name"), "withdrawn_at": now_iso()},
                                                              "$push": {"history": _hist(member, "withdraw", "Trip withdrawn by its driver")}})
    else:
        raise HTTPException(422, "Unknown action")
    return await _out(day, member)


class DriverMilesIn(BaseModel):
    client_id: Optional[str] = None
    date: str
    trip_id: str
    km: Optional[float] = None
    miles: Optional[float] = None  # older app versions: converted
    clear: bool = False  # the entered km was wrong: back to no actual km (kept in the km history)


@router.post("/portal/transport/miles")
@_once
async def driver_miles(body: DriverMilesIn, member: dict = Depends(transport_member)):
    """The driver's actual total trip distance in km, kept alongside (never replacing) the standard racecourse distance."""
    day = _day(body.date)
    t = await _trip(day, body.trip_id)
    if body.clear:
        fix = _guard(t, member)
        old = (t.get("driver_km") or {}).get("value")
        if old is not None:
            await _save(t, {"$unset": {"driver_km": ""}, "$push": {"km_history": {"value": None, "by": member.get("name"), "at": now_iso()}}},
                        _hist(member, "km", f"Actual km {old:g} cleared", fix), {"driver_km.value": old, **_open(t)})
        return await _out(day, member)
    km = _km(body.km, body.miles)
    if km is None or not 0 <= km <= 3200:
        raise HTTPException(422, "Trip or distance not valid")
    fix = _guard(t, member)
    v = {"value": round(km, 1), "by": member.get("name"), "at": now_iso()}
    old = (t.get("driver_km") or {}).get("value")
    if old == v["value"]:
        return await _out(day, member)
    await _save(t, {})
    await _save(t, {"$set": {"driver_km": {**v, "kind": "total_trip"}}, "$push": {"km_history": v}},
                _hist(member, "km", f"Actual km {old:g} → {v['value']:g}" if old is not None else f"Actual km {v['value']:g}", fix), {"driver_km.value": {"$ne": v["value"]}, **_open(t)})
    return await _out(day, member)


# ---------------- Chiropractor and Physio: the shared professional portal ----------------
def _prof_routes(kind: str):
    async def day_view(date: str = "", member: dict = Depends(require_perm(f"portal.{kind}"))):
        return await _day_view(kind, date, member)

    async def done(body: VetDoneIn, member: dict = Depends(require_perm(f"portal.{kind}"))):
        return await _tick(kind, body, member)
    router.add_api_route(f"/portal/{kind}", day_view, methods=["GET"])
    router.add_api_route(f"/portal/{kind}/done", done, methods=["POST"])


for _k in PROFESSIONS:
    _prof_routes(_k)
