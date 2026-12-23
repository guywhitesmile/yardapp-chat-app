"""Supplier notifications (work requested / moved / cancelled) and the end-of-day reminders and Henry's summary.
Built on notify.notify: an inbox item always, push where the person has a device; quiet hours hold push; never claims delivery."""
import os
import hmac
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, now_iso, find_all, today_local, log, get_config, CURRENT_ENV, active_member
import notify

router = APIRouter(prefix="/api")
SYSTEM = {"user_id": "system", "role": "trainer", "name": "YardApp", "extra_roles": []}
# who does each kind of work: the supplier team, never the whole yard
TEAM = {"vet": ["visiting_vet"], "farriery": ["farrier"], "clipping": ["clipper"], "chiropractor": ["chiropractor"], "physio": ["physio"], "transport": ["driver"]}
PORTAL = {"vet": "vet", "farriery": "farrier", "clipping": "clipping", "chiropractor": "chiropractor", "physio": "physio", "transport": "transport"}
WORD = {"vet": "vet", "farriery": "farrier", "clipping": "clipping", "chiropractor": "chiropractor", "physio": "physio", "transport": "transport"}
DEFAULTS = {"enabled": True, "reminders_at": "16:00", "summary_at": "17:30"}


async def cfg() -> dict:
    return {**DEFAULTS, **(await get_config("ops_notifications", {}) or {})}


async def team(category: str) -> list:
    roles = TEAM.get(category) or []
    return [u["user_id"] for u in await find_all("users", {"$or": [{"role": {"$in": roles}}, {"extra_roles": {"$in": roles}}], "active": {"$ne": False}},
                                                 proj={"_id": 0, "user_id": 1}, limit=200)] if roles else []


def _link(category: str, day: str) -> str:
    return f"/portal/{PORTAL[category]}?date={day}"


async def _send_group(category: str, day: str, title: str, lines: list, key: str, actor_id: str | None):
    if not lines or not (await cfg())["enabled"]:
        return 0
    n = 0
    body = "; ".join(lines[:6]) + (f" and {len(lines) - 6} more" if len(lines) > 6 else "")
    for u in await team(category):
        if u == actor_id:
            continue
        if await notify.notify(u, title, body, _link(category, day), urgent=False, dedupe_key=f"{key}:{u}", kind="work"):
            n += 1
    return n


async def work_requested(message_id: str, member: dict):
    """One combined notification per supplier team for everything a single chat entry asked for or cancelled (five horses = one alert)."""
    try:
        from core import horses_by_id
        new = await find_all("plans", {"source.message_id": message_id, "withdrawn": {"$ne": True}}, limit=200)
        stopped = await find_all("plans", {"history.source.message_id": message_id, "status": "cancelled", "source.message_id": {"$ne": message_id}}, limit=200)
        hs = await horses_by_id({h for p in new + stopped for h in p.get("horse_ids") or []})
        groups = {}
        for p, verb in [(p, "cancelled" if p.get("status") == "cancelled" else "requested") for p in new if p.get("status") in ("planned", "cancelled")] + [(p, "cancelled") for p in stopped]:
            if p.get("category") in TEAM:
                groups.setdefault((p["category"], verb, p.get("planned_date") or today_local()), []).append(
                    f"{', '.join(hs.get(h, {}).get('name', '?') for h in p.get('horse_ids') or [])}: {(p.get('text') or '').split(' · ')[0]}")
        for (cat, verb, day), lines in groups.items():
            await _send_group(cat, day, f"{WORD[cat].capitalize()} work {verb} for {day}", lines, f"req:{message_id}:{cat}:{verb}", member["user_id"])
    except Exception as e:
        log.error("work_requested %s: %s", message_id, e)


async def work_changed(op_id: str, action: str, horse_ids: list, member: dict, new_date: str | None):
    try:
        op = await db.operations.find_one({"id": op_id}, {"_id": 0, "category": 1, "title": 1, "occurred_date": 1, "outcomes": 1})
        if not op or op.get("category") not in TEAM:
            return
        from core import horses_by_id
        hs = await horses_by_id(horse_ids)
        names = ", ".join(hs.get(h, {}).get("name", "?") for h in horse_ids)
        verb = {"reschedule": f"moved to {new_date}", "cancel": "cancelled", "not_done": "recorded as not done", "reopen": "reopened (completion corrected)"}[action]
        day = new_date or op.get("occurred_date") or today_local()
        await _send_group(op["category"], day, f"{WORD[op['category']].capitalize()} work {verb}", [f"{names}: {op.get('title')}"],
                          f"chg:{op_id}:{len(op.get('outcomes') or [])}", member["user_id"])
    except Exception as e:
        log.error("work_changed %s: %s", op_id, e)


# ---------- end of day ----------
async def outstanding(day: str, member: dict | None = None) -> dict:
    """What is still open on THIS day only (never earlier days): per category rows, unconfirmed medication, unconfirmed travel."""
    import ledger
    import meds
    member = member or SYSTEM
    d = await ledger.dailies2(day, member)
    out = {"work": {}, "pending": {}, "meds": [], "transport": [], "_groups": {}}
    for g, rows in d["groups"].items():
        for r in rows:
            cat = r.get("category")
            if cat not in TEAM or r.get("moved_to") or r.get("portal_done"):
                continue
            out["_groups"][cat] = g
            if r.get("portal_pending"):
                out["pending"].setdefault(cat, []).append(r)  # legitimately waiting for results: never "do it again"
            elif r["state"] in ("planned", "rescheduled", "unconfirmed"):
                out["work"].setdefault(cat, []).append(r)
    m = await meds.meds_day(day, member)
    out["meds"] = [r for s in m.get("sections") or [] for r in s.get("rows") or [] if r.get("state") in ("due", "not_confirmed")]
    for t in d.get("trips") or []:
        if any(h.get("went") is None for h in (t.get("horses") or {}).values()) if isinstance(t.get("horses"), dict) else False:
            out["transport"].append(t)
    return out


def _names(rows: list) -> str:
    return ", ".join(sorted({n for r in rows for n in (r.get("horses") or ([r["horse"]["name"]] if isinstance(r.get("horse"), dict) else [])) if n}))[:160]


async def send_reminders(day: str | None = None) -> dict:
    """16:00: each person gets ONE reminder covering only the work their roles are responsible for; nothing if nothing is open."""
    day = day or today_local()
    o = await outstanding(day)
    per_user = {}
    for cat, rows in o["work"].items():
        for u in await team(cat):
            per_user.setdefault(u, []).append(f"{len(rows)} {WORD[cat]} job{'s' if len(rows) != 1 else ''} open ({_names(rows)})")
    for cat, rows in o["pending"].items():
        for u in await team(cat):
            per_user.setdefault(u, []).append(f"results still to add for {_names(rows)}")
    if o["transport"]:
        for u in await team("transport"):
            per_user.setdefault(u, []).append(f"{len(o['transport'])} trip{'s' if len(o['transport']) != 1 else ''} not confirmed")
    if o["meds"]:
        from core import PERMS
        roles = sorted(PERMS["meds.confirm"])
        for u in await find_all("users", {"$or": [{"role": {"$in": roles}}, {"extra_roles": {"$in": roles}}], "active": {"$ne": False}}, proj={"_id": 0, "user_id": 1}, limit=500):
            per_user.setdefault(u["user_id"], []).append(f"{len(o['meds'])} medication dose{'s' if len(o['meds']) != 1 else ''} not confirmed ({_names(o['meds'])})")
    sent = 0
    for u, lines in per_user.items():
        if await notify.notify(u, "Still open today", "; ".join(lines), f"/dailies?date={day}", dedupe_key=f"remind:{day}:{u}", kind="reminder"):
            sent += 1
    return {"day": day, "recipients": sent, "people": len(per_user)}


async def send_summary(day: str | None = None) -> dict:
    """17:30: Henry gets one short summary of today's unresolved exceptions, only if there are any."""
    day = day or today_local()
    o = await outstanding(day)
    ai = await db.intelligence_suggestions.count_documents({"status": "open", "day": day})
    parts = [f"{len(rows)} {WORD[c]} open" for c, rows in o["work"].items()] + ([f"{len(o['meds'])} medication not confirmed"] if o["meds"] else []) \
        + ([f"{len(o['transport'])} trips not confirmed"] if o["transport"] else []) + ([f"{ai} AI finding{'s' if ai != 1 else ''} to check"] if ai else [])
    if not parts:
        return {"day": day, "sent": 0, "reason": "nothing outstanding"}
    sent = 0
    for u in await find_all("users", {"$or": [{"role": "trainer"}, {"extra_roles": "trainer"}], "active": {"$ne": False}}, proj={"_id": 0, "user_id": 1}, limit=20):
        if await notify.notify(u["user_id"], "Today's exceptions", "; ".join(parts), f"/dailies?date={day}", dedupe_key=f"summary:{day}:{u['user_id']}", kind="summary"):
            sent += 1
    return {"day": day, "sent": sent, "parts": parts}


async def still_relevant(n: dict) -> bool:
    """Checked again just before a held reminder is pushed: once everything is resolved, it is not sent."""
    if n.get("kind") not in ("reminder", "summary"):
        return True
    day = (n.get("dedupe_key") or "").split(":")[1] if ":" in (n.get("dedupe_key") or "") else today_local()
    o = await outstanding(day)
    return bool(o["work"] or o["pending"] or o["meds"] or o["transport"])


async def _cron(request: Request, kind: str, fn):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    if not expected or not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
        raise HTTPException(401, "Unauthorised")
    CURRENT_ENV.set("main")
    run_id = request.headers.get("x-webhook-id") or f"{kind}:{today_local()}"
    if await db.cron_runs.find_one({"run_id": run_id}):
        return {"duplicate": True}
    await db.cron_runs.insert_one({"run_id": run_id, "kind": kind, "at": now_iso(), "status": "queued"})

    async def work():
        try:
            r = await fn()
            await db.cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "done", "result": r, "done_at": now_iso()}})
        except Exception as e:
            log.error("%s cron: %s", kind, e)
            await db.cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "failed", "error": str(e)[:200]}})
    asyncio.create_task(work())
    return {"accepted": True}


@router.get("/portal/changes")
@router.get("/changes")
async def changes(member: dict = Depends(active_member)):
    """The time of the latest saved change anywhere: open screens reload only when it moves (a cheap indexed lookup)."""
    e = await db.events.find_one({}, {"_id": 0, "recorded_at": 1}, sort=[("recorded_at", -1)])
    return {"v": (e or {}).get("recorded_at")}


@router.get("/dailies/attention")
async def day_attention(date: str = "", member: dict = Depends(active_member)):
    """The Requires Attention dropdown for ONE day: confirmed exceptions first, then possible AI findings (not counted twice).
    Today's work is flagged only once the reminder time has passed; a past day keeps its own unresolved items."""
    from portals import _day
    from core import TZ, now_dt, has_perm
    day = _day(date)
    today = today_local()
    late = day < today or (day == today and now_dt().astimezone(TZ).strftime("%H:%M") >= (await cfg())["reminders_at"])  # a future day is never overdue
    o = await outstanding(day, member)
    cats = []
    if o["meds"] and (day < today or late):
        cats.append({"key": "meds", "label": "Medication administrations unconfirmed", "tone": "red", "link": f"/dailies/c/treatments?date={day}",
                     "items": [{"title": r["horse"]["name"], "line": r.get("product") or "", "id": r.get("row_key")} for r in o["meds"]]})
    for cat, rows in o["pending"].items():
        cats.append({"key": f"pending-{cat}", "label": f"{WORD[cat].capitalize()} results outstanding", "tone": "neutral", "link": f"/dailies/c/{o['_groups'][cat]}?date={day}",
                     "items": [{"title": ", ".join(filter(None, r["horses"])), "line": r["title"], "id": r["row_id"], "op_id": r["op_id"]} for r in rows]})
    if late:
        for cat, rows in o["work"].items():
            cats.append({"key": f"work-{cat}", "label": f"{WORD[cat].capitalize()} requests {'overdue' if day < today else 'still open'}", "tone": "red",
                         "link": f"/dailies/c/{o['_groups'][cat]}?date={day}",
                         "items": [{"title": ", ".join(filter(None, r["horses"])), "line": r["title"], "id": r["row_id"], "op_id": r["op_id"]} for r in rows]})
    if o["transport"] and late:
        cats.append({"key": "transport", "label": "Travel not confirmed", "tone": "red", "link": f"/dailies/c/racing_movements?date={day}",
                     "items": [{"title": t.get("racecourse"), "line": "Horses not ticked as went / didn't go", "id": t.get("id")} for t in o["transport"]]})
    if day == today:
        import activities
        from core import local_date

        def q_day(q):
            a = q.get("activity") or {}
            return a.get("planned_date") or (q.get("op") or {}).get("occurred_date") or local_date((q.get("plain") or {}).get("at") or (q.get("proposal") or {}).get("created_at") or now_dt().isoformat())
        qs = [q for q in await activities.attention(member) if q_day(q) == day]  # only this day's questions
        if qs:
            cats.append({"key": "questions", "label": "Questions from the chats", "tone": "red", "link": f"/dailies/attention?date={day}",
                         "items": [{"title": ", ".join((q.get("plain") or {}).get("horses") or (q.get("activity") or {}).get("horse_names") or []) or "Question",
                                    "line": (q.get("plain") or {}).get("understood") or q.get("reason") or (q.get("activity") or {}).get("title") or "", "id": str(i)} for i, q in enumerate(qs)]})
    if has_perm(member, "meds.manage"):
        import intelligence
        covered = {(h, c) for c, rows in o["work"].items() for r in rows for h in r.get("horse_ids") or []} | \
                  {(h, c) for c, rows in o["pending"].items() for r in rows for h in r.get("horse_ids") or []}
        ai = [s for s in await intelligence.suggestions("open", day, member) if (s.get("horse_id"), {"veterinary": "vet", "farrier": "farriery"}.get(s["category"], s["category"])) not in covered]
        if ai:
            cats.append({"key": "ai", "label": "Possible gaps found in the chats (AI)", "tone": "ai", "link": f"/dailies/attention?date={day}",
                         "items": [{"title": s.get("horse_name") or s.get("horse_mention") or "Unknown horse", "line": s["summary"], "id": s["fp"]} for s in ai]})
    return {"date": day, "count": sum(len(c["items"]) for c in cats if c["tone"] != "neutral"), "pending": sum(len(c["items"]) for c in cats if c["tone"] == "neutral"),
            "categories": cats}


@router.post("/cron/reminders")
async def cron_reminders(request: Request):
    return await _cron(request, "reminders", send_reminders)


@router.post("/cron/henry-summary")
async def cron_summary(request: Request):
    return await _cron(request, "henry_summary", send_summary)
