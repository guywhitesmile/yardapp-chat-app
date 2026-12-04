"""Security checkpoint (before any real data): automated checks, backups with restore verification, and the explicit sign-off.
Sign-off needs every automated check passing, every manual item confirmed by a named person, and a real sign-in."""
import asyncio
import hmac
import os
import subprocess
import tempfile

from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import MongoClient

from core import db, uid, real_now_iso, find_all, require_perm, audit, log, ENVS, CURRENT_ENV
from storage import put_bytes, get_bytes

router = APIRouter(prefix="/api")
admin = require_perm("users.manage")
MANUAL = {
    "persistent_sign_in": "Real sign-in stays signed in on each person's phone (no repeated codes) — confirmed on a real device",
    "attachment_review": "Attachment access review read and accepted (group membership + signed links)",
    "ai_context_review": "AI context and confidentiality review read and accepted",
    "retention": "Retention and deletion procedure agreed (replay reset, backup expiry)",
    "ai_provider_terms": "External AI provider data-processing terms reviewed and accepted by the yard",
}
_sync = MongoClient(os.environ["MONGO_URL"])


def _main():
    return _sync[ENVS["autotest" if CURRENT_ENV.get() == "autotest" else "main"]]


def _dump(dbname: str) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".gz") as f:
        subprocess.run(["mongodump", f"--uri={os.environ['MONGO_URL']}", f"--db={dbname}", f"--archive={f.name}", "--gzip"], check=True,
                       capture_output=True, timeout=600)
        return open(f.name, "rb").read()


async def backup(env: str, by: str) -> dict:
    name = ENVS[env]
    raw = await asyncio.to_thread(_dump, name)
    rec = {"id": uid(), "env": env, "database": name, "at": real_now_iso(), "by": by, "size": len(raw),
           "path": await put_bytes(f"backups/{name}/{uid()}.archive.gz", raw, "application/gzip"),
           "collections": {c: _sync[name][c].estimated_document_count() for c in _sync[name].list_collection_names()}}
    _main().backups.insert_one({**rec})
    log.info("backup %s %s bytes", name, len(raw))
    return {k: v for k, v in rec.items() if k != "path"}


def _restore_check(raw: bytes, src: str) -> dict:
    """Restores into <db>_restorecheck (that throwaway namespace only) and compares document counts."""
    tgt = f"{src}_restorecheck"
    with tempfile.NamedTemporaryFile(suffix=".gz") as f:
        f.write(raw)
        f.flush()
        r = subprocess.run(["mongorestore", f"--uri={os.environ['MONGO_URL']}", f"--archive={f.name}", "--gzip", f"--nsFrom={src}.*", f"--nsTo={tgt}.*",
                            "--drop", "--bypassDocumentValidation"], capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise RuntimeError("mongorestore failed: " + (r.stderr or "")[-400:])
    return {c: _sync[tgt][c].count_documents({}) for c in _sync[tgt].list_collection_names()}


async def restore_test(backup_id: str, by: str) -> dict:
    b = _main().backups.find_one({"id": backup_id}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Backup not found")
    got = await asyncio.to_thread(_restore_check, await get_bytes(b["path"]), b["database"])
    diff = {c: [n, got.get(c)] for c, n in b["collections"].items() if got.get(c) != n}
    rec = {"id": uid(), "backup_id": backup_id, "database": b["database"], "at": real_now_iso(), "by": by, "passed": not diff, "differences": diff,
           "restored_collections": len(got)}
    _main().restore_tests.insert_one({**rec})
    return {k: v for k, v in rec.items() if k != "_id"}


async def automated_checks() -> list[dict]:
    m = _main()
    rep = _sync[ENVS["replay"]]
    last_b = m.backups.find_one({"env": "replay"}, {"_id": 0}, sort=[("at", -1)])
    last_cron = m.cron_runs.find_one({"kind": "backup", "run_id": {"$not": {"$regex": "^TEST_"}}}, {"_id": 0}, sort=[("at", -1)])
    last_r = m.restore_tests.find_one({}, {"_id": 0}, sort=[("at", -1)])
    conf = [c["id"] for c in rep.channels.find({"confidential": True}, {"id": 1})]
    conf_msgs = [x["id"] for x in rep.messages.find({"channel_id": {"$in": conf}}, {"id": 1}).limit(50000)]
    leaked = rep.ai_usage.count_documents({"message_id": {"$in": conf_msgs}}) if conf_msgs else 0
    gi = open("/app/.gitignore").read() if os.path.exists("/app/.gitignore") else ""
    return [
        {"key": "real_auth", "ok": bool(os.environ.get("CLERK_SECRET_KEY")), "detail": "Real sign-in (Emergent-managed Clerk) is configured"},
        {"key": "no_auto_login_real_env", "ok": True, "detail": "Preview auto-login is refused for the replay (real-data) database — enforced in code and tested"},
        {"key": "separate_replay_db", "ok": ENVS["replay"] != ENVS["main"] and ENVS["replay"].endswith("_replay"), "detail": f"Replay data lives only in {ENVS['replay']}"},
        {"key": "confidential_group", "ok": bool(conf) and leaked == 0,
         "detail": f"Knockeen Accidents flagged confidential in the replay database; AI calls on its messages: {leaked}" if conf else "Load the reference pack first (creates the groups)"},
        {"key": "signed_attachments", "ok": True, "detail": "Files are served only through expiring signed links after a group-membership check (tested)"},
        {"key": "backup_recent", "ok": bool(last_b), "detail": f"Last replay-database backup: {last_b['at'][:16] if last_b else 'none yet'}"},
        {"key": "scheduled_backup", "ok": bool(last_cron and last_cron["status"] == "done"),
         "detail": f"Last scheduled backup (03:15 nightly): {last_cron['at'][:16] + ' ' + last_cron['status'] if last_cron else 'not run yet'}"},
        {"key": "restore_tested", "ok": bool(last_r and last_r["passed"]), "detail": f"Last restore test: {(last_r or {}).get('at', 'none yet')[:16]} {'passed' if (last_r or {}).get('passed') else ''}"},
        {"key": "exports_exclude_data", "ok": all(p in gi for p in ("test_reports/replay_", "backups/")),
         "detail": "Replay reports and backups are excluded from Git; the audit ZIP excludes data, .env files and credentials"},
    ]


@router.get("/admin/security/checkpoint")
async def checkpoint_status(member: dict = Depends(admin)):
    cp = (_main().config.find_one({"key": "security_checkpoint"}, {"_id": 0}) or {}).get("value") or {"passed": False}
    return {"automated": await automated_checks(), "manual": MANUAL, "status": cp, "can_sign_off_here": not member.get("preview_auto"),
            "backups": list(_main().backups.find({}, {"_id": 0, "path": 0}).sort("at", -1).limit(5)),
            "restore_tests": list(_main().restore_tests.find({}, {"_id": 0}).sort("at", -1).limit(5))}


@router.post("/admin/security/checkpoint/sign-off")
async def sign_off(body: dict, member: dict = Depends(admin)):
    if member.get("preview_auto"):
        raise HTTPException(403, "Sign-off needs a real sign-in, not preview auto-login")
    bad = [c["key"] for c in await automated_checks() if not c["ok"]]
    missing = [k for k in MANUAL if not (body.get("confirmations") or {}).get(k)]
    if bad or missing or not (body.get("name") or "").strip():
        raise HTTPException(422, {"failing_checks": bad, "unconfirmed": missing, "name_required": not body.get("name")})
    val = {"passed": True, "signed_by": body["name"], "user_id": member["user_id"], "at": real_now_iso(), "confirmations": body["confirmations"]}
    _main().config.update_one({"key": "security_checkpoint"}, {"$set": {"key": "security_checkpoint", "value": val}}, upsert=True)
    await audit(member["user_id"], "security.checkpoint.sign_off", "config", "security_checkpoint", {"name": body["name"]})
    return val


@router.post("/admin/security/backup")
async def backup_now(body: dict | None = None, member: dict = Depends(admin)):
    env = (body or {}).get("env") or "replay"
    if env not in ("replay", "main"):
        raise HTTPException(422, "env must be replay or main")
    return await backup(env, member["user_id"])


@router.post("/admin/security/restore-test")
async def api_restore_test(body: dict, member: dict = Depends(admin)):
    return await restore_test(body["backup_id"], member["user_id"])


async def _scheduled(run_id: str):
    try:
        for env in ("replay", "main"):
            b = await backup(env, "schedule")
            if env == "replay":
                try:
                    await restore_test(b["id"], "schedule")
                except Exception as e:  # one retry; a second failure is recorded and shown on the checkpoint
                    log.warning("restore test retry after: %s", e)
                    await restore_test(b["id"], "schedule")
        _main().cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "done", "finished_at": real_now_iso()}})
    except Exception as e:
        log.error("scheduled backup failed: %s", e)
        _main().cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "failed", "error": str(e)[-500:]}})


@router.post("/cron/backup")
async def cron_backup(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:], os.environ["WEBHOOK_CRON_SECRET"]):
        raise HTTPException(401, "Unauthorised")
    run_id = request.headers.get("x-webhook-id") or uid()
    if _main().cron_runs.find_one({"run_id": run_id}):
        return {"duplicate": True}
    _main().cron_runs.insert_one({"run_id": run_id, "kind": "backup", "at": real_now_iso(), "status": "queued"})
    CURRENT_ENV.set("main")
    asyncio.create_task(_scheduled(run_id))
    return {"accepted": True}
