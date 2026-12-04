from fastapi import APIRouter, Depends

from core import (db, uid, now_iso, find_all, active_member, has_perm, day_bounds, horses_by_id, users_by_id, allowed_horse_ids,
                  today_local, local_fmt, tasks_enabled)
from accounts import decorate as dec_charges, totals, OUTSTANDING
from activities import view as act_view

router = APIRouter(prefix="/api")
CATEGORIES = ["instructions", "vet", "treatments", "exercise", "temperatures", "weights", "clipping", "farriery", "observations", "movements",
              "racing_travel", "feed", "general", "exceptions", "accounts"]
LABELS = {"instructions": "Staff tasks", "treatments": "Treatments & medication", "temperatures": "Temperatures", "weights": "Weights",
          "vet": "Veterinary", "exercise": "Exercise", "clipping": "Clipping", "farriery": "Farriery", "observations": "Injuries & observations",
          "movements": "Horse movements", "racing_travel": "Racing & travel", "feed": "Feed & supplements", "general": "Other yard activity",
          "exceptions": "Exceptions", "accounts": "Accounts"}
SERVICE_CAT = {"clipping": "clipping", "farrier": "farriery", "chiropractor": "vet"}


def row(kind, title, status, horse=None, at=None, ref=None, planned=False, updated_at=None, detail="", verification=None, time=None):
    return {"kind": kind, "title": title, "status": status, "horse": horse, "at": at, "time": time if time is not None else (local_fmt(at)[-5:] if at else ""),
            "ref": ref or {}, "planned": planned, "updated_at": updated_at, "detail": detail, "verification": verification}


@router.get("/dailies")
async def dailies(date: str = "", barn: str = "", member: dict = Depends(active_member)):
    day = date or today_local()
    s, e = day_bounds(day)
    allowed = await allowed_horse_ids(member)
    if barn:
        bh = {h["id"] for h in await find_all("horses", {"barn_id": barn}, proj={"_id": 0, "id": 1}, limit=5000)}
        allowed = bh if allowed is None else allowed & bh
    hq = (lambda f: {f: {"$in": list(allowed)}}) if allowed is not None else (lambda f: {})
    cats = {c: [] for c in CATEGORIES}
    tasks = (await find_all("tasks", {"due_at": {"$gte": s, "$lt": e}, "kind": {"$ne": "administration"}, "personal": {"$ne": True}, **hq("horse_ids")},
                            sort=[("due_at", 1)])) if tasks_enabled() else []
    instr = await find_all("plans", {"subtype": "activity", "day_keys": day, **hq("horse_ids")}, sort=[("planned_for", 1)])
    adms = await find_all("administrations", {"local_date": day, **hq("horse_id")}, sort=[("due_at", 1)])
    meas = await find_all("measurements", {"local_date": day, **hq("horse_id")}, sort=[("occurred_at", 1)])
    evs = await find_all("events", {"local_date": day, **hq("horse_ids")}, sort=[("occurred_at", 1)], limit=2000)
    hids = {h for t in tasks for h in t.get("horse_ids", [])} | {h for p_ in instr for h in p_.get("horse_ids") or []} | {a["horse_id"] for a in adms} | {m["horse_id"] for m in meas} | {h for x in evs for h in x.get("horse_ids", [])}
    hs = await horses_by_id(hids)
    hn = lambda i: {"id": i, "name": hs.get(i, {}).get("name", "?")} if i else None
    us = await users_by_id({t.get("assignee_id") for t in tasks if t.get("assignee_id")})
    now = now_iso()
    for t in tasks:
        st = t["status"] if not (t["status"] in ("assigned", "acknowledged", "in_progress", "proposed") and t["due_at"] < now) else "overdue"
        cats["instructions"].append(row("task", t["title"], st, hn((t.get("horse_ids") or [None])[0]), t["due_at"], {"task_id": t["id"]},
                                        planned=t["status"] != "completed", updated_at=t["updated_at"],
                                        detail=f"→ {us.get(t.get('assignee_id'), {}).get('name', 'unassigned')}"))
        if st in ("overdue", "blocked"):
            cats["exceptions"].append(row("task", f"{st.upper()}: {t['title']}", st, hn((t.get("horse_ids") or [None])[0]), t["due_at"], {"task_id": t["id"]},
                                          detail=t.get("blocked_reason", "")))
    us_src = await users_by_id({(p_.get("source") or {}).get("author_id") for p_ in instr} | {p_.get("verified_by") for p_ in instr}
                               | {(p_.get("completion_source") or {}).get("author_id") for p_ in instr})
    for p_ in instr:
        v = act_view(p_, us_src, day)
        names = ", ".join(hs.get(h, {}).get("name", "?") for h in p_.get("horse_ids") or [])
        who = v["reported_by"] or "chat"
        det = (names + " · " if len(p_.get("horse_ids") or []) > 1 else "") + (
            f"verified by {us_src.get(p_.get('verified_by'), {}).get('name', '?')}" if v["verified_label"] == "verified" else f"reported by {who} in chat")
        if not p_.get("time_specified") and p_.get("planned_date"):
            det += " · no time given"
        at = p_.get("completed_at") if p_["status"] in ("reported_completed", "verified_completed") else p_.get("planned_for")
        cat = p_.get("category") if p_.get("category") in cats else "general"
        cats[cat].append(row("activity", p_["text"], v["effective_status"], hn((p_.get("horse_ids") or [None])[0]), at or p_["created_at"],
                             {"activity_id": p_["id"], "message_id": (p_.get("source") or {}).get("message_id")},
                             planned=v["effective_status"] in ("planned", "rescheduled"), updated_at=p_.get("updated_at"), detail=det,
                             verification=v["verified_label"], time=local_fmt(at)[-5:] if at else ""))
    for a in adms:
        st = a["status"]
        if st == "due" and a["due_at"] < now:
            st = "missed_unconfirmed"
        det = f"planned {a['planned_dose']}{a['unit']} {a['route']}"
        if a.get("actual_dose"):
            det = f"given {a['actual_dose']}{a.get('actual_unit', '')} {a.get('actual_route', '')} at {local_fmt(a.get('administered_at'))[-5:]}"
        cats["treatments"].append(row("administration", a["product"], st, hn(a["horse_id"]), a["due_at"], {"administration_id": a["id"]},
                                      planned=st == "due", updated_at=a["updated_at"], detail=det + (f" — {a['reason']}" if a.get("reason") else "")))
        if st in ("missed_unconfirmed", "omitted", "refused", "held"):
            cats["exceptions"].append(row("administration", f"{a['product']}: {st.replace('_', ' ')}", st, hn(a["horse_id"]), a["due_at"], {"administration_id": a["id"]}))
    for m in meas:
        key = "temperatures" if m["type"] == "temperature" else "weights"
        cats[key].append(row("measurement", f"{m['value']}{m['unit']}", "flag" if m.get("flag") else "recorded", hn(m["horse_id"]), m["occurred_at"],
                             {"measurement_id": m["id"]}, updated_at=m["updated_at"], detail=m.get("flag") or ""))
    if day <= today_local():
        mon = await find_all("horses", {"monitoring": "temperature", "status": "active", **({"id": {"$in": list(allowed)}} if allowed is not None else {})},
                             proj={"_id": 0, "id": 1, "name": 1})
        have = {m["horse_id"] for m in meas if m["type"] == "temperature"}
        for h in mon:
            if h["id"] not in have:
                cats["temperatures"].append(row("missing", "No reading recorded", "missing", {"id": h["id"], "name": h["name"]}))
    em = {"vet_encounters": "vet", "vaccinations": "vet", "observations": "observations", "movement": "movements", "horse": "movements",
          "racing": "racing_travel", "plans": "exercise", "requests": "general"}
    for x in evs:
        if x["type"].startswith(("task.", "administration.", "measurement.", "treatment.", "activity.")) or (x.get("ref") or {}).get("subtype") in ("instruction", "activity"):
            if x["type"] == "treatment.instructed":
                cats["treatments"].append(row("event", x["summary"], x["status"], hn((x["horse_ids"] or [None])[0]), x["occurred_at"], {"event_id": x["id"]},
                                              planned=True, updated_at=x["updated_at"]))
            continue
        c = SERVICE_CAT.get(x["type"].split(".")[1], "general") if x["type"].startswith("service.") and "." in x["type"] else em.get(x["type"].split(".")[0])
        if c:
            cats[c].append(row("event", x["summary"], x["status"], hn((x["horse_ids"] or [None])[0]), x["occurred_at"], {"event_id": x["id"], **x.get("ref", {})},
                               planned=x["status"] == "planned", updated_at=x["updated_at"]))
    trips = await find_all("trips", {"$or": [{"depart_at": {"$gte": s, "$lt": e}}, {"return_at": {"$gte": s, "$lt": e}}]})
    for t in trips:
        cats["racing_travel"].append(row("trip", t["name"], t["status"], None, t.get("depart_at"), {"trip_id": t["id"]}, planned=t["status"] == "planned",
                                         updated_at=t["updated_at"], detail=f"{len(t.get('horse_ids', []))} horses"))
    acc = None
    if has_perm(member, "accounts.view"):
        day_rows = await dec_charges(member, await find_all("charge_candidates", {"service_date": day}, sort=[("created_at", 1)]))
        pend = [r for r in day_rows if r["status"] in OUTSTANDING]
        out_all = await db.charge_candidates.count_documents({"status": {"$in": OUTSTANDING}})
        chats = await dec_charges(member, await find_all("charge_candidates", {"from_chat": True, "status": {"$in": OUTSTANDING}}, sort=[("created_at", -1)]))
        chat_ids = {r["id"] for r in chats}
        day_rows = [r for r in day_rows if r["id"] not in chat_ids]
        pend = [r for r in day_rows if r["status"] in OUTSTANDING]
        acc = {"rows": day_rows, "pending": totals(pend), "to_check": totals(chats), "all_outstanding_count": out_all, "from_chats": chats}
    cats.pop("accounts")
    if not tasks_enabled():
        cats.pop("instructions")
    review = await db.diary_reviews.find_one({"user_id": member["user_id"], "date": day}, {"_id": 0}, sort=[("reviewed_at", -1)])
    last = review["reviewed_at"] if review else None
    for rows_ in cats.values():
        for r in rows_:
            r["changed_since_review"] = bool(last and r.get("updated_at") and r["updated_at"] > last)
    if acc:
        for r in acc["rows"]:
            r["changed_since_review"] = bool(last and r.get("updated_at", "") > last)
    prefs = await db.diary_prefs.find_one({"user_id": member["user_id"]}, {"_id": 0}) or {}
    order = [k for k in (prefs.get("order") or []) if k in CATEGORIES]
    order += [k for k in CATEGORIES if k not in order]
    hidden = set(prefs.get("hidden") or []) | ({"general"} if not cats.get("general") else set())
    snaps = await find_all("diary_reviews", {"date": day}, sort=[("reviewed_at", -1)], limit=20, proj={"_id": 0, "items": 0})
    return {"date": day, "categories": [{"key": k, "label": LABELS[k], "rows": cats[k]} for k in order if k in cats and k not in hidden],
            "accounts": acc if "accounts" not in hidden else None, "last_review": last, "reviews": snaps, "labels": LABELS, "prefs": prefs,
            "personal": (await find_all("tasks", {"personal": True, "requester_id": member["user_id"], "due_at": {"$gte": s, "$lt": e}})) if tasks_enabled() else []}


@router.post("/dailies/review")
async def review(body: dict, member: dict = Depends(active_member)):
    day = body.get("date") or today_local()
    d = await dailies(day, body.get("barn", ""), member)
    items = {f"{r['kind']}:{list(r['ref'].values())[0] if r['ref'] else r['title']}": r.get("status") for c in d["categories"] for r in c["rows"]}
    prev = await db.diary_reviews.count_documents({"date": day})
    snap = {"id": uid(), "user_id": member["user_id"], "user_name": member["name"], "date": day, "reviewed_at": now_iso(), "items": items,
            "version": prev + 1, "late": day < today_local()}
    await db.diary_reviews.insert_one(snap)
    return {"ok": True, "version": snap["version"]}


@router.put("/dailies/prefs")
async def prefs(body: dict, member: dict = Depends(active_member)):
    p = {"order": [c for c in body.get("order", CATEGORIES) if c in CATEGORIES], "hidden": [c for c in body.get("hidden", []) if c in CATEGORIES],
         "barn": body.get("barn", "")}
    await db.diary_prefs.update_one({"user_id": member["user_id"]}, {"$set": {**p, "user_id": member["user_id"]}}, upsert=True)
    return p
