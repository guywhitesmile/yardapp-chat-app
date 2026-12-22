"""Security checkpoint (before any real data): automated checks, backups with restore verification, and the explicit sign-off.
Sign-off needs every automated check passing, every manual item confirmed by a named person, and a real sign-in."""
import asyncio
import hmac
import os
import subprocess
import tempfile

from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import MongoClient

from core import db, uid, real_now_iso, find_all, require_perm, audit, log, ENVS, CURRENT_ENV, TZ
from storage import put_bytes, get_bytes

router = APIRouter(prefix="/api")
admin = require_perm("users.manage")
MANUAL = {
    "persistent_sign_in": "Real sign-in and persistent sessions confirmed on each person's actual phone (iOS and Android), with no repeated codes",
    "attachment_review": "Attachment access review read and accepted (group membership + signed links)",
    "ai_context_review": "AI context and confidentiality review read and accepted",
    "retention": "Retention and deletion procedure agreed (replay reset, backup expiry, undeletable stored files)",
    "ai_provider_terms": "External AI provider data-processing terms reviewed and accepted by the yard",
    "gdpr_owner_decision": "The yard's own data-protection decision (lawful basis, processor agreements with Emergent and the AI providers) — "
                           "made and recorded by the yard. YardApp does not accept this risk on the yard's behalf.",
}
CRITICAL_FILES = ("core.py", "server.py", "clerk_auth.py", "chat.py", "security.py", "ai.py", "activities.py", "replay.py", "portals.py", "ownership.py")
CRITICAL_ENV = ("CLERK_SECRET_KEY", "REACT_APP_CLERK_PUBLISHABLE_KEY", "CLERK_PUBLISHABLE_KEY", "FILE_SIGNING_SECRET", "MONGO_URL", "DB_NAME",
                "PREVIEW_AUTO_LOGIN_EMAIL", "ADMIN_EMAIL", "WEBHOOK_CRON_SECRET")
FRESH_HOURS = 48


def fingerprint() -> str:
    """Hash of the security-relevant configuration (values hashed, never stored) and security-critical code. Any change
    invalidates an earlier sign-off, so the checkpoint must be revalidated and signed again."""
    import hashlib
    h = hashlib.sha256()
    for k in CRITICAL_ENV:
        h.update(f"{k}={hashlib.sha256((os.environ.get(k) or '').encode()).hexdigest()}".encode())
    here = os.path.dirname(os.path.abspath(__file__))
    for f in CRITICAL_FILES:
        h.update(open(os.path.join(here, f), "rb").read())
    return h.hexdigest()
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


async def _executed_tests() -> list[dict]:
    """Run now, every time the checkpoint is viewed or real data is about to be imported or processed."""
    import time
    import httpx
    from chat import sign
    out = []
    base = "http://127.0.0.1:8001"
    async with httpx.AsyncClient(timeout=15) as c:
        try:
            r = await c.get(f"{base}/api/admin/replay", headers={"X-Yard-Env": "replay"})
            ok, d = r.status_code in (401, 403), f"replay admin API without a real sign-in returned HTTP {r.status_code} (expected 401/403)"
        except Exception as e:
            ok, d = False, f"could not run: {e}"
        out.append({"key": "no_auto_login_real_env", "type": "executed_test", "ok": ok, "detail": d})
        try:
            exp = int(time.time()) + 300
            bad = (await c.get(f"{base}/api/files/selftest?exp={exp}&sig={'0' * 64}")).status_code
            old = (await c.get(f"{base}/api/files/selftest?exp={int(time.time()) - 5}&sig={sign('selftest', int(time.time()) - 5)}")).status_code
            ok, d = bad in (401, 403) and old in (401, 403), f"tampered signature -> HTTP {bad}, expired link -> HTTP {old} (expected 401/403)"
        except Exception as e:
            ok, d = False, f"could not run: {e}"
        out.append({"key": "signed_attachments", "type": "executed_test", "ok": ok, "detail": d})
    out.append(await _confidential_selftest())
    return out


async def _confidential_selftest() -> dict:
    """Feeds a synthetic message into the real interpretation path for the confidential group and checks that no AI request,
    proposal or export text results. Runs against the replay database; leaves nothing behind."""
    from ai import process_message
    import replay
    tok = CURRENT_ENV.set("autotest" if CURRENT_ENV.get() == "autotest" else "replay")
    try:
        ch = await db.channels.find_one({"confidential": True}, {"_id": 0, "id": 1})
        if not ch:
            return {"key": "confidential_group", "type": "executed_test", "ok": False, "detail": "Load the reference pack first (creates the groups)"}
        mid = f"selftest-{uid()}"
        await process_message({"user_id": "selftest", "name": "Self test", "role": "yard_staff"},
                              {"id": mid, "channel_id": ch["id"], "text": "SELFTEST Copper Tide cut his leg, vet called, give bute", "created_at": real_now_iso(),
                               "attachment_ids": []})
        calls = await db.ai_usage.count_documents({"message_id": mid})
        props = await db.proposals.count_documents({"message_id": mid})
        await db.proposals.delete_many({"message_id": mid})
        conf_ids = [m["id"] async for m in db.messages.find({"channel_id": ch["id"]}, {"id": 1})]
        leaked = await db.ai_usage.count_documents({"message_id": {"$in": conf_ids}}) if conf_ids else 0
        run = await db.replay_runs.find_one({}, {"_id": 0}, sort=[("created_at", -1)])
        exp_leak = 0
        if run:
            exp_leak = sum(1 for r in await replay.export_records(run) if r["group"] == replay.CONFIDENTIAL and (r["text"] or r.get("transcript")))
        ok = calls == 0 and props == 0 and leaked == 0 and exp_leak == 0
        return {"key": "confidential_group", "type": "executed_test", "ok": ok,
                "detail": f"synthetic confidential message: {calls} AI request(s), {props} proposal(s); stored confidential messages with AI usage: {leaked}; "
                          f"confidential texts in the latest assessment export: {exp_leak} (all must be 0)"}
    finally:
        CURRENT_ENV.reset(tok)


def _fresh(at: str | None) -> bool:
    from datetime import datetime, timedelta, timezone
    return bool(at) and datetime.fromisoformat(at) > datetime.now(timezone.utc) - timedelta(hours=FRESH_HOURS)


async def automated_checks() -> list[dict]:
    """type: configuration = settings are present; executed_test = run just now; evidence = a recorded result of a real run,
    which must be recent. Nothing here is a hard-coded success."""
    m = _main()
    last_b = m.backups.find_one({"env": "replay"}, {"_id": 0}, sort=[("at", -1)])
    last_cron = m.cron_runs.find_one({"kind": "backup", "trigger": "scheduled", "run_id": {"$not": {"$regex": "^TEST_"}}}, {"_id": 0}, sort=[("at", -1)])
    other = m.cron_runs.find_one({"kind": "backup", "trigger": {"$ne": "scheduled"}, "run_id": {"$not": {"$regex": "^TEST_"}}}, {"_id": 0}, sort=[("at", -1)])
    last_r = m.restore_tests.find_one({}, {"_id": 0}, sort=[("at", -1)])
    gi = open("/app/.gitignore").read() if os.path.exists("/app/.gitignore") else ""
    pk = os.environ.get("REACT_APP_CLERK_PUBLISHABLE_KEY") or os.environ.get("CLERK_PUBLISHABLE_KEY") or ""
    return [
        {"key": "real_auth", "type": "configuration", "ok": bool(os.environ.get("CLERK_SECRET_KEY")),
         "detail": "Real sign-in (Emergent-managed Clerk) is configured" + (" — development instance (pk_test); persistent sessions on real phones are a manual check" if pk.startswith("pk_test") or not pk else "")},
        {"key": "separate_replay_db", "type": "configuration", "ok": ENVS["replay"] != ENVS["main"] and ENVS["replay"].endswith("_replay"),
         "detail": f"Replay data lives only in {ENVS['replay']}"},
        *await _executed_tests(),
        {"key": "backup_recent", "type": "evidence", "ok": bool(last_b) and _fresh(last_b["at"]),
         "detail": f"Last replay-database backup: {last_b['at'][:16] + ' UTC (' + ('scheduled' if last_b.get('by') == 'schedule' else 'manual / out-of-schedule') + ')' if last_b else 'none yet'} (must be within {FRESH_HOURS} h)"},
        {"key": "scheduled_backup", "type": "evidence", "ok": bool(last_cron and last_cron["status"] == "done" and _fresh(last_cron["at"])),
         "detail": f"Last scheduled overnight backup (03:15 Dublin): {last_cron['at'][:16] + ' UTC ' + last_cron['status'] if last_cron else 'none recorded yet'}"
                   + (f" · last out-of-schedule run (not counted): {other['at'][:16]} UTC {other['status']}" if other else "")},
        {"key": "restore_tested", "type": "evidence", "ok": bool(last_r and last_r["passed"] and _fresh(last_r.get("at"))),
         "detail": f"Last restore test: {(last_r or {}).get('at', 'none yet')[:16]} {'passed' if (last_r or {}).get('passed') else ''}"},
        {"key": "exports_exclude_data", "type": "configuration", "ok": all(p in gi for p in ("test_reports/replay_", "backups/")),
         "detail": "Replay reports and backups are excluded from Git"},
    ]


async def checkpoint_valid() -> dict:
    """Signed off AND nothing security-relevant changed since (fingerprint) AND every automated check passes right now."""
    cp = (_main().config.find_one({"key": "security_checkpoint"}, {"_id": 0}) or {}).get("value") or {"passed": False}
    if not cp.get("passed"):
        return {"passed": False, "reason": "not signed off"}
    if cp.get("fingerprint") != fingerprint():
        return {"passed": False, "reason": "security configuration or code changed since sign-off — revalidate and sign again", "signed": cp}
    bad = [c["key"] for c in await automated_checks() if not c["ok"]]
    if bad:
        return {"passed": False, "reason": f"checks failing now: {', '.join(bad)}", "signed": cp}
    return {**cp, "passed": True, "revalidated_at": real_now_iso()}


@router.get("/admin/security/checkpoint")
async def checkpoint_status(member: dict = Depends(admin)):
    cp = (_main().config.find_one({"key": "security_checkpoint"}, {"_id": 0}) or {}).get("value") or {"passed": False}
    valid = await checkpoint_valid()
    return {"automated": await automated_checks(), "manual": MANUAL, "status": cp, "valid_now": valid, "can_sign_off_here": not member.get("preview_auto"),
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
    val = {"passed": True, "signed_by": body["name"], "user_id": member["user_id"], "at": real_now_iso(), "confirmations": body["confirmations"],
           "fingerprint": fingerprint(), "checks_at_sign_off": await automated_checks()}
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


async def _scheduled(run_id: str, by: str = "schedule"):
    try:
        for env in ("replay", "main"):
            b = await backup(env, by)
            if env == "replay":
                try:
                    await restore_test(b["id"], by)
                except Exception as e:  # one retry; a second failure is recorded and shown on the checkpoint
                    log.warning("restore test retry after: %s", e)
                    await restore_test(b["id"], by)
        _main().cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "done", "finished_at": real_now_iso()}})
    except Exception as e:
        log.error("scheduled backup failed: %s", e)
        _main().cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "failed", "error": str(e)[-500:]}})


def scheduled_window(at_utc) -> bool:
    """The nightly job runs at 03:15 Europe/Dublin. Only a call inside 03:15-04:15 Dublin counts as the scheduled overnight
    backup; a call at any other time (for example a manual trigger of the same endpoint) is recorded as out-of-schedule."""
    loc = at_utc.astimezone(TZ)
    m = loc.hour * 60 + loc.minute
    return 3 * 60 + 15 <= m < 4 * 60 + 15


@router.post("/cron/backup")
async def cron_backup(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    from datetime import datetime, timezone
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:], os.environ["WEBHOOK_CRON_SECRET"]):
        raise HTTPException(401, "Unauthorised")
    run_id = request.headers.get("x-webhook-id") or uid()
    if _main().cron_runs.find_one({"run_id": run_id}):
        return {"duplicate": True}
    trigger = "scheduled" if scheduled_window(datetime.now(timezone.utc)) else "out_of_schedule_call"
    _main().cron_runs.insert_one({"run_id": run_id, "kind": "backup", "at": real_now_iso(), "status": "queued", "trigger": trigger})
    CURRENT_ENV.set("main")
    asyncio.create_task(_scheduled(run_id, "schedule" if trigger == "scheduled" else "out_of_schedule_call"))
    return {"accepted": True, "trigger": trigger}
