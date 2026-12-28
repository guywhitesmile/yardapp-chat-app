"""Supplier notifications (work requested / moved / cancelled) and the end-of-day reminders and Henry's summary.
Built on notify.notify: an inbox item always, push where the person has a device; quiet hours hold push; never claims delivery."""
import os
import re
import hmac
import asyncio
from datetime import date as _date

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


async def _send_group(category: str, day: str, title: str, lines: list, key: str, actor_id: str | None, only: set | None = None):
    if not lines or not (await cfg())["enabled"]:
        return 0
    n = 0
    body = "; ".join(lines[:6]) + (f" and {len(lines) - 6} more" if len(lines) > 6 else "")
    us = await team(category)
    if category == "transport" and only:  # a journey assigned to an employee without the Driver role: they hear about that journey only
        us += [u["user_id"] for u in await find_all("users", {"user_id": {"$in": sorted(i for i in only if i and i not in us)}, "active": {"$ne": False}, "role": {"$nin": ["pending"]}},
                                                    proj={"_id": 0, "user_id": 1}, limit=50)]
    for u in us:
        if u == actor_id or (only is not None and u not in only):  # only the assigned people, still within the team (active, right role)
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
        changed = [p for p in await find_all("plans", {"history.source.message_id": message_id, "status": "planned", "source.message_id": {"$ne": message_id}, "withdrawn": {"$ne": True}}, limit=200)
                   if not any((h.get("source") or {}).get("message_id") == message_id and h.get("status_text") == "Result pending" for h in p.get("history") or [])]
        hs = await horses_by_id({h for p in new + stopped + changed for h in p.get("horse_ids") or []})
        groups = {}
        for p, verb in [(p, "cancelled" if p.get("status") == "cancelled" else "requested") for p in new if p.get("status") in ("planned", "cancelled")] \
                + [(p, "cancelled") for p in stopped] + [(p, "changed") for p in changed]:
            if p.get("category") in TEAM:
                groups.setdefault((p["category"], verb, p.get("planned_date") or today_local()), []).append(
                    f"{', '.join(hs.get(h, {}).get('name', '?') for h in p.get('horse_ids') or [])}: {(p.get('text') or '').split(' · ')[0]}")
        for (cat, verb, day), lines in groups.items():
            await _send_group(cat, day, f"{WORD[cat].capitalize()} work {verb} for {day}", lines, f"req:{message_id}:{cat}:{verb}:{day}", member["user_id"])
        # racing travel asked for in the chat: the assigned driver hears (all drivers when none is assigned yet), once per course and day
        trips = {}
        for e in await find_all("structured_entries", {"message_id": message_id, "type": "going_racing", "withdrawn": {"$ne": True}}, limit=100):  # the type the chat saves
            v = e.get("values") or {}
            g = trips.setdefault((v.get("race_date"), v.get("racecourse")), {"names": [], "drivers": set()})
            g["names"].append((await horses_by_id([e.get("horse_id")])).get(e.get("horse_id"), {}).get("name", "?"))
            g["drivers"].add((v.get("driver") or {}).get("id"))
        for (day, course), g in trips.items():
            if day and course:
                only = None if None in g["drivers"] else g["drivers"]
                await _send_group("transport", day, f"Racing travel to {course} on {day}", [", ".join(g["names"])], f"req:{message_id}:transport:{day}:{course}", member["user_id"], only)
    except Exception as e:
        log.error("work_requested %s: %s", message_id, e)


async def trip_requested(trip: dict, member: dict):
    """A new custom journey: the other drivers are told once (a resend of the same trip is not a new alert)."""
    try:
        from core import horses_by_id
        hs = await horses_by_id(trip.get("horse_ids") or [])
        await _send_group("transport", trip["date"], f"New trip to {trip.get('destination')} on {trip['date']}",
                          [", ".join(hs.get(h, {}).get("name", "?") for h in trip.get("horse_ids") or [])], f"trip:{trip['id']}", member["user_id"])
    except Exception as e:
        log.error("trip_requested %s: %s", trip.get("id"), e)


async def trip_changed(trip: dict, verb: str, only: set | None, member: dict, seq: str):
    """A journey reassigned, cancelled or moved: its driver hears (every driver when nobody is assigned)."""
    try:
        await _send_group("transport", trip["date"], f"Trip to {trip['racecourse']} on {trip['date']} {verb}", [", ".join(h["name"] for h in trip.get("horses") or [])],
                          f"tchg:{seq.split(':')[0]}:{seq.split(':')[-1]}:{trip['id']}", member["user_id"], only)
    except Exception as e:
        log.error("trip_changed %s: %s", trip.get("id"), e)


SUPPLIER_ROLES = {"visiting_vet", "farrier", "clipper", "chiropractor", "physio"}
GROUP = {"vet": "veterinary", "farriery": "services", "clipping": "services", "chiropractor": "services", "physio": "services"}


async def _tell_office(op: dict, op_id: str, action: str, names: str, member: dict, new_date: str | None):
    """A supplier moved or cancelled work: a push to everyone given "supplier changes" (Henry and the office), opening that day's Dailies section."""
    from core import has_perm, member_roles
    last = (op.get("outcomes") or [{}])[-1]
    day = last.get("from_date") or op.get("occurred_date") or today_local()
    who = WORD[op["category"]].capitalize()
    title = f"{who} {'rescheduled' if action == 'reschedule' else 'cancelled'} {names}"
    to = f" to {_date.fromisoformat(new_date).strftime('%a')} {int(new_date[8:])} {_date.fromisoformat(new_date).strftime('%b')}" if new_date else ""
    body = f"{op.get('title')}{to} · {last.get('reason') or ''} · {member.get('name') or who}".replace(" ·  · ", " · ")
    for u in await find_all("users", {"active": True, "role": {"$ne": "pending"}}, proj={"_id": 0, "user_id": 1, "role": 1, "extra_roles": 1, "grants": 1}):
        if u["user_id"] != member["user_id"] and has_perm(u, "dailies.supplier_changes") and not (member_roles(u) & SUPPLIER_ROLES):
            await notify.notify(u["user_id"], title, body, f"/dailies/c/{GROUP.get(op['category'], 'services')}?date={day}", kind="supplier_change",
                         dedupe_key=f"sup:{op_id}:{len(op.get('outcomes') or [])}:{u['user_id']}")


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
        if action in ("reschedule", "cancel") and member.get("role") in SUPPLIER_ROLES:
            await _tell_office(op, op_id, action, names, member, new_date)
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
    for t in d.get("trips") or []:  # horses come as a list from the trip functions
        hs = list((t.get("horses") or {}).values()) if isinstance(t.get("horses"), dict) else t.get("horses") or []
        if not t.get("completed") and not t.get("cancelled") and hs:
            out["transport"].append(t)
    return out


def _names(rows: list) -> str:
    return ", ".join(sorted({n for r in rows for n in (r.get("horses") or ([r["horse"]["name"]] if isinstance(r.get("horse"), dict) else [])) if n}))[:160]


async def reminder_lines(day: str, o: dict) -> dict:
    """Who should hear what: each person only about the work their own roles are responsible for (user_id -> (lines, link))."""
    per_user = {}

    def add(u, line, link):
        lines, links = per_user.setdefault(u, ([], set()))
        lines.append(line)
        links.add(link)
    for cat, rows in o["work"].items():
        for u in await team(cat):
            add(u, f"{len(rows)} {WORD[cat]} job{'s' if len(rows) != 1 else ''} open ({_names(rows)})", _link(cat, day))
    for cat, rows in o["pending"].items():
        for u in await team(cat):  # performed, waiting for results: ask for the results, never to repeat the work
            add(u, f"results to enter for {_names(rows)}", _link(cat, day))
    if o["transport"]:
        drivers = await team("transport")
        mine = {u: [t for t in o["transport"] if (t.get("assigned_driver") or {}).get("id") in (None, u)] for u in drivers}  # each driver: their own journeys and unassigned ones
        extra = {(t.get("assigned_driver") or {}).get("id") for t in o["transport"]} - set(drivers) - {None}
        for u in await find_all("users", {"user_id": {"$in": sorted(extra)}, "active": {"$ne": False}, "role": {"$nin": ["pending"]}}, proj={"_id": 0, "user_id": 1}, limit=50) if extra else []:
            mine[u["user_id"]] = [t for t in o["transport"] if (t.get("assigned_driver") or {}).get("id") == u["user_id"]]  # assigned without the Driver role: only their own
        for u, ts in mine.items():
            if ts:
                add(u, f"{len(ts)} trip{'s' if len(ts) != 1 else ''} not confirmed", _link("transport", day))
    if o["meds"]:
        from core import PERMS
        roles = sorted(PERMS["meds.confirm"])
        on = await on_shift(day)
        for u in await find_all("users", {"$or": [{"role": {"$in": roles}}, {"extra_roles": {"$in": roles}}], "active": {"$ne": False}}, proj={"_id": 0, "user_id": 1}, limit=500):
            if on is None or u["user_id"] not in on[1] or u["user_id"] in on[0]:  # with no reliable roster, nobody is assumed off duty
                add(u["user_id"], f"{len(o['meds'])} medication dose{'s' if len(o['meds']) != 1 else ''} not confirmed ({_names(o['meds'])})", f"/dailies/c/treatments?date={day}")
    return {u: (lines, next(iter(links)) if len(links) == 1 else f"/dailies?date={day}") for u, (lines, links) in per_user.items()}


async def on_shift(day: str):
    """When I Work shifts for that day: (rostered YardApp users, users linked to When I Work), or None when no shift data was read.
    Only linked people can be judged off duty; anyone not linked is never assumed absent."""
    latest = await db.wiw_shifts.find_one({"date": day}, {"_id": 0, "synced_at": 1}, sort=[("synced_at", -1)])
    if not latest:
        return None
    rows = await find_all("wiw_shifts", {"date": day, "synced_at": latest.get("synced_at")}, proj={"_id": 0, "user_id": 1}, limit=2000)
    linked = {s["user_id"] for s in await find_all("staff_directory", {"source": "wheniwork", "user_id": {"$ne": None}}, proj={"_id": 0, "user_id": 1}, limit=5000)}
    return {r["user_id"] for r in rows if r.get("user_id")}, linked


async def send_reminders(day: str | None = None) -> dict:
    """16:00: each person gets ONE reminder covering only the work their roles are responsible for; nothing if nothing is open."""
    day = day or today_local()
    per_user = await reminder_lines(day, await outstanding(day))
    sent = 0
    for u, (lines, link) in per_user.items():
        if await notify.notify(u, "Still open today", "; ".join(lines), link, dedupe_key=f"remind:{day}:{u}", kind="reminder"):
            sent += 1
    return {"day": day, "recipients": sent, "people": len(per_user)}


def summary_parts(o: dict, ai: int) -> list:
    return [f"{len(rows)} {WORD[c]} open" for c, rows in o["work"].items()] \
        + [f"{len(rows)} {WORD[c]} result{'s' if len(rows) != 1 else ''} awaited (work done)" for c, rows in o["pending"].items()] \
        + ([f"{len(o['meds'])} medication not confirmed"] if o["meds"] else []) \
        + ([f"{len(o['transport'])} trips not confirmed"] if o["transport"] else []) + ([f"{ai} AI finding{'s' if ai != 1 else ''} to check"] if ai else [])


async def send_summary(day: str | None = None) -> dict:
    """17:30: Henry gets one short summary of today's unresolved exceptions (results awaited listed separately), only if there are any."""
    day = day or today_local()
    o = await outstanding(day)
    parts = summary_parts(o, await db.intelligence_suggestions.count_documents({"status": "open", "day": day}))
    if not parts:
        return {"day": day, "sent": 0, "reason": "nothing outstanding"}
    sent = 0
    for u in await find_all("users", {"$or": [{"role": "trainer"}, {"extra_roles": "trainer"}], "active": {"$ne": False}}, proj={"_id": 0, "user_id": 1}, limit=20):
        if await notify.notify(u["user_id"], "Today's exceptions", "; ".join(parts), f"/dailies?date={day}", dedupe_key=f"summary:{day}:{u['user_id']}", kind="summary"):
            sent += 1
    return {"day": day, "sent": sent, "parts": parts}


INV_PORTAL = {v: k for k, v in PORTAL.items()}


async def _work_relevant(n: dict, u: dict) -> bool:
    """A supplier alert goes only to someone who still holds that supplier role, and only while what it announced is still open."""
    m = re.match(r"^/portal/([a-z]+)\?date=", n.get("link") or "")
    cat = INV_PORTAL.get(m.group(1)) if m else None
    role_ok = bool(cat) and bool({u.get("role"), *(u.get("extra_roles") or [])} & set(TEAM[cat]))
    if not cat or not (role_ok or cat == "transport"):
        return False
    parts = (n.get("dedupe_key") or "").split(":")
    if not role_ok and not (parts[0] == "req" or parts[0] == "tchg"):
        return False  # without the Driver role, only alerts about a journey assigned to them
    if parts[0] == "req" and len(parts) > 3 and parts[3] == "requested" and cat != "transport":
        return bool(await db.plans.find_one({"source.message_id": parts[1], "category": cat, "status": "planned", "withdrawn": {"$ne": True}}, {"_id": 1}))
    if parts[0] == "req" and cat == "transport" and len(parts) > 3 and parts[3] not in ("requested", "cancelled", "changed"):  # racing travel from a Going Racing chat entry: only while that entry stands
        if not await db.structured_entries.find_one({"message_id": parts[1], "type": "going_racing", "withdrawn": {"$ne": True}}, {"_id": 1}):
            return False
        import portals
        ts = [t for t in await portals.trips(parts[3]) if t["racecourse"] == ":".join(parts[4:-1]) and not t.get("cancelled")] if len(parts) > 5 else []
        return any((t.get("assigned_driver") or {}).get("id") == u.get("user_id") for t in ts) if not role_ok else \
            not ts or any((t.get("assigned_driver") or {}).get("id") in (None, u.get("user_id")) for t in ts)  # not if the journey went to another driver
    if parts[0] == "tchg" and len(parts) > 3:
        t = await db.transport_trips.find_one({"id": ":".join(parts[3:-1])}, {"_id": 0, "assigned_driver": 1, "cancelled": 1, "completed": 1})
        if not t:
            return False
        if parts[1] == "assign":
            return (t.get("assigned_driver") or {}).get("id") == u.get("user_id") and not t.get("cancelled") and not t.get("completed")
        if not role_ok and (t.get("assigned_driver") or {}).get("id") != u.get("user_id"):
            return False
        return parts[1] == "cancel" or not t.get("cancelled")
    if parts[0] == "trip" and len(parts) > 1:
        t = await db.transport_trips.find_one({"id": parts[1]}, {"_id": 0, "id": 1, "withdrawn": 1, "completed": 1, "cancelled": 1})
        return t is not None and not t.get("withdrawn") and not t.get("completed") and not t.get("cancelled")
    return True


async def still_relevant(n: dict) -> bool:
    """Checked again just before a held reminder or work alert is pushed: the person must still be active and allowed, and for a
    reminder THEIR OWN work must still be open that day (another team's open work doesn't count)."""
    u = await db.users.find_one({"user_id": n.get("user_id")}, {"_id": 0, "user_id": 1, "active": 1, "role": 1, "extra_roles": 1})
    if not u or u.get("active") is False or u.get("role") in ("pending", None):
        return False
    if n.get("kind") == "work":
        return await _work_relevant(n, u)
    if n.get("kind") == "supplier_change":  # still given supplier-change alerts (Henry can take it away in Roles)
        from core import has_perm
        full = await db.users.find_one({"user_id": u["user_id"]}, {"_id": 0, "role": 1, "extra_roles": 1, "grants": 1})
        return has_perm(full, "dailies.supplier_changes")
    if n.get("kind") in ("message", "mention"):  # removed from the chat, muted it, or the message was deleted: nothing is sent
        m = re.match(r"^/chat/([^/?]+)", n.get("link") or "")
        mem = m and await db.memberships.find_one({"channel_id": m.group(1), "user_id": n["user_id"]}, {"_id": 0, "muted": 1})
        parts = (n.get("dedupe_key") or "").split(":")
        msg = await db.messages.find_one({"id": parts[1]}, {"_id": 0, "deleted": 1}) if parts[0] == "msg" and len(parts) > 1 else {}
        return bool(mem is not None and mem is not False and not mem.get("muted") and msg is not None and not msg.get("deleted"))
    if n.get("kind") not in ("reminder", "summary"):
        return True
    key = n.get("dedupe_key") or ""
    day = key.split(":")[1] if key.count(":") >= 1 else today_local()
    o = await outstanding(day)
    if n["kind"] == "summary":
        return bool(summary_parts(o, await db.intelligence_suggestions.count_documents({"status": "open", "day": day})))
    return n.get("user_id") in await reminder_lines(day, o)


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
        listed = [(h, c, r["title"]) for c, rows in list(o["work"].items()) + list(o["pending"].items()) for r in rows for h in r.get("horse_ids") or []]
        cat = {"veterinary": "vet", "farrier": "farriery"}

        def already_listed(s):  # only the SAME procedure for the same horse counts as already listed (Bloods never hides an X-ray)
            return any(h == s.get("horse_id") and c == cat.get(s["category"], s["category"])
                       and intelligence.same_subject({"category": s["category"], "subject": s.get("subject") or s.get("summary") or ""}, {"category": c, "subject": t})
                       for h, c, t in listed)
        ai = [s for s in await intelligence.suggestions("open", day, member) if not already_listed(s)]
        if ai:
            cats.append({"key": "ai", "label": "Possible gaps found in the chats (AI)", "tone": "ai", "link": f"/dailies/attention?date={day}",
                         "items": [{"title": s.get("horse_name") or s.get("horse_mention") or "Unknown horse", "line": s["summary"], "id": s["fp"]} for s in ai]})
    return {"date": day, "count": sum(len(c["items"]) for c in cats if c["tone"] != "neutral"), "pending": sum(len(c["items"]) for c in cats if c["tone"] == "neutral"),
            "categories": cats}


@router.post("/cron/reminders")
async def cron_reminders(request: Request):
    return await _cron(request, "reminders", send_reminders)


# the platform runs at most five schedules per app, so one 15-minute "yard clock" runs every Dublin-time job that is due, once per day
# (HRI declarations are published 10:00 two days before racing: checked 10:15, then 11:00, 13:00 and 16:00 to catch late changes)
CLOCK = [("backup", "03:15"), ("hri_decs_10", "10:15"), ("hri_decs_11", "11:00"), ("hri_decs_13", "13:00"), ("reminders", "16:00"), ("hri_decs_16", "16:00"),
         ("ai_review", "16:30"), ("henry_summary", "17:30"), ("ai_review_final", "21:30")]
CATCH_UP_MINUTES = 120  # a missed tick still runs the job, but never hours late (an old reminder would only confuse)


def due_jobs(now_local) -> list:
    hm = now_local.strftime("%H:%M")
    mins = now_local.hour * 60 + now_local.minute
    return [(k, t) for k, t in CLOCK if t <= hm and mins - (int(t[:2]) * 60 + int(t[3:])) < CATCH_UP_MINUTES]


async def run_job(kind: str, day: str):
    import intelligence
    import security
    if kind == "backup":
        await db.cron_runs.update_one({"run_id": f"clock:{kind}:{day}"}, {"$set": {"kind": "backup", "trigger": "scheduled"}})
        return await security._scheduled(f"clock:{kind}:{day}", "schedule")
    if kind == "reminders":
        return await send_reminders(day)
    if kind == "henry_summary":
        return await send_summary(day)
    if kind.startswith("hri_decs_"):
        import hri_declarations
        from core import ENV
        if ENV != "live":  # only the live app signs in to HRI on schedule (each HRI login ends any other session on the account)
            return {"skipped": "preview"}
        run = f"{day}|{kind[-2:]}"
        await db.hri_decl_cron_runs.update_one({"run_id": run}, {"$setOnInsert": {"run_id": run, "received_at": now_iso(), "via": "yard-clock"}}, upsert=True)
        return await hri_declarations._scheduled(run)
    s = await intelligence.settings()
    if s["enabled"]:
        return await intelligence.run_once("schedule", intelligence.current_slot(s))
    return {"status": "disabled"}


@router.post("/cron/yard-clock")
async def yard_clock(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    if not expected or not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
        raise HTTPException(401, "Unauthorised")
    CURRENT_ENV.set("main")
    from core import TZ, now_dt
    now = now_dt().astimezone(TZ)
    day = now.date().isoformat()
    await db.clock_state.update_one({"_id": "tick"}, {"$set": {"at": now_iso()}}, upsert=True)  # the health monitor alerts if this stops moving
    started = []
    for kind, _t in due_jobs(now):
        rid = f"clock:{kind}:{day}"
        r0 = await db.cron_runs.update_one({"run_id": rid}, {"$setOnInsert": {"run_id": rid, "kind": kind, "at": now_iso(), "status": "queued", "trigger": "scheduled"}}, upsert=True)
        if r0.upserted_id is None:  # already run (or running) today
            continue
        started.append(kind)

        async def work(kind=kind, rid=rid):
            try:
                r = await run_job(kind, day)
                if kind != "backup":  # the backup records its own outcome on the same run
                    await db.cron_runs.update_one({"run_id": rid}, {"$set": {"status": "done", "result": r if isinstance(r, dict) else None, "done_at": now_iso()}})
            except Exception as e:
                log.error("yard clock %s: %s", kind, e)
                await db.cron_runs.update_one({"run_id": rid}, {"$set": {"status": "failed", "error": str(e)[:200]}})
        asyncio.create_task(work())
    return {"accepted": True, "started": started}


@router.post("/cron/henry-summary")
async def cron_summary(request: Request):
    return await _cron(request, "henry_summary", send_summary)
