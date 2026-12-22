"""Vet, Farrier, Clipping and Transport portals (their own dailies, ticked by the visiting vet / lorry driver), racecourse distances,
and the day-by-day Accounts summary of chargeable items for Henry."""
from collections import defaultdict
from datetime import date as _date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, now_iso, uid, find_all, require_perm, get_config, set_config, horses_by_id, today_local, PORTAL_ROLES, record_event, base_doc

router = APIRouter(prefix="/api")

# every racecourse in Ireland; distances (one way, miles) are set once in Accounts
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


async def courses() -> list[dict]:
    miles = await get_config("racecourse_miles", {})
    extra = [c for c in miles if c not in IRISH_COURSES]
    return [{"name": c, "miles": miles.get(c)} for c in IRISH_COURSES + sorted(extra)]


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


async def racing_staff_list() -> list[dict]:
    """YardApp users (incl. lorry drivers) plus When I Work staff who have no YardApp login."""
    us = await find_all("users", STAFF_Q, proj={"_id": 0, "user_id": 1, "name": 1, "role": 1}, limit=5000)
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
    miles: Optional[float] = None


@router.post("/accounts/racecourses")
async def set_miles(body: MilesIn, member: dict = Depends(require_perm("accounts.daily"))):
    name = " ".join(body.name.split())[:60]
    if not name or (body.miles is not None and not 0 < body.miles < 1000):
        raise HTTPException(422, "Enter the racecourse and a distance in miles (one way)")
    miles = await get_config("racecourse_miles", {})
    miles[name] = body.miles
    await set_config("racecourse_miles", miles, member["user_id"])
    return await courses()


# ---------------- Vet and Farrier portals ----------------
# kind -> (ticks collection, Dailies group, category within the group, word used in messages)
JOBS = {"vet": ("vet_jobs", "veterinary", None, "Vet"), "farrier": ("farrier_jobs", "services", "farriery", "Farrier"),
        "clipping": ("clipping_jobs", "services", "clipping", "Clipper")}


async def job_rows(kind: str, day: str, member: dict) -> list[dict]:
    from ledger import dailies2
    coll, group, cat, _ = JOBS[kind]
    d = await dailies2(day, {**member, "role": "vet"})  # the visiting vet / farrier sees every horse with their kind of work that day
    done = {j["row_id"]: j for j in await find_all(coll, {"date": day, "done": True})}
    # a cancelled request is no longer on the list (unless it had already been ticked as done)
    return [{"row_id": r["row_id"], "op_id": r["op_id"], "title": r["title"], "horses": r["horses"], "horse_ids": r.get("horse_ids") or [],
             "state": r["state"], "done": done.get(r["row_id"])} for r in d["groups"].get(group, [])
            if (not cat or r.get("category") == cat) and (r["state"] != "cancelled" or r["row_id"] in done)]


async def _mark_source(op_id: str, to: str, frm: str, member: dict, note: str):
    """The portal tick is the completion of the same activity: its plan / service request (and so Dailies and the horse record) move with it."""
    import ledger
    op = await db.operations.find_one({"id": op_id}, {"_id": 0, "links": 1})
    for l in (op or {}).get("links") or []:
        if l["collection"] in ("plans", "service_requests"):
            r = await db[l["collection"]].update_one({"id": l["id"], "status": frm, "withdrawn": {"$ne": True}},
                                                     {"$set": {"status": to, "updated_at": now_iso()}, "$inc": {"version": 1},
                                                      "$push": {"history": {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "from": frm, "to": to, "note": note}}})
            # re-sync when already moved too: an interrupted earlier attempt may have changed the source without its operation
            if r.modified_count or await db[l["collection"]].find_one({"id": l["id"], "status": to}, {"_id": 1}):
                await ledger.sync(member["user_id"], l["collection"], await db[l["collection"]].find_one({"id": l["id"]}, {"_id": 0}))


async def _day_view(kind: str, date: str, member: dict):
    day = _day(date)
    rows = await job_rows(kind, day, member)
    return {"date": day, "today": today_local(), "rows": rows, "done": sum(1 for r in rows if r["done"])}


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


def _pending(member: dict) -> dict:
    """Written in the same update as the tick: the follow-on writes still owed. Cleared only after they all succeed."""
    return {"effects": uid(), "effects_at": now_iso(), "effects_by": member["user_id"], "effects_by_name": member.get("name")}


async def _tick_effects(kind: str, j: dict):
    """Idempotent follow-on of a tick (horse history event + source activity + its operation). Safe to repeat after an interruption."""
    coll, _, _, word = JOBS[kind]
    actor = {"user_id": j["effects_by"], "name": j.get("effects_by_name")}
    ref = {"collection": coll, "id": j["row_id"]}
    if j["done"]:
        await record_event(actor["user_id"], f"{kind}.done", j.get("horse_ids") or [], j["done_at"], f"{word} work done: {j['title']} — {j.get('done_by_name')}",
                           ref=ref, idem_key=f"{coll}|{j['date']}|{j['row_id']}|{j['effects']}")
        await _mark_source(j["op_id"], "reported_completed", "planned", actor, f"Ticked done in the {word} portal")
    else:
        await record_event(actor["user_id"], f"{kind}.undone", j.get("horse_ids") or [], j["undone_at"], f"{word} work un-ticked (not done): {j['title']} — {j.get('undone_by_name')}",
                           ref=ref, status="observed", idem_key=f"{coll}|{j['date']}|{j['row_id']}|{j['effects']}")
        await _mark_source(j["op_id"], "planned", "reported_completed", actor, f"{word} tick removed")
    await db[coll].update_one({"date": j["date"], "row_id": j["row_id"], "effects": j["effects"]}, {"$unset": {"effects": "", "effects_at": ""}})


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
        return {"ok": True, "repeat": True}
    if row["state"] == "cancelled":
        raise HTTPException(409, "This request was cancelled")
    doc = {"date": day, "row_id": body.row_id, "op_id": row["op_id"], "title": row["title"], "horses": row["horses"], "horse_ids": row["horse_ids"],
           "done": True, "done_by": member["user_id"], "done_by_name": member.get("name"), "done_at": now_iso(), **_pending(member)}
    from pymongo.errors import DuplicateKeyError
    try:  # only one tick wins when two phones tick at the same moment (unique date + row)
        r = await db[coll].update_one({"date": day, "row_id": body.row_id, "done": {"$ne": True}}, {"$set": doc}, upsert=True)
    except DuplicateKeyError:
        return {"ok": True, "repeat": True}
    if not (r.modified_count or r.upserted_id):
        return {"ok": True, "repeat": True}
    await _tick_effects(kind, doc)
    return {"ok": True}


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


# ---------------- Transport portal ----------------
def _trip_id(day: str, course: str, journey: int = 1) -> str:
    return f"{day}|{course}" if journey == 1 else f"{day}|{course}|{journey}"


async def trips(day: str) -> list[dict]:
    """Going Racing messages for the day: one trip per racecourse, or per separate lorry when the driver splits the horses, with what the driver ticked."""
    ents = await find_all("structured_entries", {"type": "going_racing", "values.race_date": day, "withdrawn": {"$in": [True, False, None]}}, sort=[("reported_at", 1)], limit=500)
    state = {t["id"]: t for t in await find_all("transport_trips", {"date": day})}
    lorry = {(j["racecourse"], j["horse_id"]): j["journey"] for j in await find_all("transport_journeys", {"date": day})}
    miles = {c["name"]: c["miles"] for c in await courses()}
    out = {}
    for e in ents:
        c = e["values"]["racecourse"]
        n = lorry.get((c, e["horse_id"]), 1)
        tid = _trip_id(day, c, n)
        st = state.get(tid, {})
        ticked = (st.get("horses") or {}).get(e["horse_id"], {}).get("went") is not None
        if e.get("withdrawn") and not ticked:
            continue  # a withdrawn plan drops off; a journey the driver already confirmed stays (marked for review)
        snap = st.get("miles_one_way")  # the distance at the time of travel, so later changes don't rewrite old days
        t = out.setdefault(tid, {"id": tid, "date": day, "racecourse": c, "journey": n, "miles_one_way": snap if snap is not None else miles.get(c), "horses": {}, "staff": {}, "notes": []})
        t["horses"].setdefault(e["horse_id"], {"id": e["horse_id"], "name": e["horse_name"], **({"source_withdrawn": True} if e.get("withdrawn") else {})})
        for s in e["values"].get("staff") or []:
            t["staff"].setdefault(s["id"], {"id": s["id"], "name": s["name"]})
        if e["values"].get("note"):
            t["notes"].append(f"{e['horse_name']}: {e['values']['note']}")
    res = []
    import hri_results
    ran = await hri_results.ran_on(day)
    for t in out.values():
        st = state.get(t["id"], {})
        hs = [{**h, **(st.get("horses") or {}).get(h["id"], {}), "hri": ran(t["racecourse"], h["name"])} for h in t["horses"].values()]
        sf = [{**s, **(st.get("staff") or {}).get(s["id"], {})} for s in t["staff"].values()]
        m = t["miles_one_way"]
        res.append({**t, "horses": hs, "staff": sf, "miles_return": round(m * 2, 1) if m else None, "driver": st.get("driver_name"), "updated_at": st.get("updated_at")})
    return sorted(res, key=lambda t: (t["racecourse"], t["journey"]))


class JourneyIn(BaseModel):
    date: str
    racecourse: str
    horse_id: str
    journey: int


@router.post("/portal/transport/journey")
async def set_journey(body: JourneyIn, member: dict = Depends(require_perm("portal.transport"))):
    """A genuinely separate lorry to the same racecourse: the driver moves a horse to lorry 2 (or 3). Routine trips never need this."""
    day = _day(body.date)
    if not 1 <= body.journey <= 3:
        raise HTTPException(422, "Choose lorry 1, 2 or 3")
    cur = next((t for t in await trips(day) if t["racecourse"] == body.racecourse and any(h["id"] == body.horse_id for h in t["horses"])), None)
    if not cur:
        raise HTTPException(404, "Not on this trip")
    h = next(h for h in cur["horses"] if h["id"] == body.horse_id)
    if h.get("went") or h.get("weight_kg") is not None:
        raise HTTPException(409, "Already ticked on this lorry — untick it and clear the weight first")
    await db.transport_journeys.update_one({"date": day, "racecourse": body.racecourse, "horse_id": body.horse_id},
                                           {"$set": {"journey": body.journey, "by": member.get("name"), "at": now_iso()}}, upsert=True)
    await db.transport_trips.update_one({"id": cur["id"]}, {"$unset": {f"horses.{body.horse_id}": ""}})  # an unticked mark never follows the horse back
    return {"date": day, "today": today_local(), "trips": await trips(day)}


@router.get("/portal/transport")
async def transport_day(date: str = "", member: dict = Depends(require_perm("portal.transport"))):
    day = _day(date)
    return {"date": day, "today": today_local(), "trips": await trips(day)}


class TickIn(BaseModel):
    date: str
    racecourse: str
    kind: str  # horse | staff
    id: str
    went: Optional[bool] = None
    weight_kg: Optional[float] = None
    trip_id: Optional[str] = None  # which lorry, when there is more than one to the same racecourse


@router.post("/portal/transport/tick")
async def transport_tick(body: TickIn, member: dict = Depends(require_perm("portal.transport"))):
    day = _day(body.date)
    t = next((x for x in await trips(day) if (x["id"] == body.trip_id if body.trip_id else x["racecourse"] == body.racecourse and x["journey"] == 1)), None)
    if not t or t["racecourse"] != body.racecourse or body.kind not in ("horse", "staff") or body.id not in {x["id"] for x in t["horses" if body.kind == "horse" else "staff"]}:
        raise HTTPException(404, "Not on this trip")
    if body.weight_kg is not None and (body.kind != "horse" or not 250 <= body.weight_kg <= 800):
        raise HTTPException(422, "Enter the weight in kg (250–800)")
    if day > today_local():
        raise HTTPException(422, "Tick on the day of racing")
    key = f"{'horses' if body.kind == 'horse' else 'staff'}.{body.id}"
    upd = {f"{key}.by": member.get("name"), f"{key}.at": now_iso(), "driver_name": member.get("name"), "updated_at": now_iso(), "date": day, "racecourse": body.racecourse}
    if body.went is not None:
        upd[f"{key}.went"] = body.went
    if body.weight_kg is not None:
        upd[f"{key}.weight_kg"] = round(body.weight_kg, 1)  # a weight alone is not taken as proof the horse travelled (Went is ticked separately)
    op = {"$set": upd, "$setOnInsert": {"miles_one_way": t["miles_one_way"]}}
    p = None
    if body.kind == "horse" and (body.went is not None or body.weight_kg is not None):  # owed to the horse's record, cleared only once written
        p = {"token": uid(), "at": now_iso(), "horse_id": body.id, "went": body.went, "weight_kg": round(body.weight_kg, 1) if body.weight_kg is not None else None,
             "by": member["user_id"], "by_name": member.get("name"), "date": day, "racecourse": body.racecourse}
        op["$push"] = {"pending": p}
    await db.transport_trips.update_one({"id": t["id"]}, op, upsert=True)
    if p:
        await _travel_effects(t["id"], p)
    return next(x for x in await trips(day) if x["id"] == t["id"])


async def _travel_effects(trip_id: str, p: dict):
    """Idempotent: the horse's travel and racing weight reach its record exactly once per tick, even after an interruption."""
    from pymongo.errors import DuplicateKeyError
    hid, day, course = p["horse_id"], p["date"], p["racecourse"]
    if p.get("went") is not None:
        await record_event(p["by"], "transport.travelled" if p["went"] else "transport.not_travelled", [hid], p["at"],
                           f"{'Travelled' if p['went'] else 'Did not travel'} to {course} — confirmed by {p.get('by_name')} (lorry portal)",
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
        m = await db.measurements.find_one({"client_id": cid}, {"_id": 0, "id": 1, "value": 1})
        if not (r and r.upserted_id) and m["value"] != str(kg):
            await db.measurements.update_one({"client_id": cid, "history.token": {"$ne": p["token"]}},
                                             {"$set": {"value": str(kg), "updated_at": now_iso()}, "$push": {"history": {"value": str(kg), "by": p["by"], "at": p["at"], "token": p["token"]}}})
        await record_event(p["by"], "measurement.weight", [hid], p["at"], f"Racing weight {kg}kg — {course}",
                           ref={"collection": "measurements", "id": m["id"]}, idem_key=f"weight|{cid}")
    await db.transport_trips.update_one({"id": trip_id}, {"$pull": {"pending": {"token": p["token"]}}})


# ---------------- Accounts by day ----------------
@router.get("/accounts/day")
async def accounts_day(date: str = "", member: dict = Depends(require_perm("accounts.daily"))):
    import meds
    day = _day(date)
    prices = {**PRICES, **(await get_config("price_list", {}))}
    adms = await find_all("administrations", {"local_date": day, "status": "given", "medication": {"$in": list(meds.COURSES)}}, sort=[("administered_at", 1)], limit=2000)
    hs = await horses_by_id({a["horse_id"] for a in adms})
    from ownership import owners_on, allocation
    accts = {a["id"]: a for a in await find_all("accounts", {}, proj={"_id": 0, "id": 1, "name": 1, "external_ref": 1}, limit=5000)}

    async def owners(hid):  # owners on the day of the activity (dated shares), never simply today's HRI owner
        rows = await owners_on(hid, day) if hid else []
        return [{"account_id": o.get("account_id"), "name": (accts.get(o.get("account_id")) or {}).get("name"), "share": o.get("share"),
                 "yardman_ref": (accts.get(o.get("account_id")) or {}).get("external_ref")} for o in rows]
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
        ow = await owners(h)
        treat.append({"horse": {"id": h, "name": hs.get(h, {}).get("name", "?")}, "owners": ow, "allocation": allocation(ow), "items": it})
    jobs = {}
    for k in ("vet", "clipping"):  # farrier work is not charged to owners (agreed 2026-12-21): it stays in Dailies, the Farrier portal and horse records only
        rows = []
        for j in await find_all(JOBS[k][0], {"date": day, "done": True}, sort=[("done_at", 1)]):
            op = await db.operations.find_one({"id": j.get("op_id")}, {"_id": 0, "withdrawn": 1, "state": 1})
            ow = {h: await owners(h) for h in j.get("horse_ids") or []}
            rows.append({"id": f"{k}:{day}:{j['row_id']}", "title": j["title"], "horses": j["horses"], "horse_ids": j.get("horse_ids") or [],
                         "owners": ow, "allocation": {h: allocation(o) for h, o in ow.items()}, "by": j.get("done_by_name"), "at": j.get("done_at"),
                         "amount": None, "chargeability": "rule_to_agree", "source": {"collection": JOBS[k][0], "row_id": j["row_id"], "op_id": j.get("op_id")},
                         "review": "The chat message for this was deleted — check before charging" if not op or op.get("withdrawn") else None})
        jobs[k] = rows
    # one item per lorry with at least one horse confirmed as travelled: staff, driver, mileage and weights belong to that trip.
    # A trip with no horse confirmed (staff ticks only, or every horse withdrawn) is not a trip for Accounts.
    trip_rows = []
    for t in await trips(day):
        went = []
        for h in t["horses"]:
            if h.get("went"):
                ow = await owners(h["id"])
                went.append({"name": h["name"], "weight_kg": h.get("weight_kg"), "hri": h.get("hri"), "owners": ow, "allocation": allocation(ow)})
        if went:
            trip_rows.append({"id": f"trip:{t['id']}", "racecourse": t["racecourse"], "journey": t["journey"], "miles_return": t["miles_return"],
                              "miles_set": t["miles_one_way"] is not None, "driver": t["driver"], "horses": went,
                              "staff": [s["name"] for s in t["staff"] if s.get("went")], "amount": None, "chargeability": "rule_to_agree",
                              "review": "Going Racing message was deleted after the driver confirmed — check" if any(h.get("source_withdrawn") and h.get("went") for h in t["horses"]) else None})

    def tot(items):
        known = [i["amount"] for i in items if i["amount"] is not None]
        return {"total": round(sum(known), 2), "to_price": sum(1 for i in items if i["amount"] is None), "count": len(items)}
    sections = [
        {"key": "treatments", "label": "Treatments & Medication", "horses": treat, **tot([i for h in treat for i in h["items"]])},
        {"key": "veterinary", "label": "Veterinary", "jobs": jobs["vet"], **tot(jobs["vet"])},
        {"key": "clipping", "label": "Clipping", "jobs": jobs["clipping"], **tot(jobs["clipping"])},
        {"key": "racing_transport", "label": "Racing / Transport", "trips": trip_rows, **tot(trip_rows)},
    ]
    return {"date": day, "today": today_local(), "sections": sections, "total": round(sum(s["total"] for s in sections), 2),
            "prices": prices, "racecourses": await courses()}
