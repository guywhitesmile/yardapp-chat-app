import asyncio
import time
import uuid
import logging
from collections import defaultdict
from contextlib import suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from pymongo import ASCENDING, DESCENDING, IndexModel
import os

from core import db, client, log
from clerk_auth import clerk_router
import notify, tasks, chat, ai, horses, treatments, ops, accounts, invoices, dailies, ask, admin, activities, ledger

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

U = lambda *f, **kw: IndexModel([(x, ASCENDING) for x in f], unique=True, **kw)
I = lambda *f: IndexModel([(x, ASCENDING) for x in f])
INDEXES = {
    "users": [U("user_id")], "horses": [U("id"), I("name"), I("barn_id", "status"), U("external_yardman_id", partialFilterExpression={"external_yardman_id": {"$gt": ""}})],
    "channels": [U("id"), U("dm_key", partialFilterExpression={"dm_key": {"$type": "string"}})], "memberships": [U("channel_id", "user_id"), I("user_id")],
    "messages": [U("id"), I("channel_id", "created_at"), U("author_id", "client_id")], "attachments": [U("id"), I("hash")],
    "proposals": [U("message_id"), I("status")], "events": [U("id"), I("horse_ids", "occurred_at"), I("local_date")],
    "tasks": [U("id"), I("assignee_id", "status"), I("due_at"), U("occurrence_key", partialFilterExpression={"occurrence_key": {"$type": "string"}})],
    "task_transitions": [I("task_id")], "jobs": [U("dedupe_key"), I("status", "run_at"), I("payload.task_id")],
    "outbox": [I("status", "created_at")], "notifications": [U("dedupe_key"), I("user_id", "created_at")],
    "push_subscriptions": [U("endpoint")], "administrations": [U("occurrence_key"), I("horse_id", "local_date")],
    "treatment_instructions": [U("id"), I("horse_id")], "measurements": [I("horse_id", "occurred_at"), I("local_date")],
    "charge_candidates": [U("idempotency_key"), I("status"), I("service_date"), I("horse_id")], "invoices": [U("file_hash"), I("supplier_norm", "invoice_number")],
    "invoice_lines": [I("invoice_id")], "service_requests": [I("horse_id", "status")], "audit": [I("at"), I("entity", "entity_id")],
    "mailbox_ingestions": [U("message_id")], "staff_assignments": [I("barn_id", "shift")],
    "import_batches": [U("committed_checksum", partialFilterExpression={"committed_checksum": {"$type": "string"}})],
}


async def ensure_indexes():
    for coll, models in INDEXES.items():
        for m in models:
            try:
                await db[coll].create_indexes([m])
            except Exception as exc:
                log.error("ensure_indexes(%s): %s", coll, exc)


app = FastAPI(title="YardApp API")
_hits: dict = defaultdict(list)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0]
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        now = time.time()
        _hits[ip] = [t for t in _hits[ip] if t > now - 60][-600:]
        if len(_hits[ip]) >= 600:
            return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
        _hits[ip].append(now)
    t = time.time()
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
for m in (notify, tasks, chat, ai, horses, treatments, ops, accounts, invoices, dailies, ask, admin, activities, ledger):
    app.include_router(m.router)

app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
async def startup():
    app.state.index_task = asyncio.create_task(ensure_indexes())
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
    app.state.recover = asyncio.create_task(ledger.recover())



@app.on_event("shutdown")
async def shutdown():
    for t in (app.state.index_task, app.state.worker):
        t.cancel()
    client.close()
