import csv
import io
import re

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel

from core import (db, uid, now_iso, find_all, active_member, require_perm, has_perm, base_doc, audit, record_event,
                  update_versioned, horse_scope, horses_by_id, users_by_id, clean, sha256, _norm, today_local, tasks_enabled)

router = APIRouter(prefix="/api")
YM_ID = re.compile(r"^YM\d{4,8}$")


async def get_scoped(member, hid):
    h = await db.horses.find_one({"id": hid, **(await horse_scope(member))}, {"_id": 0})
    if not h:
        raise HTTPException(404, "Horse not found")
    return h


def strip_owner(member, h):
    if not has_perm(member, "accounts.view"):
        h.pop("owner_accounts", None)
        if isinstance(h.get("hri"), dict):
            h["hri"] = {k: v for k, v in h["hri"].items() if k not in ("owner_name", "colours_description", "image_hash")}
    return h


@router.get("/horses")
async def list_horses(q: str = "", barn: str = "", status: str = "active", member: dict = Depends(active_member)):
    f = {**(await horse_scope(member))}
    if status != "all":
        f["status"] = status
    if barn:
        f["barn_id"] = barn
    if q:
        rx = {"$regex": re.escape(q), "$options": "i"}
        f["$or"] = [{"name": rx}, {"stable_name": rx}, {"aliases": rx}, {"unnamed_id": rx}]
    rows = await find_all("horses", f, sort=[("name", 1)], limit=1000)
    active = {r["horse_id"] for r in await find_all("treatment_instructions", {"status": "active"}, proj={"_id": 0, "horse_id": 1})}
    for r in rows:
        r["on_treatment"] = r["id"] in active
        strip_owner(member, r)
    return rows


WORK_KINDS = {"vet": ("vet_jobs", "veterinary"), "farrier": ("farrier_jobs", "care"), "clipping": ("clipping_jobs", "care"),
              "chiropractor": ("chiropractor_jobs", "care"), "physio": ("physio_jobs", "care")}


def _lifecycle(w: dict, op: dict, hid: str) -> None:
    """The work's own history for this horse: moves, cancellation or not-done (with reason and who), never shown as outstanding or done."""
    ev = [{k: e.get(k) for k in ("action", "from_date", "to_date", "reason", "by_name", "at")} for e in op.get("outcomes") or []
          if not e.get("horse_ids") or hid in e["horse_ids"]]
    w["lifecycle"] = ev
    st = (op.get("horse_outcomes") or {}).get(hid) or op.get("state")
    if w["status"] != "done" and st in ("cancelled", "confirmed_not_done"):
        last = next((e for e in reversed(ev) if e["action"] in ("cancel", "postpone", "not_done")), {})
        w.update(status="not_done" if st == "confirmed_not_done" else "postponed" if last.get("action") == "postpone" else "cancelled",
                 reason=last.get("reason"), by=last.get("by_name") or w.get("by"), at=last.get("at") or w.get("at"))


async def horse_work(hid: str) -> list:
    """The horse's professional work and journeys, read from the same portal ticks and trips the portals and Dailies use
    (never copied): what was asked, its outcome, who did it and when. Race results are attached to their meeting."""
    out = []
    for kind, (coll, section) in WORK_KINDS.items():
        for j in await find_all(coll, {"horse_ids": hid}, sort=[("date", -1)], limit=20000):
            status = ("done" if j.get("done") else "results_pending" if j.get("pending") else "unticked" if j.get("undone_at") else "requested")
            out.append({"kind": kind, "section": section, "date": j["date"], "title": j.get("title"), "status": status, "result": j.get("result"),
                        "notes": j.get("notes"), "by": j.get("done_by_name") or j.get("pending_by_name") or j.get("undone_by_name"),
                        "at": j.get("done_at") or j.get("pending_at") or j.get("undone_at"), "op_id": j.get("op_id"),
                        "instruction_withdrawn": bool(j.get("instruction_withdrawn"))})
    def _mid(ev):
        ev = ev if isinstance(ev, list) else [ev or {}]
        return next((e.get("message_id") for e in ev if isinstance(e, dict) and e.get("message_id")), None)
    msg = {o["id"]: o for o in await find_all("operations", {"id": {"$in": [w["op_id"] for w in out if w.get("op_id")]}},
                                               proj={"_id": 0, "id": 1, "evidence": 1, "state": 1, "horse_outcomes": 1, "outcomes": 1}, limit=20000)}
    for w in out:
        o = msg.get(w.get("op_id")) or {}
        w["message_id"] = _mid(o.get("evidence"))
        _lifecycle(w, o, hid)
    res = {(r["date"], r.get("racecourse")): r for r in await find_all("hri_results", {"horse_id": hid}, limit=300)}
    trips = await find_all("transport_trips", {"$or": [{f"horses.{hid}": {"$exists": True}}, {"horse_ids": hid}, {"horses_added": hid}], "withdrawn": {"$ne": True}},
                           sort=[("date", -1)], limit=300)
    import portals
    for t in trips:
        hx = (t.get("horses") or {}).get(hid) or {}
        r = res.pop((t["date"], t.get("racecourse")), None)
        st = "cancelled" if t.get("cancelled") else "removed" if hid in (t.get("horses_removed") or []) else "travelled" if hx.get("went") else "did_not_travel" if hx.get("went") is False else "planned"
        out.append({"kind": "custom_trip" if t.get("kind") == "custom" else "racing_trip", "section": "racing", "date": t["date"],
                    "title": t.get("destination") or t.get("racecourse"), "status": st, "reason": hx.get("reason"), "cancelled": t.get("cancelled"),
                    "by": hx.get("by") or t.get("driver_name"), "at": hx.get("at"), "weight_kg": hx.get("weight_kg"),
                    "km": (portals._driver_km(t) or {}).get("value"), "standard_km": portals._km(t.get("km_one_way"), t.get("miles_one_way")),
                    "notes": " · ".join(x for x in (t.get("notes"), t.get("driver_note")) if x) or None,
                    "changes": [f"{'Correction: ' if x.get('correction') else ''}{x['detail']} — {x.get('by')}" for x in t.get("history") or []
                                if x.get("id") == hid or x.get("correction") or x["action"] in ("reassign", "cancel", "reinstate", "reschedule", "destination")],
                    "completed": t.get("completed"), "result": (f"{r.get('place') or ('Non-runner' if r.get('non_runner') else '')} — {r.get('race_name') or ''}".strip(" —") if r else None)})
    for (d, course), r in res.items():  # ran with no recorded lorry trip (e.g. before transport was used)
        out.append({"kind": "race_result", "section": "racing", "date": d, "title": course, "status": "result",
                    "result": f"{r.get('place') or ('Non-runner' if r.get('non_runner') else '')} — {r.get('race_name') or ''}".strip(" —")})
    return sorted(out, key=lambda x: (x["date"], x.get("at") or ""), reverse=True)


@router.get("/horses/{hid}/ownership")
async def horse_ownership(hid: str, date: str = "", member: dict = Depends(require_perm("accounts.view"))):
    from ownership import shares_on, hri_owner_on, allocation, owner_status, PLACEHOLDERS
    await get_scoped(member, hid)
    day = date or today_local()
    ow, hri = await shares_on(hid, day), await hri_owner_on(hid, day)
    obs = await find_all("hri_owner_observations", {"horse_id": hid, "owner_key": {"$nin": list(PLACEHOLDERS)}}, proj={"_id": 0, "owner_key": 0}, sort=[("observed_on", -1)], limit=500)
    return {"date": day, "hri_owner": hri, "verified_shares": ow, "allocation": allocation(ow, hri), "owner_status": owner_status(ow, hri), "observations": obs}



@router.get("/horses/{hid}")
async def horse_detail(hid: str, type: str = "", frm: str = "", to: str = "", member: dict = Depends(active_member)):
    h = strip_owner(member, await get_scoped(member, hid))
    q = {"horse_ids": hid}
    if type:
        q["type"] = {"$regex": f"^{re.escape(type)}"}
    if frm or to:
        q["local_date"] = {k: v for k, v in (("$gte", frm), ("$lte", to)) if v}
    h["timeline"] = await find_all("events", q, sort=[("occurred_at", -1)], limit=300)
    from structured_forms import FORMS
    # chat categories kept as their own record (vet board, trot-ups, care...), shown in the horse record sections
    h["structured"] = await find_all("structured_entries", {"horse_id": hid, "type": {"$in": list(FORMS)}, "withdrawn": {"$ne": True}},
                                     proj={"_id": 0}, sort=[("reported_at", -1)], limit=20000)
    from activities import view as act_view
    acts = await find_all("plans", {"horse_ids": hid, "subtype": "activity"}, sort=[("created_at", -1)], limit=100)
    us = await users_by_id({e["created_by"] for e in h["timeline"]} | {(a.get("source") or {}).get("author_id") for a in acts})
    cur = {a["id"]: act_view(a, us) for a in acts}
    for e in h["timeline"]:
        e["actor_name"] = us.get(e["created_by"], {}).get("name")
        a = cur.get((e.get("ref") or {}).get("id"))
        if a:
            e["current_status"] = a["status_label"]
            e["verification"] = a["verified_label"]
    h["activities"] = list(cur.values())
    h["instructions"] = (await find_all("tasks", {"horse_ids": hid, "status": {"$in": ["proposed", "assigned", "acknowledged", "in_progress", "blocked"]}}, sort=[("due_at", 1)])
                          if tasks_enabled() else [])
    h["yard_instructions"] = []
    h["treatments"] = await find_all("treatment_instructions", {"horse_id": hid}, sort=[("created_at", -1)], limit=20000)
    # a withdrawn course that already had doses given stays in the horse's history, marked withdrawn
    wd = await find_all("treatment_instructions", {"horse_id": hid, "withdrawn": True}, sort=[("created_at", -1)])
    given = set(await db.administrations.distinct("instruction_id", {"instruction_id": {"$in": [w["id"] for w in wd]}, "status": "given"})) if wd else set()
    h["treatments"] += [{**w, "withdrawn": False, "message_withdrawn": True, "status": "withdrawn"} for w in wd if w["id"] in given]
    import meds
    await meds.horse_courses(h["treatments"])
    h["administrations"] = await find_all("administrations", {"horse_id": hid}, sort=[("due_at", -1)], limit=20000)
    h["measurements"] = list(reversed(await find_all("measurements", {"horse_id": hid}, sort=[("occurred_at", -1)], limit=20000)))  # oldest first for the graphs
    h["vet"] = await find_all("vet_encounters", {"horse_id": hid}, sort=[("occurred_at", -1)], limit=20000)
    h["vaccinations"] = await find_all("vaccinations", {"horse_id": hid}, sort=[("occurred_at", -1)], limit=20000)
    h["observations"] = await find_all("observations", {"horse_id": hid}, sort=[("occurred_at", -1)], limit=20000)
    h["services"] = await find_all("service_requests", {"horse_id": hid}, sort=[("created_at", -1)], limit=20000)
    h["movements"] = await find_all("movements", {"horse_id": hid}, sort=[("actual_at", -1)], limit=20000)
    h["racing"] = await find_all("race_entries", {"horse_id": hid}, limit=20000)
    from structured import annotate, SECTION
    await annotate(hid, h["structured"] + h["measurements"] + h["observations"])
    h["sections"] = SECTION
    races = {r["id"]: r for r in await find_all("races", {"id": {"$in": [e.get("race_id") for e in h["racing"]]}, "date": {"$gte": today_local()}})}
    nxt = sorted([(races[e["race_id"]]["date"], e) for e in h["racing"] if e.get("race_id") in races and e.get("status") not in ("withdrawn", "non_runner")], key=lambda x: x[0])
    h["next_race"] = {"date": nxt[0][0], "course": races[nxt[0][1]["race_id"]].get("course"), "status": nxt[0][1].get("status")} if nxt else None
    h["plans"] = await find_all("plans", {"horse_id": hid}, sort=[("occurred_at", -1)])
    h["documents"] = await find_all("attachments", {"horse_ids": hid}, proj={"_id": 0, "path": 0})
    h["work"] = await horse_work(hid)
    h["assigned_staff"] = await find_all("staff_assignments", {"barn_id": h.get("barn_id"), "end_date": None})
    us = await users_by_id({a["user_id"] for a in h["assigned_staff"]})
    for a in h["assigned_staff"]:
        a["name"] = us.get(a["user_id"], {}).get("name")
    return h


class HorseIn(BaseModel):
    name: str = ""
    stable_name: str = ""
    aliases: list[str] = []
    unnamed_id: str = ""
    external_yardman_id: str = ""
    sex: str = ""
    date_of_birth: str = ""
    barn_id: str = ""
    microchip: str = ""
    passport_no: str = ""
    monitoring: list[str] = []


@router.post("/horses")
async def create_horse(body: HorseIn, member: dict = Depends(require_perm("horses.manage"))):
    if not body.name and not body.unnamed_id:
        raise HTTPException(400, "Registered name or unnamed identifier required")
    if body.external_yardman_id and await db.horses.find_one({"external_yardman_id": body.external_yardman_id}):
        raise HTTPException(409, "External Yardman ID already used")
    h = base_doc(member["user_id"], **body.model_dump(), status="active", location={"type": "yard", "label": "Knockeen (home)"},
                 external_id_verified=False)
    h["name"] = h["name"] or h["unnamed_id"]
    await db.horses.insert_one(h)
    await record_event(member["user_id"], "horse.arrived", [h["id"]], now_iso(), f"Added to register: {h['name']}", ref={"collection": "horses", "id": h["id"]})
    await audit(member["user_id"], "horse.create", "horse", h["id"])
    return clean(h)


@router.patch("/horses/{hid}")
async def update_horse(hid: str, body: dict, member: dict = Depends(require_perm("horses.manage"))):
    ch = {k: v for k, v in body.items() if k in HorseIn.model_fields}
    if "barn_id" in ch:
        await db.horse_barn_history.insert_one({"id": uid(), "horse_id": hid, "barn_id": ch["barn_id"], "from": today_local(), "by": member["user_id"]})
    out = await update_versioned("horses", hid, body.get("version"), ch, member["user_id"])
    await audit(member["user_id"], "horse.update", "horse", hid, {"fields": list(ch)})
    return out


@router.post("/horses/{hid}/status")
async def horse_status(hid: str, body: dict, member: dict = Depends(require_perm("horses.manage"))):
    st = body.get("status")
    if st not in ("active", "departed", "archived"):
        raise HTTPException(400, "Invalid status")
    out = await update_versioned("horses", hid, None, {"status": st}, member["user_id"])
    await record_event(member["user_id"], f"horse.{st}", [hid], body.get("at") or now_iso(), f"Status: {st} {body.get('reason', '')}", ref={"collection": "horses", "id": hid})
    return out


@router.post("/horses/merge-requests")
async def merge_request(body: dict, member: dict = Depends(require_perm("horses.manage"))):
    r = base_doc(member["user_id"], keep_id=body["keep_id"], merge_id=body["merge_id"], reason=body.get("reason", ""), status="pending")
    await db.merge_requests.insert_one(r)
    return clean(r)


@router.get("/horses/merge-requests/list")
async def merge_list(member: dict = Depends(require_perm("horses.manage", "horses.merge_approve"))):
    rows = await find_all("merge_requests", {}, sort=[("created_at", -1)])
    hs = await horses_by_id({x for r in rows for x in (r["keep_id"], r["merge_id"])})
    for r in rows:
        r["keep_name"], r["merge_name"] = hs.get(r["keep_id"], {}).get("name"), hs.get(r["merge_id"], {}).get("name")
    return rows


@router.post("/horses/merge-requests/{rid}/approve")
async def merge_approve(rid: str, member: dict = Depends(require_perm("horses.merge_approve"))):
    r = await db.merge_requests.find_one({"id": rid, "status": "pending"}, {"_id": 0})
    if not r:
        raise HTTPException(404, "Not found")
    keep, gone = r["keep_id"], r["merge_id"]
    g = await db.horses.find_one({"id": gone}, {"_id": 0})
    await db.horses.update_one({"id": keep}, {"$addToSet": {"aliases": {"$each": [g["name"]] + (g.get("aliases") or [])}, "merged_ids": gone}})
    for coll, field in [("events", "horse_ids"), ("tasks", "horse_ids")]:
        await db[coll].update_many({field: gone}, {"$set": {f"{field}.$": keep}})
    for coll in ("treatment_instructions", "administrations", "measurements", "service_requests", "charge_candidates", "observations", "race_entries"):
        await db[coll].update_many({"horse_id": gone}, {"$set": {"horse_id": keep, "merged_from": gone}})
    await db.horses.update_one({"id": gone}, {"$set": {"status": "archived", "merged_into": keep}})
    await db.merge_requests.update_one({"id": rid}, {"$set": {"status": "approved", "approved_by": member["user_id"], "approved_at": now_iso()}})
    await audit(member["user_id"], "horse.merge", "horse", keep, {"merged": gone})
    return {"ok": True}


# ---------------- roster import (CSV, dry run, idempotent commit) ----------------
COLS = ["name", "stable_name", "aliases", "external_yardman_id", "sex", "date_of_birth", "barn_id", "unnamed_id"]


async def validate_roster(raw: bytes):
    text = raw.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    existing = await find_all("horses", {}, proj={"_id": 0, "id": 1, "name": 1, "external_yardman_id": 1})
    names = {_norm(h["name"]): h for h in existing}
    ext = {h.get("external_yardman_id"): h for h in existing if h.get("external_yardman_id")}
    barns = {b["id"] for b in await find_all("barns", {})}
    seen_names, seen_ext, report = set(), set(), []
    for i, r in enumerate(rows, 2):
        errs, warns = [], []
        n = _norm(r.get("name") or r.get("unnamed_id") or "")
        if not n:
            errs.append("missing name/unnamed identifier")
        e = (r.get("external_yardman_id") or "").strip()
        if e and not YM_ID.match(e):
            errs.append(f"invalid Yardman ID '{e}' (expected YM + digits)")
        if e and (e in ext or e in seen_ext):
            errs.append(f"duplicate Yardman ID {e}")
        if n in seen_names:
            errs.append("duplicate row in file")
        if n in names:
            warns.append(f"matches existing horse '{names[n]['name']}' — will be skipped unless reconciled")
        if r.get("barn_id") and r["barn_id"] not in barns:
            errs.append(f"unknown barn {r['barn_id']}")
        seen_names.add(n)
        seen_ext.add(e)
        report.append({"row": i, "data": {k: r.get(k, "") for k in COLS}, "errors": errs, "warnings": warns,
                       "action": "error" if errs else ("skip_existing" if n in names else "create")})
    return report, sha256(raw)


@router.post("/imports/roster/dry-run")
async def roster_dry(file: UploadFile = File(...), member: dict = Depends(require_perm("import.roster"))):
    raw = await file.read()
    report, checksum = await validate_roster(raw)
    b = {"id": uid(), "kind": "roster", "checksum": checksum, "filename": file.filename, "created_at": now_iso(), "created_by": member["user_id"],
         "status": "dry_run", "report": report, "summary": {a: sum(1 for r in report if r["action"] == a) for a in ("create", "skip_existing", "error")}}
    await db.import_batches.insert_one(b)
    return clean(b)


@router.post("/imports/roster/{bid}/commit")
async def roster_commit(bid: str, member: dict = Depends(require_perm("import.roster"))):
    b = await db.import_batches.find_one_and_update({"id": bid, "status": "dry_run"}, {"$set": {"status": "committing"}}, projection={"_id": 0})
    if not b:
        raise HTTPException(409, "Batch not found or already committed")
    if await db.import_batches.find_one({"checksum": b["checksum"], "status": "committed"}):
        await db.import_batches.update_one({"id": bid}, {"$set": {"status": "dry_run"}})
        raise HTTPException(409, "This file has already been imported")
    from pymongo.errors import DuplicateKeyError
    try:
        await db.import_batches.update_one({"id": bid}, {"$set": {"committed_checksum": b["checksum"]}})
    except DuplicateKeyError:
        await db.import_batches.update_one({"id": bid}, {"$set": {"status": "dry_run"}})
        raise HTTPException(409, "This file is being or has been imported")
    created = 0
    for r in b["report"]:
        if r["action"] != "create":
            continue
        d = r["data"]
        h = base_doc(member["user_id"], name=d["name"] or d["unnamed_id"], stable_name=d["stable_name"], unnamed_id=d["unnamed_id"],
                     aliases=[a.strip() for a in (d["aliases"] or "").split(";") if a.strip()], external_yardman_id=d["external_yardman_id"],
                     external_id_verified=False, sex=d["sex"], date_of_birth=d["date_of_birth"], barn_id=d["barn_id"], status="active",
                     location={"type": "yard", "label": "Knockeen (home)"}, import_batch_id=bid, monitoring=[])
        await db.horses.insert_one(h)
        created += 1
    await db.import_batches.update_one({"id": bid}, {"$set": {"status": "committed", "committed_at": now_iso(), "created": created}})
    await audit(member["user_id"], "import.roster.commit", "import_batch", bid, {"created": created})
    return {"created": created}


@router.get("/imports")
async def imports(member: dict = Depends(require_perm("import.roster"))):
    return await find_all("import_batches", {}, sort=[("created_at", -1)], proj={"_id": 0, "report": 0})
