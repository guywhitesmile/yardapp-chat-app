"""Persistent message-processing queue. A message is stored first; then a job keyed by (message, prompt version) is created.
Workers claim jobs atomically with an expiring lease and a per-attempt token; every result write is conditional on that token,
so an expired worker can never overwrite a newer attempt. Ordering: a job waits while an earlier message in the same group is
unfinished, or while an earlier message in any group posted within DEPENDENCY_WINDOW_S is unfinished (cross-group context).
A periodic recovery scan (no age limit) creates jobs for any stored message that has none."""
import asyncio
import os
import socket
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core import db, uid, now_iso, now_dt, log, require_perm, find_all, CURRENT_ENV, get_config, set_config
from pydantic import BaseModel

router = APIRouter(prefix="/api")
LEASE_S = 240
MAX_ATTEMPTS = 5
BACKOFF = (10, 30, 120, 600)
DEPENDENCY_WINDOW_S = int(os.environ.get("PROCESSING_DEPENDENCY_WINDOW_S", "1800"))
RECOVERY_S = int(os.environ.get("PROCESSING_RECOVERY_S", "300"))
WORKERS = int(os.environ.get("PROCESSING_WORKERS", "4"))
HOST = socket.gethostname()
UNFINISHED = ["queued", "running"]
ELIGIBLE = {"analyse": {"$ne": False}, "system": {"$ne": True}, "ai_skipped": {"$exists": False},
            "$or": [{"text": {"$gt": ""}}, {"transcript": {"$gt": ""}}, {"attachment_ids.0": {"$exists": True}}]}


def job_key(message_id: str, version: str) -> str:
    return f"{message_id}|{version}"


def author_snapshot(member: dict) -> dict:
    return {k: v for k, v in member.items() if k != "_id"}


async def horse_keys(text: str) -> list:
    """Horses named in the message (register names/aliases): cross-group ordering only applies between messages about the same horse."""
    t = f" {(text or '').lower()} "
    hs = await find_all("horses", {}, limit=5000, proj={"_id": 0, "id": 1, "name": 1, "stable_name": 1, "aliases": 1})
    return sorted({h["id"] for h in hs for n in [h.get("name"), h.get("stable_name"), *(h.get("aliases") or [])] if n and len(n) > 2 and n.lower() in t})


async def enqueue(msg: dict, actor, force: bool = False, reason: str = "new_message", identity: str = "posting_snapshot") -> dict | None:
    """`actor` is the posting member snapshot (authority at posting time) or a bare user id (identity then recorded as a fallback)."""
    from ai import PROMPT_VERSION
    ch = await db.channels.find_one({"id": msg.get("channel_id")}, {"_id": 0, "confidential": 1, "restricted": 1})
    if not ch or ch.get("confidential") or ch.get("restricted"):  # confidential chats never enter the AI queue at all
        return None
    snap = author_snapshot(actor) if isinstance(actor, dict) else None
    actor_id = actor["user_id"] if isinstance(actor, dict) else actor
    key = job_key(msg["id"], PROMPT_VERSION) + (f"|re{now_iso()}" if force else "")
    job = {"id": uid(), "key": key, "message_id": msg["id"], "channel_id": msg.get("channel_id"), "msg_at": msg.get("created_at") or now_iso(),
           "horse_keys": await horse_keys(f"{msg.get('text') or ''} {msg.get('transcript') or ''}"),
           "actor_id": actor_id, "member": snap, "identity": identity if snap else "current_role_fallback (original not recorded)",
           "force": force, "reason": reason, "prompt_version": PROMPT_VERSION, "status": "queued", "attempts": 0, "run_at": now_iso(),
           "lease_until": None, "token": None, "created_at": now_iso(), "history": []}
    try:
        await db.processing_jobs.insert_one(job)
    except DuplicateKeyError:
        return None
    await db.messages.update_one({"id": msg["id"]}, {"$set": {"processing": "queued", "job_id": job["id"]}})
    return job


async def blocked(job: dict) -> bool:
    at = job.get("msg_at") or job.get("created_at") or now_iso()  # older jobs may predate msg_at
    lo = (datetime.fromisoformat(at) - timedelta(seconds=DEPENDENCY_WINDOW_S)).isoformat()
    keys = job.get("horse_keys") or []
    near = {"msg_at": {"$gte": lo}, "horse_keys": {"$in": keys}}
    # same group: wait for earlier messages unless both name horses, the horses differ and the authors differ
    same = {"channel_id": job.get("channel_id")} if not keys else \
        {"channel_id": job.get("channel_id"), "$or": [{"horse_keys": {"$size": 0}}, {"horse_keys": {"$in": keys}}, {"actor_id": job.get("actor_id")}]}
    return bool(await db.processing_jobs.find_one({"id": {"$ne": job["id"]}, "status": {"$in": UNFINISHED}, "msg_at": {"$lt": at},
                                                  "$or": [same, near]}, {"_id": 1}))


async def claim(worker: str, scan: int = 25) -> dict | None:
    if not (await get_config("ai_processing", {"enabled": False})).get("enabled", False):
        return None  # AI reading switched off by an administrator: messages stay queued (nothing lost) and the app works as normal
    import intelligence
    if (await intelligence.settings()).get("enabled"):
        return None  # one coordinated intelligence system: while the contextual review runs, per-message extraction never competes with it
    now = now_iso()
    cands = await find_all("processing_jobs", {"$or": [{"status": "queued", "run_at": {"$lte": now}}, {"status": "running", "lease_until": {"$lt": now}}]},
                           sort=[("msg_at", 1)], limit=scan, proj={"_id": 0, "id": 1, "msg_at": 1, "created_at": 1, "channel_id": 1, "status": 1, "token": 1, "attempts": 1,
                                                                    "horse_keys": 1, "actor_id": 1})
    for c in cands:
        c.setdefault("token", None)
        c.setdefault("attempts", 0)
        if c["status"] == "running" and c["attempts"] >= MAX_ATTEMPTS:
            await db.processing_jobs.update_one({"id": c["id"], "token": c["token"], "status": "running"},
                                                {"$set": {"status": "failed_permanent", "error": "lease expired repeatedly", "finished_at": now, "token": None}})
            continue
        if await blocked(c):
            continue
        token = uid()
        job = await db.processing_jobs.find_one_and_update(
            {"id": c["id"], "status": c["status"], "token": c["token"]},
            {"$set": {"status": "running", "worker": worker, "token": token, "lease_until": (now_dt() + timedelta(seconds=LEASE_S)).isoformat(), "started_at": now},
             "$inc": {"attempts": 1}, "$push": {"history": {"at": now, "attempt": c["attempts"] + 1, "worker": worker,
                                                             **({"error": "previous lease expired"} if c["status"] == "running" else {})}}},
            return_document=ReturnDocument.AFTER, projection={"_id": 0})
        if job:
            return job
    return None


def _mine(job):
    return {"id": job["id"], "token": job["token"], "status": "running"}


async def run_job(job: dict):
    from ai import process_message
    from core import get_member_by_user
    msg = await db.messages.find_one({"id": job["message_id"]}, {"_id": 0})
    if not msg:
        return await finish(job, "failed_permanent", "message no longer exists")
    member = job.get("member") or await original_identity(msg["id"]) or await get_member_by_user(job["actor_id"])
    if not member:
        return await finish(job, "failed_permanent", "author no longer active")
    t0 = now_dt()
    try:
        await asyncio.wait_for(process_message(member, msg, force=job.get("force", False), job_id=job["id"]), timeout=LEASE_S - 20)
        p = await db.proposals.find_one({"message_id": msg["id"]}, {"_id": 0, "status": 1, "error": 1})
        if p and p.get("status") == "failed":
            raise RuntimeError(p.get("error") or "analysis failed")
        await finish(job, "done", None, (now_dt() - t0).total_seconds())
    except Exception as e:
        reason = "timeout" if isinstance(e, asyncio.TimeoutError) else str(e)[:300]
        if job["attempts"] >= MAX_ATTEMPTS:
            return await finish(job, "failed_permanent", reason)
        delay = BACKOFF[min(job["attempts"] - 1, len(BACKOFF) - 1)]
        r = await db.processing_jobs.update_one(_mine(job), {"$set": {"status": "queued", "run_at": (now_dt() + timedelta(seconds=delay)).isoformat(),
                                                                       "lease_until": None, "token": None},
                                                              "$push": {"history": {"at": now_iso(), "attempt": job["attempts"], "error": reason}}})
        if r.modified_count:
            log.warning("job %s retry in %ss: %s", job["id"], delay, reason)
        else:
            log.warning("job %s: stale attempt result discarded (lease lost)", job["id"])


async def finish(job, status, reason, secs=None) -> bool:
    r = await db.processing_jobs.update_one(_mine(job), {"$set": {"status": status, "finished_at": now_iso(), "error": reason, "duration_s": secs,
                                                                   "lease_until": None, "token": None},
                                                          "$push": {"history": {"at": now_iso(), "attempt": job["attempts"], "status": status, "error": reason}}})
    if not r.modified_count:
        log.warning("job %s: stale attempt result discarded (lease lost)", job["id"])
        return False
    await db.messages.update_one({"id": job["message_id"]}, {"$set": {"processing": "done" if status == "done" else "failed"}})
    return True


async def original_identity(message_id: str) -> dict | None:
    d = await db.message_identity.find_one({"message_id": message_id}, {"_id": 0, "snapshot": 1})
    return (d or {}).get("snapshot")


async def recover_missing(batch: int = 500) -> dict:
    """Every eligible stored message without a job gets one, whatever its age. Messages from before job ids were
    recorded are backfilled from existing jobs or proposals. Each run is recorded for administrators."""
    started, created, backfilled, scanned = now_iso(), 0, 0, 0
    async for m in db.messages.find({**ELIGIBLE, "job_id": {"$exists": False}},
                                    {"_id": 0, "id": 1, "channel_id": 1, "author_id": 1, "created_at": 1}).limit(batch):
        scanned += 1
        prior = await db.processing_jobs.find_one({"message_id": m["id"]}, {"_id": 0, "id": 1}) or \
            await db.proposals.find_one({"message_id": m["id"]}, {"_id": 0, "id": 1})
        if prior:
            await db.messages.update_one({"id": m["id"]}, {"$set": {"job_id": prior["id"]}})
            backfilled += 1
        elif await enqueue(m, await original_identity(m["id"]) or m["author_id"], reason="recovered_missing_job"):
            created += 1
    ch = await db.channels.find_one({"confidential": True}, {"_id": 0, "id": 1})
    run = {"id": uid(), "started_at": started, "finished_at": now_iso(), "scanned": scanned, "created": created, "backfilled": backfilled,
           "remaining": await db.messages.count_documents({**ELIGIBLE, "job_id": {"$exists": False}}), "confidential_channel_seen": bool(ch)}
    await db.processing_recovery_runs.insert_one({**run})
    if created:
        log.warning("processing recovery: created %d missing jobs", created)
    return run


async def recovery_loop(stop: asyncio.Event):
    while not stop.is_set():
        try:
            await recover_missing()
        except Exception as e:
            log.error("recovery scan: %s", e)
        try:
            await asyncio.wait_for(stop.wait(), timeout=RECOVERY_S)
        except asyncio.TimeoutError:
            pass


async def requeue_own_interrupted() -> int:
    """Only jobs held by workers of THIS host's previous process are requeued; other instances keep their leases."""
    return (await db.processing_jobs.update_many({"status": "running", "worker": {"$regex": f"^{HOST}/"}},
                                                 {"$set": {"status": "queued", "run_at": now_iso(), "lease_until": None, "token": None},
                                                  "$push": {"history": {"at": now_iso(), "error": "interrupted by server restart"}}})).modified_count


async def run_workers(env: str, stop: asyncio.Event):
    CURRENT_ENV.set(env)
    await db.processing_jobs.update_many({"msg_at": {"$exists": False}}, [{"$set": {"msg_at": "$created_at"}}])
    n = await requeue_own_interrupted()
    if n:
        log.warning("processing: requeued %d jobs interrupted by restart (%s)", n, env)
    await asyncio.gather(recovery_loop(stop), *(worker_loop(env, f"{HOST}/w-{env}-{i}", stop) for i in range(WORKERS)))


async def worker_loop(env: str, name: str, stop: asyncio.Event):
    CURRENT_ENV.set(env)
    wid = f"{name}:{uid()[:6]}"
    while not stop.is_set():
        try:
            job = await claim(wid)
            if job:
                await run_job(job)
                continue
        except Exception as e:
            log.error("worker %s: %s", wid, e)
        try:
            await asyncio.wait_for(stop.wait(), timeout=1.5)
        except asyncio.TimeoutError:
            pass


@router.get("/admin/processing")
async def processing_status(member: dict = Depends(require_perm("users.manage"))):
    counts = {s: await db.processing_jobs.count_documents({"status": s}) for s in ("queued", "running", "done", "failed_permanent")}
    failed = await find_all("processing_jobs", {"status": "failed_permanent"}, sort=[("finished_at", -1)], limit=50, proj={"_id": 0, "member": 0, "token": 0})
    runs = await find_all("processing_recovery_runs", {}, sort=[("started_at", -1)], limit=10, proj={"_id": 0})
    fallback = await db.processing_jobs.count_documents({"identity": {"$regex": "^current_role_fallback"}})
    return {"counts": counts, "failed": failed, "recovery_runs": runs, "recovery_interval_s": RECOVERY_S,
            "dependency_window_s": DEPENDENCY_WINDOW_S, "workers": WORKERS, "identity_fallback_jobs": fallback,
            "ai_enabled": (await get_config("ai_processing", {"enabled": False})).get("enabled", False)}


class AiSwitchIn(BaseModel):
    enabled: bool


@router.post("/admin/processing/switch")
async def ai_switch(body: AiSwitchIn, member: dict = Depends(require_perm("users.manage"))):
    """Turns AI reading of normal messages on or off. Off: messages stay queued and are read when it is turned back on."""
    await set_config("ai_processing", {"enabled": body.enabled, "by": member["user_id"], "by_name": member.get("name"), "at": now_iso()}, member["user_id"])
    return {"ai_enabled": body.enabled}


@router.post("/admin/processing/recover")
async def api_recover_missing(member: dict = Depends(require_perm("users.manage"))):
    return await recover_missing()


@router.post("/admin/processing/{jid}/retry")
async def retry(jid: str, member: dict = Depends(require_perm("users.manage"))):
    await db.processing_jobs.update_one({"id": jid, "status": "failed_permanent"}, {"$set": {"status": "queued", "attempts": 0, "run_at": now_iso(), "token": None},
                                                                                     "$push": {"history": {"at": now_iso(), "by": member["user_id"], "status": "manual_retry"}}})
    return {"ok": True}
