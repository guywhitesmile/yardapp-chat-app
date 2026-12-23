"""Failure and recovery monitoring: finishes interrupted work (structured horse records, message notifications),
checks the system every minute, and emails the administrator when something fails and does not recover by itself."""
import asyncio
import os
import socket
from datetime import timedelta
from html import escape

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from core import db, uid, now_iso, now_dt, log, find_all, require_perm, active_member

router = APIRouter(prefix="/api")
TICK_S = int(os.environ.get("RELIABILITY_TICK_S", "60"))
STUCK_S = int(os.environ.get("RELIABILITY_STUCK_S", "1800"))
REALERT_S = 6 * 3600
HOST = socket.gethostname()
LABELS = {"database": "Database", "restarts": "Server restarts", "structured_records": "Horse records from structured messages",
          "notifications": "Message notifications", "message_processing": "Message processing", "phones": "Unsent items on phones",
          "monitor": "Monitoring itself", "ai_review": "AI review of the chats", "yard_clock": "Scheduled jobs (backup, reminders, AI, summary)"}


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
    return fixed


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
    backlog = await db.processing_jobs.count_documents({"status": "queued", "run_at": {"$lt": ago(1800)}})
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
        out["ai_review"] = (ok, ("Every review slot in the last 24 h completed" if ok else f"Review not completed for {', '.join(missed)} (Dublin)")
                            + ("" if ok or not lr else f"; last run {lr.get('status')}: {str(lr.get('detail') or '')[:160]}"))
    tick = await db.clock_state.find_one({"_id": "tick"})
    if tick:  # once the yard clock has started, a silent clock or a failed job is an alert
        bad = [r["run_id"] for r in await db.cron_runs.find({"run_id": {"$regex": "^clock:"}, "status": "failed", "at": {"$gte": ago(86400)}}, {"_id": 0, "run_id": 1}).to_list(20)]
        ok = not _stale(tick["at"], 0.75) and not bad
        out["yard_clock"] = (ok, "Scheduled jobs running" if ok else ("Scheduler has not ticked for over 45 minutes" if _stale(tick["at"], 0.75) else f"Failed: {', '.join(bad)}"))
    last = await db.cron_runs.find_one({"kind": "backup", "status": {"$in": ["done", "failed"]}}, {"_id": 0}, sort=[("at", -1)])
    good = await db.cron_runs.find_one({"kind": "backup", "status": "done"}, {"_id": 0, "at": 1}, sort=[("at", -1)])
    ok = bool(good) and not _stale(good["at"], 30) and (last or {}).get("status") != "failed"
    out["backup"] = (ok, f"Last good backup {str((good or {}).get('at') or 'never')[:16].replace('T', ' ')} UTC"
                     + ("" if ok else f"; last run {(last or {}).get('status', 'none')}: {str((last or {}).get('error') or '')[:160]}"))
    return out


async def _email(opened: list, recovered: list):
    to = (os.environ.get("RELIABILITY_ALERT_EMAIL") or "").strip()
    if not to or not (opened or recovered):
        return
    from emailer import send_email, EMAIL_FROM_NAME
    rows = "".join(f'<tr><td style="padding:6px 0;color:#991b1b"><strong>Problem:</strong> {escape(LABELS.get(a["key"], a["key"]))} — {escape(a["detail"])}</td></tr>' for a in opened)
    rows += "".join(f'<tr><td style="padding:6px 0;color:#166534"><strong>Recovered:</strong> {escape(LABELS.get(a["key"], a["key"]))}</td></tr>' for a in recovered)
    subject = f"{EMAIL_FROM_NAME} alert: {len(opened)} problem(s) need attention" if opened else f"{EMAIL_FROM_NAME}: recovered"
    html = (f'<table role="presentation" width="100%"><tr><td style="padding:24px;font-family:Arial,sans-serif;font-size:14px;color:#1f3a2e">'
            f'<p>YardApp reliability monitor ({escape(now_iso()[:16].replace("T", " "))} UTC):</p><table role="presentation">{rows}</table>'
            f'<p>Open YardApp → You → Admin → health for details.</p>'
            f'<p style="font-size:12px;color:#888">Sent automatically by {escape(EMAIL_FROM_NAME)}. We never ask for your password by email.</p></td></tr></table>')
    try:
        await send_email(to=[to], subject=subject, html=html, idempotency_key=f"rel-{uid()}")
        await event("alert.emailed", f"{len(opened)} problem(s), {len(recovered)} recovery(ies) emailed")
    except Exception as e:
        await event("alert.email_failed", str(getattr(e, "detail", e)))


async def tick() -> dict:
    fixed = await repair()
    res = await checks()
    opened, recovered = [], []
    for key, (ok, detail) in res.items():
        a = await db.reliability_alerts.find_one({"key": key}, {"_id": 0})
        if not ok:
            due = not a or a["status"] != "open" or (a.get("emailed_at") or "") < ago(REALERT_S)
            await db.reliability_alerts.update_one({"key": key}, {"$set": {"key": key, "status": "open", "detail": detail, "last_at": now_iso(),
                                                   **({"opened_at": now_iso()} if not a or a["status"] != "open" else {}), **({"emailed_at": now_iso()} if due else {})}}, upsert=True)
            if not a or a["status"] != "open":
                await event("alert.opened", f"{LABELS.get(key, key)}: {detail}", key=key)
            if due:
                opened.append({"key": key, "detail": detail})
        elif a and a["status"] == "open":
            await db.reliability_alerts.update_one({"key": key}, {"$set": {"status": "resolved", "resolved_at": now_iso(), "detail": detail}})
            await event("alert.resolved", f"{LABELS.get(key, key)} recovered", key=key)
            recovered.append({"key": key})
    await _email(opened, recovered)
    await db.system_events.update_one({"type": "monitor.last_tick"}, {"$set": {"type": "monitor.last_tick", "at": now_iso(), "host": HOST}}, upsert=True)
    return {"fixed": fixed, "checks": {k: {"ok": v[0], "detail": v[1]} for k, v in res.items()}}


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
    return await tick()
