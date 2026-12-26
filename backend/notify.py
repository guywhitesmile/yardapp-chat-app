import os
import json
import asyncio
from datetime import timedelta, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core import (db, uid, now_iso, now_dt, parse_dt, TZ, log, find_all, active_member, get_config, clean)

router = APIRouter(prefix="/api")
DEFAULT_NOTIFY = {"reminder_minutes": [30, 5], "ack_timeout_minutes": 15, "overdue_escalation_minutes": 15,
                  "quiet_start": "21:00", "quiet_end": "06:30", "lockscreen_details": False}
JOB_HANDLERS = {}
OUTBOX_HANDLERS = {}


async def notify_cfg() -> dict:
    return {**DEFAULT_NOTIFY, **(await get_config("notifications", {}) or {})}


def _in_quiet(dt_utc: datetime, cfg) -> datetime | None:
    loc = dt_utc.astimezone(TZ)
    qs, qe = [datetime.strptime(x, "%H:%M").time() for x in (cfg["quiet_start"], cfg["quiet_end"])]
    t = loc.time()
    quiet = (t >= qs or t < qe) if qs > qe else (qs <= t < qe)
    if not quiet:
        return None
    end = loc.replace(hour=qe.hour, minute=qe.minute, second=0, microsecond=0)
    if end <= loc:
        end += timedelta(days=1)
    return end.astimezone(dt_utc.tzinfo)


async def schedule_job(jtype: str, run_at: str, payload: dict, dedupe_key: str) -> bool:
    try:
        await db.jobs.insert_one({"id": uid(), "type": jtype, "run_at": run_at, "payload": payload, "status": "queued",
                                  "attempts": 0, "dedupe_key": dedupe_key, "created_at": now_iso()})
        return True
    except DuplicateKeyError:
        return False


async def cancel_jobs(task_id: str, reason: str):
    await db.jobs.update_many({"payload.task_id": task_id, "status": "queued"},
                              {"$set": {"status": "cancelled", "cancel_reason": reason, "updated_at": now_iso()}})


async def notify(user_id: str, title: str, body: str, link: str = "/", urgent: bool = False, task_id: str | None = None,
                 dedupe_key: str | None = None, kind: str = "task"):
    """In-app inbox item (always) + queued push attempts per device. Never claims delivery."""
    from core import CURRENT_ENV, SIM_NOW
    if not user_id or os.environ.get("NOTIFICATIONS_OFF", "").lower() in ("1", "on", "true") or CURRENT_ENV.get() in ("replay", "fictional") or SIM_NOW.get():
        return None  # replay and fictional tests never notify anyone
    n = {"id": uid(), "user_id": user_id, "title": title, "body": body, "link": link, "urgent": urgent, "task_id": task_id,
         "kind": kind, "created_at": now_iso(), "read_at": None, "opened_at": None,
         "dedupe_key": dedupe_key or uid(), "push_status": "no_device"}
    try:
        await db.notifications.insert_one(n)
    except DuplicateKeyError:
        return None
    subs = await find_all("push_subscriptions", {"user_id": user_id, "status": "active"})
    if subs:
        cfg = await notify_cfg()
        run = now_dt()
        if not urgent:
            run = _in_quiet(run, cfg) or run
        await db.notifications.update_one({"id": n["id"]}, {"$set": {"push_status": "queued" if run <= now_dt() else "deferred_quiet_hours"}})
        for s in subs:
            att = {"id": uid(), "notification_id": n["id"], "subscription_id": s["id"], "user_id": user_id,
                   "status": "queued", "created_at": now_iso(), "history": [{"status": "queued", "at": now_iso()}]}
            await db.notification_attempts.insert_one(att)
            await schedule_job("push_send", run.isoformat(), {"attempt_id": att["id"]}, f"push:{att['id']}")
    return clean(n)


async def unread_total(user_id: str) -> int:
    """Unread chat messages across the user's non-archived chats: the number on the home-screen app icon."""
    total = 0
    for m in await find_all("memberships", {"user_id": user_id, "archived": {"$ne": True}}):
        total += await db.messages.count_documents({"channel_id": m["channel_id"], "author_id": {"$ne": user_id},
                                                    "created_at": {"$gt": m.get("last_read_at") or ""}})
    return total


KIND_PREVIEW = {"photo": "📷 Photo", "photos": "📷 Photos", "voice": "🎤 Voice message", "document": "📄 Document", "video": "🎥 Video"}


async def message_push(msg: dict, author: dict, cid: str):
    """WhatsApp-style notification to every other member, unless they muted the chat or have the app open right now."""
    try:
        ch = await db.channels.find_one({"id": cid}, {"_id": 0, "name": 1, "type": 1})
        if not ch:
            await db.messages.update_one({"id": msg["id"]}, {"$set": {"push_pending": False}})
            return
        others = [m for m in await find_all("memberships", {"channel_id": cid, "user_id": {"$ne": author["user_id"]}}) if not m.get("muted")]
        fresh = (now_dt() - timedelta(seconds=12)).isoformat()
        on_screen = {p["user_id"] for p in await find_all("presence", {"user_id": {"$in": [m["user_id"] for m in others]}, "at": {"$gt": fresh}})}
        text = (msg.get("text") or "").strip()
        kind = msg.get("kind") or "text"
        if kind == "structured":
            text = " — ".join(text.splitlines()[:2])
        elif kind in KIND_PREVIEW:
            text = f"{KIND_PREVIEW[kind]}{(': ' + text) if text else ''}"
        text = text[:180] or "New message"
        who = author.get("name") or "Someone"
        group = ch.get("type") == "group"
        for m in others:
            if m["user_id"] in on_screen:
                continue  # the app is open: it shows its own banner and chime instead
            mentioned = m["user_id"] in (msg.get("mentions") or [])
            await notify(m["user_id"], ch["name"] if group else who, f"{who}: {text}" if group else text, f"/chat/{cid}", urgent=True,
                         dedupe_key=f"msg:{msg['id']}:{m['user_id']}", kind="mention" if mentioned else "message")
        await db.messages.update_one({"id": msg["id"]}, {"$set": {"push_pending": False}})  # unfinished ones are picked up by the reliability monitor
    except Exception as e:
        log.error("message push for %s failed: %s", msg.get("id"), e)


async def _push_send(payload):
    att = await db.notification_attempts.find_one({"id": payload["attempt_id"]}, {"_id": 0})
    if not att or att["status"] != "queued":
        return
    sub = await db.push_subscriptions.find_one({"id": att["subscription_id"]}, {"_id": 0})
    n = await db.notifications.find_one({"id": att["notification_id"]}, {"_id": 0})
    if not sub or sub["status"] != "active" or not n:
        await _att(att["id"], "cancelled")
        return
    if not (sub.get("user_id") == att.get("user_id") == n.get("user_id")):  # the device must belong to this notification's person (shared phone, account switch)
        await _att(att["id"], "cancelled_recipient_mismatch")
        return
    import notify_ops
    if not await notify_ops.still_relevant(n):  # a held reminder whose work was resolved meanwhile is not sent
        await _att(att["id"], "cancelled_resolved")
        await db.notifications.update_one({"id": n["id"]}, {"$set": {"push_status": "cancelled_resolved"}})
        return
    cfg = await notify_cfg()
    body = n["body"] if (n.get("kind") in ("message", "mention", "approval", "supplier_change") or cfg["lockscreen_details"] or sub.get("show_details")) else "You have a new YardApp update"
    title = n["title"] if n.get("kind") in ("message", "mention", "approval", "supplier_change") else "YardApp"
    data = json.dumps({"title": title, "body": body, "url": n["link"], "nid": n["id"], "badge": await unread_total(att["user_id"]), "kind": n.get("kind")})
    from pywebpush import webpush, WebPushException
    try:
        await asyncio.to_thread(webpush, subscription_info=sub["subscription"], data=data,
                                vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                                vapid_claims={"sub": os.environ["VAPID_CLAIM_EMAIL"]}, ttl=3600)
        await _att(att["id"], "provider_accepted")
        await db.notifications.update_one({"id": n["id"]}, {"$set": {"push_status": "provider_accepted"}})
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        if code in (404, 410):
            await db.push_subscriptions.update_one({"id": sub["id"]}, {"$set": {"status": "revoked", "revoked_at": now_iso()}})
            await _att(att["id"], "failed_subscription_revoked")
            await db.notifications.update_one({"id": n["id"]}, {"$set": {"push_status": "failed"}})
            return
        raise


async def _att(aid, status):
    await db.notification_attempts.update_one({"id": aid}, {"$set": {"status": status, "updated_at": now_iso()},
                                                            "$push": {"history": {"status": status, "at": now_iso()}}})


JOB_HANDLERS["push_send"] = _push_send


async def run_worker():
    """Durable job loop: jobs and outbox are persisted in MongoDB; survives restarts."""
    while True:
        try:
            await _tick()
        except Exception as e:
            log.error("worker tick failed: %s", e)
        await asyncio.sleep(10)


async def _tick():
    for _ in range(50):
        job = await db.jobs.find_one_and_update({"status": "queued", "run_at": {"$lte": now_iso()}},
                                                {"$set": {"status": "running", "started_at": now_iso()}},
                                                sort=[("run_at", 1)], projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not job:
            break
        try:
            await JOB_HANDLERS[job["type"]](job["payload"])
            await db.jobs.update_one({"id": job["id"]}, {"$set": {"status": "done", "finished_at": now_iso()}})
        except Exception as e:
            attempts = job["attempts"] + 1
            dead = attempts >= 5
            await db.jobs.update_one({"id": job["id"]}, {"$set": {
                "status": "dead" if dead else "queued", "attempts": attempts, "last_error": str(e)[:300],
                "run_at": (now_dt() + timedelta(seconds=30 * 2 ** attempts)).isoformat()}})
            if dead and job["type"] == "push_send":
                await _att(job["payload"]["attempt_id"], "failed")
    for _ in range(100):
        ev = await db.outbox.find_one_and_update({"status": "pending"}, {"$set": {"status": "processing"}},
                                                 sort=[("created_at", 1)], projection={"_id": 0})
        if not ev:
            break
        try:
            h = OUTBOX_HANDLERS.get(ev["type"])
            if h:
                await h(ev["payload"])
            await db.outbox.update_one({"id": ev["id"]}, {"$set": {"status": "done", "processed_at": now_iso()}})
        except Exception as e:
            a = ev["attempts"] + 1
            await db.outbox.update_one({"id": ev["id"]}, {"$set": {"status": "dead" if a >= 5 else "pending", "attempts": a, "last_error": str(e)[:300]}})


# ---------------- API ----------------
class SubIn(BaseModel):
    subscription: dict
    device_label: str = ""
    show_details: bool = False


@router.get("/push/public-key")
async def push_key():
    return {"key": os.environ["VAPID_PUBLIC_KEY"]}


@router.post("/push/subscribe")
async def subscribe(body: SubIn, member: dict = Depends(active_member)):
    ep = body.subscription.get("endpoint")
    if not ep:
        raise HTTPException(400, "Invalid subscription")
    await db.push_subscriptions.update_one({"endpoint": ep}, {"$set": {
        "user_id": member["user_id"], "subscription": body.subscription, "status": "active", "device_label": body.device_label,
        "show_details": body.show_details, "updated_at": now_iso()}, "$setOnInsert": {"id": uid(), "created_at": now_iso()}}, upsert=True)
    sub = await db.push_subscriptions.find_one({"endpoint": ep}, {"_id": 0, "id": 1})
    await db.notification_attempts.update_many({"subscription_id": sub["id"], "status": "queued", "user_id": {"$ne": member["user_id"]}},  # account switched on this phone
                                               {"$set": {"status": "cancelled_reassigned", "updated_at": now_iso()}})
    return {"ok": True}


@router.post("/push/unsubscribe")
async def unsubscribe(body: dict, member: dict = Depends(active_member)):
    await db.push_subscriptions.update_many({"endpoint": body.get("endpoint"), "user_id": member["user_id"]},
                                            {"$set": {"status": "revoked", "revoked_at": now_iso()}})
    return {"ok": True}


@router.get("/push/devices")
async def devices(member: dict = Depends(active_member)):
    return await find_all("push_subscriptions", {"user_id": member["user_id"]}, proj={"_id": 0, "subscription": 0})


@router.post("/push/test")
async def push_test(member: dict = Depends(active_member)):
    n = await notify(member["user_id"], "Test notification", "This is a YardApp test notification", "/you", urgent=True, kind="test")
    return {"notification": n, "note": "Queued. Delivery is only reported once the push provider accepts it."}


@router.get("/notifications")
async def inbox(member: dict = Depends(active_member)):
    q = {"user_id": member["user_id"], "kind": {"$ne": "message"}}  # chat messages live in Chats, not the alerts inbox
    from core import tasks_enabled
    if not tasks_enabled():
        q["task_id"] = None
    items = await find_all("notifications", q, sort=[("created_at", -1)], limit=100)
    ids = [i["id"] for i in items]
    atts = await find_all("notification_attempts", {"notification_id": {"$in": ids}}, proj={"_id": 0, "notification_id": 1, "status": 1})
    by = {}
    for a in atts:
        by.setdefault(a["notification_id"], []).append(a["status"])
    for i in items:
        i["attempts"] = by.get(i["id"], [])
    return {"items": items, "unread": sum(1 for i in items if not i["read_at"])}


@router.post("/notifications/{nid}/opened")
async def opened(nid: str, member: dict = Depends(active_member)):
    await db.notifications.update_one({"id": nid, "user_id": member["user_id"]}, {"$set": {"opened_at": now_iso(), "read_at": now_iso()}})
    await db.notification_attempts.update_many({"notification_id": nid}, {"$set": {"opened_at": now_iso()}})
    return {"ok": True}


@router.post("/notifications/read-all")
async def read_all(member: dict = Depends(active_member)):
    await db.notifications.update_many({"user_id": member["user_id"], "read_at": None}, {"$set": {"read_at": now_iso()}})
    return {"ok": True}
