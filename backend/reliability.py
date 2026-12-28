"""Failure and recovery monitoring: finishes interrupted work (structured horse records, message notifications),
checks the system every minute, and emails the administrator when something fails and does not recover by itself."""
import asyncio
import os
import socket
from datetime import timedelta
from html import escape

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from core import db, uid, now_iso, now_dt, log, find_all, require_perm, active_member, ENV

router = APIRouter(prefix="/api")
TICK_S = int(os.environ.get("RELIABILITY_TICK_S", "60"))
STUCK_S = int(os.environ.get("RELIABILITY_STUCK_S", "1800"))
OPEN_AFTER, RESOLVE_AFTER = 2, 3  # consecutive failing checks before a problem is real; consecutive good checks before it is really fixed
DIGEST_HOUR = 8  # one daily reminder of anything still unresolved, Dublin time
HOST = socket.gethostname()
HOLDER = f"{HOST}/{os.getpid()}"
ENV_LABEL = "Production" if ENV == "live" else "Preview (test copy)"
# reliability emails come from production only (and emailer.send_email itself refuses outside production)
EMAILS_ON = ENV == "live"
LABELS = {"database": "Database", "restarts": "Server restarts", "structured_records": "Horse records from structured messages",
          "notifications": "Message notifications", "message_processing": "Message processing", "phones": "Unsent items on phones",
          "monitor": "Monitoring itself", "ai_review": "AI review of the chats", "yard_clock": "Scheduled jobs (reminders, AI, summary, HRI declarations)",
          "backup": "Backup and restore check", "hri_horse_sync": "HRI horse sync", "hri_declarations": "HRI declarations", "hri_results": "HRI race results",
          "wheniwork": "When I Work staff sync"}


def ago(seconds: int) -> str:
    return (now_dt() - timedelta(seconds=seconds)).isoformat()


async def event(etype: str, detail: str = "", **data):
    await db.system_events.insert_one({"id": uid(), "type": etype, "at": now_iso(), "host": HOST, "detail": detail[:500], **data})


async def record_boot():
    """A start with no clean stop before it (on this server) means the previous run crashed; reloads and deploys stop cleanly."""
    prev = await db.system_events.find_one({"host": HOST, "type": {"$in": ["boot", "shutdown"]}}, {"_id": 0, "type": 1}, sort=[("at", -1)])
    crashed = bool(prev and prev["type"] == "boot")
    await event("boot", "Server started after a crash" if crashed else "Server started", crashed=crashed)


async def record_shutdown():
    await event("shutdown", "Server stopped cleanly")


async def repair() -> dict:
    """Finishes work a crash or restart interrupted. Each step is safe to repeat: nothing is written twice."""
    from structured import complete_structured
    from notify import message_push
    fixed = {"structured": 0, "push": 0}
    for m in await find_all("messages", {"structured_pending": {"$exists": True}, "deleted": {"$ne": True}, "created_at": {"$lt": ago(30)}}, limit=50):
        snap = (await db.message_identity.find_one({"message_id": m["id"]}, {"_id": 0, "snapshot": 1}) or {}).get("snapshot")
        member = snap or await db.users.find_one({"user_id": m["author_id"]}, {"_id": 0})
        try:
            r = await complete_structured(member, m)
            if r.get("structured"):
                fixed["structured"] += 1
                await event("repair.structured", f"Horse records finished for a structured message ({r['structured']['label']})", message_id=m["id"])
        except Exception as e:
            log.error("structured repair %s: %s", m["id"], e)
    for m in await find_all("messages", {"push_pending": True, "created_at": {"$lt": ago(60), "$gt": ago(86400)}}, limit=100):
        author = await db.users.find_one({"user_id": m["author_id"]}, {"_id": 0}) or {"user_id": m["author_id"]}
        await message_push(m, author, m["channel_id"])
        if (await db.messages.find_one({"id": m["id"]}, {"_id": 0, "push_pending": 1}) or {}).get("push_pending") is False:
            fixed["push"] += 1
            await event("repair.push", "Notifications sent for a message whose notification step was interrupted", message_id=m["id"])
    return fixed | {"superseded": await _superseded_jobs()}


async def _per_message_reading_on() -> bool:
    """Per-message AI reading only runs when it is switched on and the contextual intelligence review is not doing the job."""
    from core import get_config
    import intelligence
    return bool((await get_config("ai_processing", {"enabled": False}) or {}).get("enabled")) and not (await intelligence.settings()).get("enabled")


async def _superseded_jobs() -> int:
    """While the contextual intelligence review is on, per-message reading never runs (by design). A per-message job left queued for a
    message the review has already covered is closed as superseded: the review recorded that message, so nothing is lost or redone."""
    import intelligence
    if not (await intelligence.settings()).get("enabled"):
        return 0
    cp = (await db.intelligence_state.find_one({"_id": "checkpoint"}) or {}).get("through")
    if not cp:
        return 0
    n = 0
    for j in await find_all("processing_jobs", {"status": "queued", "run_at": {"$lt": ago(1800)}, "msg_at": {"$lte": cp}}, limit=200, proj={"_id": 0, "id": 1, "msg_at": 1, "message_id": 1}):
        run = await db.intelligence_runs.find_one({"status": "done", "end": {"$gte": j["msg_at"]}}, {"_id": 0, "id": 1}, sort=[("end", 1)]) or {"id": f"checkpoint {cp}"}
        if run and (await db.processing_jobs.update_one({"id": j["id"], "status": "queued"}, {"$set": {"status": "done", "finished_at": now_iso(), "superseded_by": run["id"],
                                                       "error": "superseded: covered by the contextual intelligence review", "token": None}})).modified_count:
            n += 1
            await event("repair.superseded", "A queued per-message reading was closed: the contextual review had already covered that message", message_id=j["message_id"], run_id=run["id"])
    return n


async def checks() -> dict:
    """Each check: ok True/False plus a plain-language detail."""
    out = {}
    try:
        await db.command("ping")
        out["database"] = (True, "Responding")
    except Exception as e:
        out["database"] = (False, f"Not responding: {str(e)[:120]}")
        return out
    boots = await db.system_events.count_documents({"type": "boot", "crashed": True, "at": {"$gt": ago(900)}})
    out["restarts"] = (boots < 3, f"{boots} crash restart(s) in the last 15 minutes")
    st = await db.messages.count_documents({"structured_pending": {"$exists": True}, "deleted": {"$ne": True}, "created_at": {"$lt": ago(300)}})
    out["structured_records"] = (st == 0, f"{st} structured message(s) still waiting for their horse records after 5 minutes" if st else "All saved")
    late_push = await db.messages.count_documents({"push_pending": True, "created_at": {"$lt": ago(600), "$gt": ago(86400)}})
    overdue = await db.jobs.count_documents({"type": "push_send", "status": "queued", "run_at": {"$lt": ago(600)}})
    dead = await db.jobs.count_documents({"type": "push_send", "status": "dead", "created_at": {"$gt": ago(3600)}})
    bad = late_push + overdue + dead
    out["notifications"] = (bad == 0, f"{late_push} message(s) not notified after 10 min, {overdue} overdue push(es), {dead} push(es) given up in the last hour" if bad else "Up to date")
    backlog = await db.processing_jobs.count_documents({"status": "queued", "run_at": {"$lt": ago(1800)}}) if await _per_message_reading_on() else 0
    out["message_processing"] = (backlog == 0, f"{backlog} message(s) waiting over 30 min to be read for horse data" if backlog else "Up to date")
    stuck = await find_all("client_reports", {"oldest_unsent_at": {"$lt": ago(STUCK_S)}, "reported_at": {"$gt": ago(600)}}, limit=20)
    out["phones"] = (not stuck, "; ".join(f"{s.get('user_name') or 'A phone'}: {s.get('unsent', 0)} item(s) unsent since {s['oldest_unsent_at'][:16].replace('T', ' ')} UTC" for s in stuck)
                     if stuck else "No phone has items stuck")
    out.update(await scheduled_checks())
    return out


def _stale(at: str | None, hours: float) -> bool:
    from datetime import datetime, timedelta, timezone
    try:
        return not at or datetime.fromisoformat(at) < datetime.now(timezone.utc) - timedelta(hours=hours)
    except ValueError:
        return True


async def scheduled_checks() -> dict:
    """The nightly and daily background jobs: each must have succeeded recently, or the administrator is told (once, then on recovery)."""
    out = {}
    hs = await db.hri_settings.find_one({"_id": "app"}, {"_id": 0}) or {}
    if hs.get("hri_authorised"):
        ok = not _stale(hs.get("last_success_at"), 30)
        out["hri_horse_sync"] = (ok, f"Last successful HRI horse sync {str(hs.get('last_success_at') or 'never')[:16].replace('T', ' ')} UTC"
                                 + ("" if ok else f" — overdue{'; last error: ' + str(hs.get('last_error'))[:120] if hs.get('last_error') else ''}"))
    for key, label, hours in (("hri_declarations_status", "HRI declarations", 30), ("hri_results_status", "HRI race results", 30),
                              ("wheniwork_status", "When I Work staff", 30)):
        v = (await db.config.find_one({"key": key}, {"_id": 0}) or {}).get("value")
        if v is None:
            continue  # never set up on this server
        ok = not _stale(v.get("last_success_at"), hours)
        out[key.replace("_status", "")] = (ok, f"{label}: last success {str(v.get('last_success_at') or 'never')[:16].replace('T', ' ')} UTC"
                                           + ("" if ok else f" — overdue{'; last error: ' + str(v.get('error'))[:120] if v.get('error') else ''}"))
    import intelligence
    if (await intelligence.settings()).get("enabled"):
        s = await intelligence.settings()
        slots = intelligence.expected_slots(s)
        first = await db.intelligence_runs.find_one({"slot": {"$ne": None}}, {"_id": 0, "slot": 1}, sort=[("slot", 1)])
        slots = [x for x in slots if x >= (first["slot"] if first else intelligence.STARTED_SLOT)]  # slots from before per-slot tracking began are not judged
        ok_slots = {r["slot"] for r in await db.intelligence_runs.find({"slot": {"$in": slots}, "status": "done"}, {"_id": 0, "slot": 1}).to_list(50)}
        missed = [x for x in slots if x not in ok_slots]
        lr = await db.intelligence_runs.find_one({}, {"_id": 0, "status": 1, "detail": 1}, sort=[("at", -1)])
        ok = not missed
        SEVERE["ai_review"] = len(missed) >= 2  # only both daily reviews failing is worth an email
        out["ai_review"] = (ok, ("Every review slot in the last 24 h completed" if ok else f"Review not completed for {', '.join(missed)} (Dublin)")
                            + ("" if ok or not lr else f"; last run {lr.get('status')}: {str(lr.get('detail') or '')[:160]}"))
    tick = await db.clock_state.find_one({"_id": "tick"})
    if tick:  # once the yard clock has started, a silent clock or a failed job is an alert
        # a failed backup is reported once, under Backup — not again here as a failed scheduled job
        bad = [r["run_id"] for r in await db.cron_runs.find({"run_id": {"$regex": "^clock:"}, "kind": {"$ne": "backup"}, "status": "failed", "at": {"$gte": ago(86400)}},
                                                           {"_id": 0, "run_id": 1}).to_list(20) if not r["run_id"].startswith("clock:backup:")]
        ok = not _stale(tick["at"], 0.75) and not bad
        out["yard_clock"] = (ok, "Scheduled jobs running" if ok else ("Scheduler has not ticked for over 45 minutes" if _stale(tick["at"], 0.75) else f"Failed: {', '.join(bad)}"))
    last = await db.cron_runs.find_one({"kind": "backup", "status": {"$in": ["done", "failed"]}}, {"_id": 0}, sort=[("at", -1)])
    good = await db.cron_runs.find_one({"kind": "backup", "status": "done"}, {"_id": 0, "at": 1}, sort=[("at", -1)])
    ok = bool(good) and not _stale(good["at"], 30) and (last or {}).get("status") != "failed"
    out["backup"] = (ok, f"Last good backup {str((good or {}).get('at') or 'never')[:16].replace('T', ' ')} UTC"
                     + ("" if ok else f"; last run {(last or {}).get('status', 'none')}: {str((last or {}).get('error') or '')[:160]}"))
    return out


# Only these production failures ever email the administrator, grouped so related failures share one email; each waits its
# grace period (minutes, letting automatic retries and repairs recover first) unless data is at immediate risk.
# Everything else (notifications, scheduler, phones' unsent counts ...) is still checked and shown in Admin Health, never emailed.
EMAIL_RULES = {
    "backup": ("Database backups / restore check", 120),
    "hri_horse_sync": ("HRI synchronisation", 60), "hri_declarations": ("HRI synchronisation", 60), "hri_results": ("HRI synchronisation", 60),
    "wheniwork": ("When I Work synchronisation", 60),
    "structured_records": ("Horse data not saving", 10), "message_processing": ("Horse data not saving", 60), "phones": ("Horse data not saving", 120),
    "database": ("Database or server failure", 10), "restarts": ("Database or server failure", 30),
    "ai_review": ("Intelligence layer", 0),
}
SEVERE = {}  # extra conditions a check must meet before it may email (ai_review: both daily reviews missed)


def _mins_since(at: str | None) -> float:
    from datetime import datetime, timezone
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() / 60
    except (TypeError, ValueError):
        return 0


async def _email(kind: str, items: list):
    """kind: new (a critical problem just confirmed) or daily (critical problems still unresolved). Production only."""
    to = (os.environ.get("RELIABILITY_ALERT_EMAIL") or "").strip()
    if not to or not items:
        return False
    if not EMAILS_ON:
        await event("alert.email_suppressed", f"{ENV_LABEL}: {kind} email not sent (reliability emails come from production only)")
        return False
    from emailer import send_email, EMAIL_FROM_NAME
    groups = {}
    for a in items:
        groups.setdefault(EMAIL_RULES[a["key"]][0], []).append(a)
    rows = "".join(f'<tr><td style="padding:8px 0;color:#991b1b"><strong>{escape(g)}</strong>'
                   + "".join(f'<br><span style="color:#1f3a2e">{escape(a.get("detail") or "")}</span>' for a in xs)
                   + f'<br><span style="color:#6b7280;font-size:12px">failing since {escape(min(str(a.get("failing_since") or a.get("opened_at") or "") for a in xs)[:16].replace("T", " "))} UTC</span></td></tr>'
                   for g, xs in groups.items())
    head = "Critical problem needs attention" if kind == "new" else f"Daily reminder: {len(groups)} critical problem(s) still unresolved"
    subject = f"[{ENV_LABEL}] {EMAIL_FROM_NAME} — {head}: {', '.join(groups)}"
    html = (f'<table role="presentation" width="100%"><tr><td style="padding:24px;font-family:Arial,sans-serif;font-size:14px;color:#1f3a2e">'
            f'<p style="font-size:13px;color:#374151"><strong>Environment: {escape(ENV_LABEL)}</strong> · server {escape(HOST)} · database {escape(os.environ.get("DB_NAME", ""))}</p>'
            f'<p><strong>{escape(head)}</strong> ({escape(now_iso()[:16].replace("T", " "))} UTC)</p><table role="presentation">{rows}</table>'
            '<p>Automatic retries have not fixed this. While it stays unresolved it will be included in one reminder each morning at 08:00.</p>'
            '<p>Open YardApp → You → Admin → health for details.</p>'
            f'<p style="font-size:12px;color:#888">Sent automatically by {escape(EMAIL_FROM_NAME)}. We never ask for your password by email.</p></td></tr></table>')
    try:
        await send_email(to=[to], subject=subject, html=html, idempotency_key=f"rel-{kind}-{uid()}")
        await event("alert.emailed", f"{ENV_LABEL}: {kind} email — {', '.join(groups)}", kind=kind, keys=[a["key"] for a in items])
        return True
    except Exception as e:
        await event("alert.email_failed", str(getattr(e, "detail", e)))
        return False


async def _lead() -> bool:
    """Only one monitor sends alerts, however many server processes run: the one holding a short lease."""
    from pymongo.errors import DuplicateKeyError
    try:
        await db.monitor_lease.find_one_and_update({"_id": "reliability", "$or": [{"holder": HOLDER}, {"until": {"$lt": now_iso()}}]},
                                                   {"$set": {"holder": HOLDER, "until": (now_dt() + timedelta(seconds=TICK_S * 3)).isoformat()}}, upsert=True)
        return True
    except DuplicateKeyError:
        return False  # another process holds the lease


async def tick(force: bool = False) -> dict:
    if not force and not await _lead():
        return {"skipped": "another process is the active monitor"}
    fixed = await repair()
    SEVERE.clear()
    res = await checks()
    for key, (ok, detail) in res.items():
        a = await db.reliability_alerts.find_one({"key": key}, {"_id": 0}) or {}
        if not ok:
            fails = (a.get("fails") or 0) + 1
            st = a.get("status") if a.get("status") in ("open", "pending") else "pending"
            up = {"key": key, "detail": detail, "last_at": now_iso(), "fails": fails, "oks": 0, "status": st,
                  "failing_since": a.get("failing_since") if st == a.get("status") and a.get("failing_since") else now_iso()}
            if st == "pending" and fails >= OPEN_AFTER:  # a real problem now, not a one-off blip (shown in Admin Health)
                up.update(status="open", opened_at=now_iso(), notified=False, emailed_at=None, critical=False)
                await event("alert.opened", f"{LABELS.get(key, key)}: {detail}", key=key)
            await db.reliability_alerts.update_one({"key": key}, {"$set": up}, upsert=True)
        elif a.get("status") in ("open", "pending"):
            oks = (a.get("oks") or 0) + 1
            if a["status"] == "pending" or oks >= RESOLVE_AFTER:  # genuinely fixed: good for several checks in a row (logged, never emailed)
                await db.reliability_alerts.update_one({"key": key}, {"$set": {"status": "resolved", "resolved_at": now_iso(), "detail": detail, "fails": 0, "oks": oks},
                                                                       "$unset": {"failing_since": "", "critical": ""}})
                if a["status"] == "open":
                    await event("alert.resolved", f"{LABELS.get(key, key)} recovered", key=key)
            else:
                await db.reliability_alerts.update_one({"key": key}, {"$set": {"oks": oks}})
    await _critical_emails(res)
    await _daily_reminder()
    await db.system_events.update_one({"type": "monitor.last_tick"}, {"$set": {"type": "monitor.last_tick", "at": now_iso(), "host": HOST, "holder": HOLDER}}, upsert=True)
    return {"fixed": fixed, "checks": {k: {"ok": v[0], "detail": v[1]} for k, v in res.items()}}


async def _critical_emails(res: dict):
    """One email when a critical production problem outlasts its retries; a problem in a group already emailed joins the daily reminder instead."""
    new = []
    for a in await find_all("reliability_alerts", {"status": "open", "notified": {"$ne": True}, "key": {"$in": list(EMAIL_RULES)}}, limit=50):
        group, grace = EMAIL_RULES[a["key"]]
        if res.get(a["key"], (True,))[0] or (a["key"] in ("ai_review",) and not SEVERE.get(a["key"])) or _mins_since(a.get("failing_since") or a.get("opened_at")) < grace:
            continue
        told = a.get("emailed_at") or await db.reliability_alerts.find_one({"status": "open", "notified": True, "critical": True, "key": {"$in": [k for k, v in EMAIL_RULES.items() if v[0] == group]}})
        await db.reliability_alerts.update_one({"key": a["key"]}, {"$set": {"critical": True, **({"notified": True} if told else {})}})
        if not told:
            new.append(a)
    if new and await _email("new", new):
        await db.reliability_alerts.update_many({"key": {"$in": [a["key"] for a in new]}}, {"$set": {"notified": True, "emailed_at": now_iso()}})


async def _daily_reminder():
    """At most one email a day listing everything still unresolved (problems first found today were already emailed)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from pymongo.errors import DuplicateKeyError
    loc = datetime.now(ZoneInfo("Europe/Dublin"))
    if loc.hour < DIGEST_HOUR:
        return
    day = loc.strftime("%Y-%m-%d")
    try:  # claimed once per Dublin day, atomically, whichever process gets there first
        await db.monitor_lease.update_one({"_id": "daily_reminder", "day": {"$ne": day}}, {"$set": {"day": day, "at": now_iso()}}, upsert=True)
    except DuplicateKeyError:
        return
    still = await find_all("reliability_alerts", {"status": "open", "critical": True, "key": {"$in": list(EMAIL_RULES)},
                                                   "$or": [{"emailed_at": {"$lt": ago(12 * 3600)}}, {"emailed_at": None}]}, sort=[("failing_since", 1)], limit=30)
    if still and await _email("daily", still):
        await db.reliability_alerts.update_many({"key": {"$in": [a["key"] for a in still]}}, {"$set": {"notified": True, "reminded_at": now_iso()}})


async def monitor_loop(stop: asyncio.Event):
    while not stop.is_set():
        try:
            await tick()
        except Exception as e:
            log.error("reliability monitor: %s", e)
            try:
                await event("monitor.error", str(e))
            except Exception:
                pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=TICK_S)
        except asyncio.TimeoutError:
            pass


class ReportIn(BaseModel):
    device_id: str
    unsent: int = 0
    failed: int = 0
    oldest_unsent_at: str | None = None


@router.post("/reliability/report")
async def client_report(body: ReportIn, member: dict = Depends(active_member)):
    """Each phone says what it is still holding, so items stuck on a phone are noticed even though the server never got them."""
    await db.client_reports.update_one({"device_id": body.device_id[:80]}, {"$set": {"device_id": body.device_id[:80], "user_id": member["user_id"], "user_name": member.get("name"),
                                       "unsent": body.unsent, "failed": body.failed, "oldest_unsent_at": body.oldest_unsent_at if body.unsent else None, "reported_at": now_iso()}}, upsert=True)
    return {"ok": True}


@router.get("/admin/reliability")
async def status(admin: dict = Depends(require_perm("system.admin"))):
    last = await db.system_events.find_one({"type": "monitor.last_tick"}, {"_id": 0})
    res = await checks()
    if not last or last["at"] < ago(TICK_S * 3):
        res["monitor"] = (False, "The monitor has not run in the last few minutes")
    return {"checks": [{"key": k, "label": LABELS.get(k, k), "ok": v[0], "detail": v[1]} for k, v in res.items()],
            "alerts": await find_all("reliability_alerts", {"status": "open"}, limit=20),
            "events": await find_all("system_events", {"type": {"$ne": "monitor.last_tick"}}, sort=[("at", -1)], limit=40),
            "phones": await find_all("client_reports", {"reported_at": {"$gt": ago(86400)}}, sort=[("reported_at", -1)], limit=30),
            "last_check_at": (last or {}).get("at"), "interval_s": TICK_S, "alert_email_set": bool((os.environ.get("RELIABILITY_ALERT_EMAIL") or "").strip())}


@router.post("/admin/reliability/check")
async def check_now(admin: dict = Depends(require_perm("system.admin"))):
    return await tick(force=True)
