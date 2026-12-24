"""YardApp wiring for the read-only HRI sync (pattern: example_fastapi_routes.py). Every horse in care is published,
whatever its racing status. Live automation stays off until an admin enables it."""
import asyncio
import hmac
import json
import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request

import hri_sync
from hri_matching import ACTIVE, check_publishable, diff_horses, norm
from core import db, now_iso, find_all, require_perm, base_doc, record_event, log

router = APIRouter(prefix="/api")
_tasks: set = set()
SYSTEM = "hri-sync"


def _spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def notify_failure(message: str, last_success_at: str | None) -> str:
    try:
        from notify import notify
        from core import has_perm
        admins = [u for u in await find_all("users", {}, proj={"_id": 0}) if has_perm(u, "users.manage")]
        for u in admins:
            await notify(u["user_id"], "HRI sync failed", f"{message[:160]} — last success {(last_success_at or 'never')[:16]}", "/admin",
                         urgent=True, dedupe_key=f"hri-fail|{now_iso()[:13]}", kind="system")
        return f"{len(admins)} admin(s) notified in YardApp"
    except Exception as e:  # never raise
        log.error("HRI failure notification failed: %s", e)
        return "admin notification failed"


async def publish_to_yardapp(horses: list, images: dict, run_id: str) -> dict:
    state = await db.hri_settings.find_one({"_id": "app"}, {"_id": 0, "current_version": 1}) or {}
    old_version = state.get("current_version")
    prev = await db.hri_horses.find({"version": old_version}, {"_id": 0}).to_list(None) if old_version else []
    check_publishable(horses, len(prev))  # validate first; nothing is written if this fails
    changes = diff_horses(prev, horses) if prev else []
    for h, data in images.items():
        await db.hri_images.update_one({"hash": h}, {"$setOnInsert": {"hash": h, "data": data}}, upsert=True)
    version = str(uuid.uuid4())
    from core import today_local
    from ownership import observe
    observed_on = today_local()
    await db.hri_horses.insert_many([dict(h, version=version, run_id=run_id, observed_on=observed_on) for h in horses])
    # YardApp horse register: every horse in care (all statuses), matched by HRI id, else a unique exact name match
    existing = await find_all("horses", {}, proj={"_id": 0, "id": 1, "name": 1, "hri_id": 1, "test_horse": 1}, limit=20000)
    by_hri = {x["hri_id"]: x for x in existing if x.get("hri_id")}
    by_name = {}
    for x in existing:
        if not x.get("hri_id") and not x.get("test_horse"):  # made-up test horses are never linked to real HRI horses
            by_name.setdefault(norm(x.get("name")), []).append(x)
    at, added, linked = now_iso(), 0, 0
    from collections import Counter
    names_in_run = Counter(h["key"].split("#")[0] for h in horses if not by_hri.get(h["hri_id"]))
    review = []
    for h in horses:
        info = {"status": h["status"], "racing_status": h["racing_status"], "owner_name": h["owner"], "owner_account": h.get("owner_account"),
                "owner_verified": h.get("owner_verified", False), "owner_review_reason": h.get("owner_review_reason"), "owner_observed_on": observed_on,
                "colours_verified": h["verified"],
                "colours_description": h["description"], "image_hash": h["image_hash"], "in_register": True, "synced_at": at, "run_id": run_id}
        cur = by_hri.get(h["hri_id"])
        base = h["key"].split("#")[0]
        cands = by_name.get(base, [])
        if not cur and cands:
            if len(cands) == 1 and names_in_run[base] == 1:  # one register horse and one HRI horse with this name: safe to link by name
                cur = cands.pop()
                linked += 1
            else:  # same name on two HRI ids or two register horses: never guessed, kept for review, register untouched
                review.append({"hri_id": h["hri_id"], "name": h["name"], "register_ids": [c["id"] for c in cands], "reason": "ambiguous_name"})
                continue
        if cur:
            await db.horses.update_one({"id": cur["id"]}, {"$set": {"hri_id": h["hri_id"], "name": h["name"], "hri": info, "status": "active", "updated_at": at}})
            await observe(cur["id"], h, observed_on, "hri_sync", run_id)
        else:
            doc = base_doc(SYSTEM, name=h["name"], hri_id=h["hri_id"], hri=info, status="active", aliases=[], barn_id=None,
                           location={"type": "yard", "label": "Knockeen (home)"}, external_id_verified=True, source="hri")
            await db.horses.insert_one(doc)
            await observe(doc["id"], h, observed_on, "hri_sync", run_id)
            await record_event(SYSTEM, "horse.arrived", [doc["id"]], at, f"Added from HRI horses in care: {h['name']}", ref={"collection": "horses", "id": doc["id"]})
            added += 1
    gone = [x for x in by_hri.values() if x["hri_id"] not in {h["hri_id"] for h in horses}]
    for x in gone:  # only HRI-linked horses are ever marked departed; other records are never touched
        await db.horses.update_one({"id": x["id"]}, {"$set": {"status": "departed", "hri.in_register": False, "hri.synced_at": at, "updated_at": at}})
        await record_event(SYSTEM, "horse.departed", [x["id"]], at, f"No longer in HRI horses in care: {x['name']}", ref={"collection": "horses", "id": x["id"]})
    await db.hri_settings.update_one({"_id": "app"}, {"$set": {"current_version": version}}, upsert=True)
    if old_version:
        await db.hri_horses.update_many({"version": old_version}, {"$set": {"superseded_at": now_iso()}})  # kept, never deleted
    if changes:
        await db.hri_changes.insert_many([dict(c, run_id=run_id, created_at=now_iso()) for c in changes])
    for r in review:
        await db.hri_identity_reviews.update_one({"hri_id": r["hri_id"], "status": "open"}, {"$set": {**r, "run_id": run_id, "seen_at": at},
                                                 "$setOnInsert": {"created_at": at, "status": "open"}}, upsert=True)
    return {"total": len(horses), "active": sum(h["racing_status"] == ACTIVE for h in horses), "unmatched": sum(not h["verified"] for h in horses),
            "identity_reviews": len(review),
            "changes": len(changes), "added_to_register": added, "linked_existing": linked, "marked_departed": len(gone)}


sync = hri_sync.HRISync(db, publish_to_yardapp, notify_failure)


def main_only(member: dict = Depends(require_perm("users.manage"))) -> dict:
    from core import CURRENT_ENV
    if CURRENT_ENV.get() != "main":  # real HRI horses never enter a replay or fictional test database
        raise HTTPException(409, "HRI sync is only available in the main yard environment")
    return member


admin = main_only


async def _run(trigger: str):
    from core import CURRENT_ENV
    CURRENT_ENV.set("main")
    await sync.run_live_sync(trigger)


@router.get("/admin/hri")
async def hri_status(_: dict = Depends(admin)):
    s = await sync.settings()
    runs = await find_all("hri_sync_runs", {}, sort=[("started_at", -1)], limit=10)
    return {"settings": {k: v for k, v in s.items() if k != "current_version"}, "credentials": await sync.credentials_source(),
            "running": await sync.any_running(), "runs": runs}


@router.post("/admin/hri/settings")
async def hri_settings(body: dict, _: dict = Depends(admin)):
    ch = {k: bool(body[k]) for k in ("hri_authorised",) if k in body}  # the 05:15 daily sync is always on
    await sync.update_settings(**ch)
    return await sync.settings()


@router.post("/admin/hri/sync", status_code=202)
async def admin_sync(_: dict = Depends(admin)):
    reason = await sync.preconditions()
    if reason:
        raise HTTPException(status_code=400, detail=reason)
    if await sync.any_running():
        raise HTTPException(status_code=409, detail="A synchronisation is already running")
    _spawn(_run("manual"))
    return {"started": True}


@router.post("/cron/hri-sync", status_code=202)
async def cron_hri_sync(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    if not expected or not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")
    try:
        envelope = json.loads(await request.body() or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid body")
    from core import CURRENT_ENV
    CURRENT_ENV.set("main")
    run_id = request.headers.get("x-webhook-id") or (envelope or {}).get("run_id") or hri_sync.now_iso()
    try:
        await db.hri_cron_runs.insert_one({"run_id": run_id, "received_at": hri_sync.now_iso()})
    except Exception:
        return {"accepted": True, "duplicate": True}
    # automatic daily sync is a confirmed requirement: the 05:15 run always goes ahead once HRI access is authorised
    reason = await sync.preconditions()
    if reason:
        await sync.record_skipped("scheduled", reason)
        return {"accepted": True, "skipped": reason}
    if await sync.any_running():
        return {"accepted": True, "skipped": "already running"}
    _spawn(_run("scheduled"))
    return {"accepted": True}


async def startup():
    await db.hri_settings.update_one({"_id": "app", "auto_sync_enabled": {"$ne": True}}, {"$set": {"auto_sync_enabled": True}})  # shown as on in Admin
    await db.hri_cron_runs.create_index("run_id", unique=True)
    await db.hri_owner_observations.create_index([("horse_id", 1), ("observed_on", 1), ("owner_key", 1)], unique=True)
    from ownership import backfill_from_snapshots
    try:  # dated owner evidence from the HRI snapshots already stored; idempotent
        log.info("HRI owner observations backfilled from %d snapshot rows", await backfill_from_snapshots())
    except Exception as e:
        log.error("HRI owner backfill failed: %s", e)
    await sync.mark_interrupted_runs()


def shutdown():
    hri_sync.shutting_down = True
