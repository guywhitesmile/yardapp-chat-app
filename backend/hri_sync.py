"""Sync orchestration for a FastAPI + Motor (MongoDB) app: credentials, run history, locking,
timeout, validate-then-publish, failure handling. Adapt `publish` to YardApp's own data model.
Collections used (prefixed to avoid clashing with YardApp's own):
  hri_settings      {_id:"app", hri_authorised, auto_sync_enabled, last_status, last_error, last_success_at, hri_connection}
  hri_sync_runs     {id, trigger, status, started_at, finished_at, message, summary}
  hri_secure_config {_id:"hri_credentials", data:<Fernet token>}   (only if credentials are entered in-app)
"""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable
from cryptography.fernet import Fernet, InvalidToken
from hri_client import HRIError, fetch_all
from hri_matching import DatasetError, build_from_hri
logger = logging.getLogger(__name__)
SYNC_TIMEOUT_S = 600
ENV_KEYS = {"account_number": "HRI_ACCOUNT_NUMBER", "pin": "HRI_PIN", "password": "HRI_PASSWORD"}
_lock = asyncio.Lock()
shutting_down = False  # set True in the FastAPI shutdown handler
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
class HRISync:
    def __init__(self, db, publish: Callable[[list, dict, str], Awaitable[dict]],
                 notify_failure: Callable[[str, str | None], Awaitable[str]]):
        """publish(horses, images, run_id) -> summary dict; must validate and replace data atomically.
        notify_failure(message, last_success_at) -> short status string; must never raise."""
        self.db, self.publish, self.notify_failure = db, publish, notify_failure
    # ---- settings ----
    async def settings(self) -> dict:
        return await self.db.hri_settings.find_one({"_id": "app"}, {"_id": 0}) or {}
    async def update_settings(self, **fields) -> None:
        await self.db.hri_settings.update_one({"_id": "app"}, {"$set": fields}, upsert=True)
    # ---- credentials: app secrets first, else Fernet-encrypted DB copy ----
    @staticmethod
    def _fernet() -> Fernet:
        return Fernet(os.environ["CREDENTIALS_ENC_KEY"].encode())
    async def credentials_source(self) -> str | None:
        if all(os.environ.get(v) for v in ENV_KEYS.values()):
            return "secrets"
        if await self.db.hri_secure_config.find_one({"_id": "hri_credentials"}, {"_id": 1}):
            return "admin"
        return None
    async def save_credentials(self, values: dict) -> None:
        token = self._fernet().encrypt(json.dumps(values).encode()).decode()
        await self.db.hri_secure_config.update_one({"_id": "hri_credentials"},
                                                   {"$set": {"data": token, "updated_at": now_iso()}}, upsert=True)
    async def _load_credentials(self) -> dict:
        if all(os.environ.get(v) for v in ENV_KEYS.values()):
            return {k: os.environ[v] for k, v in ENV_KEYS.items()}
        doc = await self.db.hri_secure_config.find_one({"_id": "hri_credentials"})
        if not doc:
            raise HRIError("HRI credentials are not configured")
        try:
            return json.loads(self._fernet().decrypt(doc["data"].encode()))
        except InvalidToken:
            raise HRIError("Stored HRI credentials could not be decrypted; please re-enter them")
    # ---- run bookkeeping ----
    async def any_running(self) -> bool:
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=SYNC_TIMEOUT_S + 60)).isoformat()
        return _lock.locked() or bool(await self.db.hri_sync_runs.find_one(
            {"status": "running", "started_at": {"$gt": cutoff}}, {"_id": 1}))
    async def _start_run(self, trigger: str) -> str:
        run_id = str(uuid.uuid4())
        await self.db.hri_sync_runs.insert_one({"id": run_id, "trigger": trigger, "status": "running",
                                                "started_at": now_iso(), "finished_at": None,
                                                "message": None, "summary": None})
        return run_id
    async def _finish_run(self, run_id, status, message, summary=None) -> None:
        await self.db.hri_sync_runs.update_one({"id": run_id}, {"$set": {
            "status": status, "finished_at": now_iso(), "message": message, "summary": summary}})
    async def record_skipped(self, trigger: str, reason: str) -> None:
        await self._finish_run(await self._start_run(trigger), "skipped", reason)
    async def _fail(self, run_id: str, message: str) -> None:
        s = await self.settings()
        await self.update_settings(last_status="failed", last_error=message, last_failure_at=now_iso())
        note = await self.notify_failure(message, s.get("last_success_at"))
        await self._finish_run(run_id, "failed", f"{message} ({note})")
    async def preconditions(self) -> str | None:
        s = await self.settings()
        if not s.get("hri_authorised"):
            return "HRI authorisation has not been confirmed"
        if not await self.credentials_source():
            return "HRI credentials are not configured"
        return None
    async def mark_interrupted_runs(self) -> None:
        """Call on startup. Only stale runs are failed: another replica may be mid-sync."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=SYNC_TIMEOUT_S + 60)).isoformat()
        await self.db.hri_sync_runs.update_many({"status": "running", "started_at": {"$lte": cutoff}}, {"$set": {
            "status": "failed", "message": "Interrupted by server restart", "finished_at": now_iso()}})
        if not await self.any_running() and (await self.settings()).get("hri_connection") == "connecting":
            await self.update_settings(hri_connection="error")
    # ---- the sync ----
    async def run_live_sync(self, trigger: str) -> None:
        if _lock.locked():
            return
        async with _lock:
            run_id = await self._start_run(trigger)
            await self.update_settings(hri_connection="connecting")
            try:
                creds = await self._load_credentials()
                try:
                    horses_raw, owners_raw = await asyncio.wait_for(fetch_all(creds), timeout=SYNC_TIMEOUT_S)
                except asyncio.TimeoutError:
                    raise HRIError(f"HRI sync did not finish within {SYNC_TIMEOUT_S // 60} minutes; stopped")
                await self.update_settings(hri_connection="ok", hri_last_connected_at=now_iso())
                horses, images, report = build_from_hri(horses_raw, owners_raw)
                summary = await self.publish(horses, images, run_id)
                await self.update_settings(last_status="success", last_error=None, last_success_at=now_iso())
                await self._finish_run(run_id, "success", "Published new dataset", dict(summary, matching=report))
            except (HRIError, DatasetError) as e:
                if isinstance(e, HRIError):
                    await self.update_settings(hri_connection="error")
                await self._fail(run_id, str(e))
            except Exception as e:
                if shutting_down:
                    await self._finish_run(run_id, "failed", "Interrupted by server restart; previous data kept")
                    await self.update_settings(hri_connection="error")
                    return
                logger.exception("HRI sync crashed")
                await self.update_settings(hri_connection="error")
                first = str(e).splitlines()[0][:150] if str(e) else "no details"
                await self._fail(run_id, f"Unexpected sync error ({type(e).__name__}: {first})")
