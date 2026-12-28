import logging
import os

import httpx
from fastapi import HTTPException

from email_guard import _assert_safe_email

logger = logging.getLogger(__name__)
EMAIL_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
EMAIL_FROM_NAME = "YardApp"
EMAIL_REPLY_TO = None
BILLING_CODES = ("insufficient_credits", "integration_disabled", "daily_limit_reached")


PRODUCTION_DBS = frozenset({"yardapp-stage-test_database"})  # the published app's database, confirmed from the live deployment
PRODUCTION_URL = "https://yardapp-stage.emergent.host"  # the published app's address, set only in the live deployment
PREVIEW_MARKERS = ("preview_endpoint", "code_server_password", "job_id", "heartbeat_token", "PYTEST_CURRENT_TEST")


def production_identity() -> tuple[bool, str]:
    """Positive identification of the published production app; anything not proven is treated as non-production."""
    try:
        from core import db
        e = os.environ
        mongo = e.get("MONGO_URL") or ""
        checks = (
            (e.get("DB_NAME") in PRODUCTION_DBS, "database is not the approved production database"),
            (db.name == e.get("DB_NAME"), "connected database does not match DB_NAME"),
            ((e.get("REACT_APP_BACKEND_URL") or "").rstrip("/") == PRODUCTION_URL, "not the published production address"),
            ((e.get("CLERK_PUBLISHABLE_KEY") or "").startswith("pk_live_") and (e.get("CLERK_SECRET_KEY") or "").startswith("sk_live_"), "no live sign-in keys"),
            (bool(mongo) and not any(h in mongo for h in ("localhost", "127.0.0.1", "0.0.0.0")), "database server is local (preview/dev)"),
            (not any(e.get(m) for m in PREVIEW_MARKERS), "preview or test environment detected"),
        )
        for ok, why in checks:
            if not ok:
                return False, why
        return True, "production"
    except Exception as ex:  # cannot identify → fail closed
        return False, f"environment could not be identified ({type(ex).__name__})"


def sending_allowed() -> bool:
    """The one gate every email passes: only the positively identified production app may send. Everything else is blocked."""
    return production_identity()[0]


async def send_email(*, to: list[str], subject: str, html: str, idempotency_key: str | None = None) -> str:
    """Send one email; `html` comes from a server-side template. Returns the provider id."""
    _assert_safe_email(subject, html)
    if not sending_allowed():
        logger.info("Email blocked outside production: %s", subject[:120])
        why = production_identity()[1]
        try:
            from core import db, now_iso
            await db.system_events.insert_one({"type": "email.blocked", "at": now_iso(), "detail": f"Not sent (not the production app: {why}): {subject[:160]}", "recipients": len(to)})
        except Exception:
            pass
        return ""
    key = os.environ.get("EMERGENT_EMAIL_KEY")
    if not key:
        raise HTTPException(503, "Email is not configured yet")
    payload = {"to": to, "subject": subject, "html": html, "from_name": EMAIL_FROM_NAME}
    if EMAIL_REPLY_TO:
        payload["contact_email"] = EMAIL_REPLY_TO
    if idempotency_key:
        payload["idempotency_key"] = idempotency_key
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(f"{EMAIL_BASE.rstrip('/')}/api/v1/email/send", headers={"X-Email-Key": key}, json=payload)
    if resp.status_code == 202:
        return resp.json().get("id", "")
    try:
        err = resp.json()
    except ValueError:
        err = {}
    if err.get("code") in BILLING_CODES:
        logger.warning("Email paused: %s: %s", err.get("code"), err.get("message", ""))
        raise HTTPException(503, "Email is temporarily unavailable")
    if resp.status_code == 422:
        logger.warning("Email rejected: %s", err.get("error") or resp.text[:200])
        raise HTTPException(422, "This email could not be sent")
    if resp.status_code == 429:
        raise HTTPException(429, "Too many emails, try again in a few minutes")
    logger.error("Email send failed: %s %s", resp.status_code, resp.text[:200])
    raise HTTPException(502, "Failed to send email")
