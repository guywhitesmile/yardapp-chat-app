"""Vet, Farrier, Clipping and Transport portals (their own dailies, ticked by the visiting vet / lorry driver), racecourse distances,
and the day-by-day Accounts summary of chargeable items for Henry."""
from collections import defaultdict
from datetime import date as _date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, now_iso, find_all, require_perm, get_config, set_config, horses_by_id, today_local, PORTAL_ROLES, record_event, base_doc

router = APIRouter(prefix="/api")

# every racecourse in Ireland; distances (one way, miles) are set once in Accounts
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
    return [{"row_id": r["row_id"], "op_id": r["op_id"], "title": r["title"], "horses": r["horses"], "horse_ids": r.get("horse_ids") or [],
             "state": r["state"], "done": done.get(r["row_id"])} for r in d["groups"].get(group, []) if not cat or r.get("category") == cat]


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


async def _tick(kind: str, body: VetDoneIn, member: dict):
    coll, _, _, word = JOBS[kind]
    day = _day(body.date)
    if day > today_local():
        raise HTTPException(422, "Work can only be ticked on or after its day")
    if not body.done:  # untick: kept as a record, just no longer done
        r = await db[coll].update_one({"date": day, "row_id": body.row_id}, {"$set": {"done": False, "undone_by": member["user_id"], "undone_at": now_iso()}})
        if not r.matched_count:
            raise HTTPException(404, "That job was not ticked")
        return {"ok": True}
    row = next((r for r in await job_rows(kind, day, member) if r["row_id"] == body.row_id), None)
    if not row:
        raise HTTPException(404, "That job is not on this day's list")
    if row["done"]:
        return {"ok": True, "repeat": True}
    doc = {"date": day, "row_id": body.row_id, "op_id": row["op_id"], "title": row["title"], "horses": row["horses"], "horse_ids": row["horse_ids"],
           "done": True, "done_by": member["user_id"], "done_by_name": member.get("name"), "done_at": now_iso()}
    await db[coll].update_one({"date": day, "row_id": body.row_id}, {"$set": doc}, upsert=True)
    await record_event(member["user_id"], f"{kind}.done", row["horse_ids"], doc["done_at"], f"{word} work done: {row['title']} — {member.get('name')}",
                       ref={"collection": coll, "id": body.row_id})
    return {"ok": True}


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
def _trip_id(day: str, course: str) -> str:
    return f"{day}|{course}"


async def trips(day: str) -> list[dict]:
    """Going Racing messages for the day, one trip per racecourse, with what the driver ticked."""
    ents = await find_all("structured_entries", {"type": "going_racing", "withdrawn": {"$ne": True}, "values.race_date": day}, sort=[("reported_at", 1)], limit=500)
    state = {t["id"]: t for t in await find_all("transport_trips", {"date": day})}
    miles = {c["name"]: c["miles"] for c in await courses()}
    out = {}
    for e in ents:
        c = e["values"]["racecourse"]
        t = out.setdefault(c, {"id": _trip_id(day, c), "date": day, "racecourse": c, "miles_one_way": miles.get(c), "horses": {}, "staff": {}, "notes": []})
        t["horses"].setdefault(e["horse_id"], {"id": e["horse_id"], "name": e["horse_name"]})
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
    return res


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


@router.post("/portal/transport/tick")
async def transport_tick(body: TickIn, member: dict = Depends(require_perm("portal.transport"))):
    day = _day(body.date)
    t = next((x for x in await trips(day) if x["racecourse"] == body.racecourse), None)
    if not t or body.kind not in ("horse", "staff") or body.id not in {x["id"] for x in t["horses" if body.kind == "horse" else "staff"]}:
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
        upd[f"{key}.weight_kg"] = round(body.weight_kg, 1)
        upd[f"{key}.went"] = True
    await db.transport_trips.update_one({"id": t["id"]}, {"$set": upd}, upsert=True)
    if body.weight_kg is not None:  # the racing weight also goes in the horse's weights (one reading per trip, corrected in place; shown in Dailies only on the Racing Weights card)
        cid, kg = f"trip|{t['id']}|{body.id}", round(body.weight_kg, 1)
        if await db.measurements.find_one({"client_id": cid}):
            await db.measurements.update_one({"client_id": cid}, {"$set": {"value": str(kg), "updated_at": now_iso()}, "$push": {"history": {"value": str(kg), "by": member["user_id"], "at": now_iso()}}})
        else:
            at = now_iso()
            doc = base_doc(member["user_id"], horse_id=body.id, type="weight", value=str(kg), unit="kg", occurred_at=at, occurred_precision="time",
                           occurred_date=day, local_date=day, client_id=cid, recorder_id=member["user_id"], notes=f"Racing weight before the lorry — {body.racecourse}",
                           source={"transport_trip": t["id"], "racecourse": body.racecourse})
            await db.measurements.insert_one(doc)
            await record_event(member["user_id"], "measurement.weight", [body.id], at, f"Racing weight {kg}kg — {body.racecourse}",
                               ref={"collection": "measurements", "id": doc["id"]})
    return next(x for x in await trips(day) if x["id"] == t["id"])


# ---------------- Accounts by day ----------------
@router.get("/accounts/day")
async def accounts_day(date: str = "", member: dict = Depends(require_perm("accounts.daily"))):
    import meds
    day = _day(date)
    prices = {**PRICES, **(await get_config("price_list", {}))}
    adms = await find_all("administrations", {"local_date": day, "status": "given", "medication": {"$in": list(meds.COURSES)}}, sort=[("administered_at", 1)], limit=2000)
    hs = await horses_by_id({a["horse_id"] for a in adms})
    by_h = defaultdict(list)
    for a in adms:
        n = a.get("tubes") or 1
        p = prices.get(a["medication"])
        by_h[a["horse_id"]].append({"label": (a.get("product") or meds.COURSES[a["medication"]]["label"]) + (f" · dose {a['dose']}" if a["medication"] == "other" and a.get("dose") else ""), "qty": n if a.get("tubes") else None, "unit_price": p,
                                    "amount": round(p * n, 2) if p is not None else None, "by": a.get("confirmed_by_name"), "at": a.get("administered_at")})
    treat = [{"horse": {"id": h, "name": hs.get(h, {}).get("name", "?")}, "items": it} for h, it in sorted(by_h.items(), key=lambda x: hs.get(x[0], {}).get("name", ""))]
    jobs = {k: [{"title": j["title"], "horses": j["horses"], "by": j.get("done_by_name"), "at": j.get("done_at"), "amount": None}
                for j in await find_all(JOBS[k][0], {"date": day, "done": True}, sort=[("done_at", 1)])] for k in JOBS}
    # one chargeable per trip that left the yard: racecourse, mileage, driver, horses that went (weight, HRI result) and staff that went
    trip_rows = [{"racecourse": t["racecourse"], "miles_return": t["miles_return"], "miles_set": t["miles_one_way"] is not None, "driver": t["driver"],
                  "horses": [{"name": h["name"], "weight_kg": h.get("weight_kg"), "hri": h.get("hri")} for h in t["horses"] if h.get("went")],
                  "staff": [s["name"] for s in t["staff"] if s.get("went")], "amount": None}
                 for t in await trips(day)]
    trip_rows = [t for t in trip_rows if t["horses"] or t["staff"]]

    def tot(items):
        known = [i["amount"] for i in items if i["amount"] is not None]
        return {"total": round(sum(known), 2), "to_price": sum(1 for i in items if i["amount"] is None), "count": len(items)}
    sections = [
        {"key": "treatments", "label": "Treatments & Medication", "horses": treat, **tot([i for h in treat for i in h["items"]])},
        {"key": "veterinary", "label": "Veterinary", "jobs": jobs["vet"], **tot(jobs["vet"])},
        {"key": "farrier", "label": "Farrier", "jobs": jobs["farrier"], **tot(jobs["farrier"])},
        {"key": "clipping", "label": "Clipping", "jobs": jobs["clipping"], **tot(jobs["clipping"])},
        {"key": "racing_transport", "label": "Racing / Transport", "trips": trip_rows, **tot(trip_rows)},
    ]
    return {"date": day, "today": today_local(), "sections": sections, "total": round(sum(s["total"] for s in sections), 2),
            "prices": prices, "racecourses": await courses()}
