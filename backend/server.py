import asyncio
import time
import uuid
import logging
from collections import defaultdict, deque
from contextlib import suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from pymongo import ASCENDING, DESCENDING, IndexModel
import os

from core import db, client, log
from clerk_auth import clerk_router
import notify, tasks, chat, ai, horses, treatments, ops, dailies, ask, admin, activities, ledger, jobs, replay, security, structured, structured_edit, hri_routes, messages_ext, reliability, meds, portals, hri_declarations, hri_results, wiw, intelligence, visit_import
import notify_ops
import outcomes
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

U = lambda *f, **kw: IndexModel([(x, ASCENDING) for x in f], unique=True, **kw)
I = lambda *f: IndexModel([(x, ASCENDING) for x in f])
INDEXES = {
    "users": [U("user_id")], "horses": [U("id"), I("name"), I("barn_id", "status"), U("external_yardman_id", partialFilterExpression={"external_yardman_id": {"$gt": ""}})],
    "channels": [U("id"), U("dm_key", partialFilterExpression={"dm_key": {"$type": "string"}})], "memberships": [U("channel_id", "user_id"), I("user_id")],
    "messages": [U("id"), I("channel_id", "created_at"), U("author_id", "client_id"), I("job_id")], "attachments": [U("id"), I("hash")],
    "proposals": [U("message_id"), I("status")], "wiw_shifts": [I("date", "synced_at")], "events": [U("id"), I("horse_ids", "occurred_at"), I("local_date"), I("recorded_at"), U("idem_key", partialFilterExpression={"idem_key": {"$type": "string"}})],
    "tasks": [U("id"), I("assignee_id", "status"), I("due_at"), U("occurrence_key", partialFilterExpression={"occurrence_key": {"$type": "string"}})],
    "task_transitions": [I("task_id")], "jobs": [U("dedupe_key"), I("status", "run_at"), I("payload.task_id")],
    "outbox": [I("status", "created_at")], "notifications": [U("dedupe_key"), I("user_id", "created_at")],
    "push_subscriptions": [U("endpoint")], "administrations": [U("occurrence_key"), I("horse_id", "local_date"),
                        U("med_key", partialFilterExpression={"med_key": {"$type": "string"}}), U("client_id", partialFilterExpression={"client_id": {"$type": "string"}}),
                        I("instruction_id", "scheduled_date")],
    "treatment_instructions": [U("id"), I("horse_id")], "measurements": [I("horse_id", "occurred_at"), I("local_date")],
    "vet_jobs": [U("date", "row_id")], "farrier_jobs": [U("date", "row_id")], "clipping_jobs": [U("date", "row_id")], "chiropractor_jobs": [U("date", "row_id")], "physio_jobs": [U("date", "row_id")],
    "professional_history": [U("key"), I("horse_id", "profession", "date")], "visit_import_batches": [U("id")], "transport_trips": [U("id")], "transport_ops": [U("client_id")], "transport_slots": [U("date", "racecourse", "driver_id")], "transport_journeys": [U("date", "racecourse", "horse_id")], "intelligence_suggestions": [U("fp"), I("status", "created_at")],
    "service_requests": [I("horse_id", "status")], "audit": [I("at"), I("entity", "entity_id")],
    "mailbox_ingestions": [U("message_id")], "staff_assignments": [I("barn_id", "shift")],
    "import_batches": [U("committed_checksum", partialFilterExpression={"committed_checksum": {"$type": "string"}})],
    "operations": [U("id"), I("horse_ids", "occurred_date"), I("group", "occurred_date"), I("needs_review"), I("occurred_date"), I("day_keys"), I("history.at")],
    "processing_jobs": [U("key"), I("status", "run_at"), I("message_id"), I("status", "msg_at"), I("channel_id", "msg_at")], "message_identity": [U("message_id")],
    "replay_items": [U("key"), I("status", "occurred_at"), I("local_date", "group"), I("run_id", "status")], "replay_files": [U("hash")],
    "replay_runs": [I("status")], "processing_recovery_runs": [I("started_at")], "write_journal": [I("status", "at"), I("collection", "record_id")],
    "plans": [U("id"), I("horse_id", "status", "planned_date"), I("horse_ids")], "observations": [U("id")], "ai_cache": [U("key")],
    "structured_entries": [U("id"), I("message_id")], "system_events": [I("at"), I("type", "at")], "reliability_alerts": [U("key")],
    "client_reports": [U("device_id")],
}
VALIDATORS = {
    "operations": {"required": ["id", "state"], "properties": {"id": {"bsonType": "string"}, "horse_ids": {"bsonType": "array"},
                   "state": {"enum": ["observed", "instructed", "planned", "rescheduled", "cancelled", "reported_completed", "verified_completed", "confirmed_not_done", "mixed"]}}},
    "treatment_instructions": {"required": ["id", "horse_id", "status"], "properties": {"status": {"enum": ["draft", "active", "stopped", "completed", "cancelled"]}}},
    "processing_jobs": {"required": ["id", "key", "message_id", "status"], "properties": {"status": {"enum": ["queued", "running", "done", "failed_permanent"]}}},
}


async def ensure_validation():
    """Database-level validation (moderate: existing non-conforming legacy documents can still be updated, new ones must conform)."""
    names = await db.list_collection_names()
    for coll, schema in VALIDATORS.items():
        try:
            if coll not in names:
                await db.create_collection(coll)
            await db.command("collMod", coll, validator={"$jsonSchema": {"bsonType": "object", **schema}}, validationLevel="moderate", validationAction="error")
        except Exception as exc:
            log.error("ensure_validation(%s): %s", coll, exc)



async def ensure_indexes():
    failed = []
    for coll, models in INDEXES.items():
        for m in models:
            try:
                await db[coll].create_indexes([m])
            except Exception as exc:
                failed.append(f"{coll}: {exc}")
                log.error("ensure_indexes(%s): %s", coll, exc)
    if failed:  # reported to the administrator by the reliability monitor (a missing unique index means duplicates are not blocked)
        from core import set_config
        await set_config("index_failures", {"at": __import__("core").now_iso(), "failed": failed[:20]}, "system")


app = FastAPI(title="YardApp API")
_hits: dict = defaultdict(deque)
# Per person, not per internet address: a whole yard shares one Wi-Fi address. Sends have their own allowance so background
# refreshes never use up the room for a message. The per-address ceiling only stops floods (and anyone not signed in).
LIMITS = {"user": 600, "user_write": 240, "ip_signed_in": 20000, "ip_anon": 600}


def _who(request: Request) -> str | None:
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    from clerk_auth import VERIFIED
    uid_ = VERIFIED.get(hash(auth[7:]))
    # a token not yet checked (a fresh one, or a forged one) is counted against its address, never against a named person
    return f"u:{uid_}" if uid_ else None


def _over(key: str, cap: int, now: float) -> bool:
    q = _hits[key]  # oldest first; only the last minute is kept
    while q and q[0] <= now - 60:
        q.popleft()
    if len(q) >= cap:
        return True
    q.append(now)
    return False


def _limit(request: Request, ip: str) -> bool:
    now = time.time()
    if len(_hits) > 20000:  # forget idle counters
        for k in [k for k, v in _hits.items() if not v or v[-1] < now - 60]:
            _hits.pop(k, None)
    who = _who(request)
    if not who:
        return _over(f"ip:{ip}", LIMITS["ip_anon"], now)
    if _over(f"ipa:{ip}", LIMITS["ip_signed_in"], now):
        return True
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        return _over(f"w:{who}", LIMITS["user_write"], now)
    return _over(f"r:{who}", LIMITS["user"], now)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0]
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        hit = _limit(request, ip)
        if hit:
            return JSONResponse({"detail": "Rate limit exceeded", "retry_after": 10}, status_code=429, headers={"Retry-After": "10"})
    t = time.time()
    env = request.headers.get("x-yard-env")
    if env:
        from core import ENVS, CURRENT_ENV, env_switch_allowed
        if env not in ENVS or not env_switch_allowed():
            return JSONResponse({"detail": "Environment selection is not available here"}, status_code=403)
        CURRENT_ENV.set(env)
        # viewing replayed history is read-only apart from the replay controls and Ask YardApp
        if env == "replay" and request.method not in ("GET", "HEAD") and not request.url.path.startswith(("/api/admin/replay", "/api/ask", "/api/admin/security")):
            return JSONResponse({"detail": "Replay data is read-only"}, status_code=403)
        # fictional test data: only the test controls and Ask may write (no Accounts, Yardman, chat or notification side effects)
        if env == "fictional" and request.method not in ("GET", "HEAD") and not request.url.path.startswith(("/api/admin/replay", "/api/ask")):
            return JSONResponse({"detail": "Fictional test data is read-only"}, status_code=403)
    resp = await call_next(request)
    resp.headers["X-Request-ID"] = rid
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        log.info("rid=%s %s %s %s %dms", rid, request.method, request.url.path, resp.status_code, (time.time() - t) * 1000)
    return resp


@app.get("/api/health")
async def health():
    return {"ok": True}


app.include_router(clerk_router)
for m in (notify, tasks, chat, ai, horses, treatments, ops, dailies, ask, admin, activities, ledger, jobs, replay, security, structured, structured_edit, hri_routes, messages_ext, reliability, meds, portals, hri_declarations, hri_results, wiw, intelligence, visit_import, notify_ops):
    app.include_router(m.router)
app.include_router(outcomes.router, prefix="/api")

app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
async def startup():
    import jobs
    from core import ENVS, CURRENT_ENV, env_switch_allowed
    app.state.stop = asyncio.Event()
    app.state.bg = []

    async def per_env(env):
        CURRENT_ENV.set(env)
        await ensure_indexes()
        await ensure_validation()
        with suppress(Exception):
            await ledger.recover()
        if env in ("replay", "fictional"):
            await replay.resume_runs()
        await jobs.run_workers(env, app.state.stop)
    with suppress(Exception):
        CURRENT_ENV.set("main")
        await hri_routes.startup()
    # duplicate protections (unique indexes) exist before the app answers its first request
    CURRENT_ENV.set("main")
    await ensure_indexes()
    for env in (ENVS if env_switch_allowed() else ["main"]):
        app.state.bg.append(asyncio.create_task(per_env(env)))
    app.state.index_task = app.state.bg[0]
    CURRENT_ENV.set("main")
    for name in {ENVS["main"], ENVS["replay"]}:  # throwaway records left by a restore check this restart interrupted
        with suppress(Exception):
            await asyncio.to_thread(security.sweep_restore_leftovers, name)
    with suppress(Exception):
        await reliability.record_boot()
    app.state.bg.append(asyncio.create_task(reliability.monitor_loop(app.state.stop)))
    app.state.bg.append(asyncio.create_task(intelligence.loop(app.state.stop)))
    app.state.bg.append(asyncio.create_task(ledger.recover_loop(app.state.stop)))
    app.state.worker = asyncio.create_task(notify.run_worker())
    await notify.schedule_job("materialize", time.strftime("%Y-%m-%dT%H:00:00+00:00", time.gmtime()), {}, f"mat:boot:{time.strftime('%Y%m%d%H', time.gmtime())}")
    with suppress(Exception):
        from storage import init_storage
        await asyncio.to_thread(init_storage)
    from seed import seed
    from safety import unsafe_reasons
    if os.environ.get("SEED_DEMO", "").lower() == "on" and not unsafe_reasons():
        with suppress(Exception):
            await seed()
    with suppress(Exception):
        from core import tasks_enabled, now_iso, find_all
        if not tasks_enabled():
            from treatments import schedule_dose_alerts
            for a in await find_all("administrations", {"status": "due", "due_at": {"$gt": now_iso()}}, limit=2000):
                await schedule_dose_alerts(a)



@app.on_event("shutdown")
async def shutdown():
    app.state.stop.set()
    with suppress(Exception):
        from core import CURRENT_ENV
        CURRENT_ENV.set("main")
        await reliability.record_shutdown()
    hri_routes.shutdown()
    for t in (*app.state.bg, app.state.worker):
        t.cancel()
    client.close()
