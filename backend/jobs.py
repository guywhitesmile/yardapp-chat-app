"""Persistent message-processing queue. A message is stored first; then a job keyed by (message, prompt version) is created.
Workers claim jobs atomically with an expiring lease, retry with backoff, and leave permanent failures visible to admins.
A recovery scan creates jobs for any stored message that has none (crash between storage and job creation)."""
import asyncio
import os
from datetime import timedelta

from fastapi import APIRouter, Depends
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core import db, uid, now_iso, now_dt, log, require_perm, find_all, CURRENT_ENV

router = APIRouter(prefix="/api")
LEASE_S = 240
MAX_ATTEMPTS = 5
BACKOFF = (10, 30, 120, 600)


def job_key(message_id: str, version: str) -> str:
    return f"{message_id}|{version}"


async def enqueue(msg: dict, actor, force: bool = False, reason: str = "new_message") -> dict | None:
    """`actor` is the posting member (snapshot kept, so processing uses the author's effective role at posting time) or a user id."""
    from ai import PROMPT_VERSION
    snap = {k: v for k, v in actor.items() if k != "_id"} if isinstance(actor, dict) else None
    actor_id = actor["user_id"] if isinstance(actor, dict) else actor
    key = job_key(msg["id"], PROMPT_VERSION) + (f"|re{now_iso()}" if force else "")
    job = {"id": uid(), "key": key, "message_id": msg["id"], "channel_id": msg.get("channel_id"), "actor_id": actor_id, "member": snap, "force": force,
           "reason": reason, "prompt_version": PROMPT_VERSION, "status": "queued", "attempts": 0, "run_at": now_iso(),
           "lease_until": None, "created_at": now_iso(), "history": []}
    try:
        await db.processing_jobs.insert_one(job)
    except DuplicateKeyError:
        return None
    await db.messages.update_one({"id": msg["id"]}, {"$set": {"processing": "queued"}})
    return job


async def claim(worker: str) -> dict | None:
    now = now_iso()
    return await db.processing_jobs.find_one_and_update(
        {"$or": [{"status": "queued", "run_at": {"$lte": now}}, {"status": "running", "lease_until": {"$lt": now}}]},
        {"$set": {"status": "running", "worker": worker, "lease_until": (now_dt() + timedelta(seconds=LEASE_S)).isoformat(), "started_at": now},
         "$inc": {"attempts": 1}},
        sort=[("run_at", 1)], return_document=ReturnDocument.AFTER, projection={"_id": 0})


async def run_job(job: dict):
    from ai import process_message
    from core import get_member_by_user
    msg = await db.messages.find_one({"id": job["message_id"]}, {"_id": 0})
    if not msg:
        return await finish(job, "failed_permanent", "message no longer exists")
    member = job.get("member") or await get_member_by_user(job["actor_id"])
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
            await finish(job, "failed_permanent", reason)
        else:
            delay = BACKOFF[min(job["attempts"] - 1, len(BACKOFF) - 1)]
            await db.processing_jobs.update_one({"id": job["id"], "worker": job["worker"]},
                                                {"$set": {"status": "queued", "run_at": (now_dt() + timedelta(seconds=delay)).isoformat(), "lease_until": None},
                                                 "$push": {"history": {"at": now_iso(), "attempt": job["attempts"], "error": reason}}})
            log.warning("job %s retry in %ss: %s", job["id"], delay, reason)


async def finish(job, status, reason, secs=None):
    await db.processing_jobs.update_one({"id": job["id"]}, {"$set": {"status": status, "finished_at": now_iso(), "error": reason, "duration_s": secs, "lease_until": None},
                                                            "$push": {"history": {"at": now_iso(), "attempt": job["attempts"], "status": status, "error": reason}}})
    await db.messages.update_one({"id": job["message_id"]}, {"$set": {"processing": "done" if status == "done" else "failed"}})


async def recover_missing(hours: int = 72) -> int:
    """Stored messages with no job (interrupted between storage and job creation) get one now."""
    from ai import PROMPT_VERSION
    since = (now_dt() - timedelta(hours=hours)).isoformat()
    n = 0
    async for m in db.messages.find({"created_at": {"$gte": since}, "analyse": {"$ne": False}, "system": {"$ne": True},
                                     "$or": [{"text": {"$gt": ""}}, {"transcript": {"$gt": ""}}, {"attachment_ids.0": {"$exists": True}}]},
                                    {"_id": 0, "id": 1, "channel_id": 1, "author_id": 1}):
        if await db.processing_jobs.find_one({"message_id": m["id"]}, {"_id": 1}) or await db.proposals.find_one({"message_id": m["id"]}, {"_id": 1}):
            continue
        if await enqueue(m, m["author_id"], reason="recovered_missing_job"):
            n += 1
    if n:
        log.warning("processing recovery: created %d missing jobs (prompt %s)", n, PROMPT_VERSION)
    return n


WORKERS = int(os.environ.get("PROCESSING_WORKERS", "4"))


async def run_workers(env: str, stop: asyncio.Event):
    CURRENT_ENV.set(env)
    # single backend instance per environment: anything "running" at startup belonged to a process that was interrupted
    n = (await db.processing_jobs.update_many({"status": "running"}, {"$set": {"status": "queued", "run_at": now_iso(), "lease_until": None},
                                                                      "$push": {"history": {"at": now_iso(), "error": "interrupted by server restart"}}})).modified_count
    if n:
        log.warning("processing: requeued %d jobs interrupted by restart (%s)", n, env)
    await recover_missing()
    await asyncio.gather(*(worker_loop(env, f"w-{env}-{i}", stop) for i in range(WORKERS)))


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
    failed = await find_all("processing_jobs", {"status": "failed_permanent"}, sort=[("finished_at", -1)], limit=50)
    return {"counts": counts, "failed": failed}


@router.post("/admin/processing/recover")
async def api_recover_missing(member: dict = Depends(require_perm("users.manage"))):
    return {"created": await recover_missing()}


@router.post("/admin/processing/{jid}/retry")
async def retry(jid: str, member: dict = Depends(require_perm("users.manage"))):
    await db.processing_jobs.update_one({"id": jid, "status": "failed_permanent"}, {"$set": {"status": "queued", "attempts": 0, "run_at": now_iso()}})
    return {"ok": True}
