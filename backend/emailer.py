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


def sending_allowed() -> bool:
    """The one gate every email passes: only the published production app (live sign-in keys, its own database, not a test run)
    may send. Preview, staging, development, replay and automated test runs never send — whatever feature asks."""
    db_name = os.environ.get("DB_NAME", "")
    return (os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") and not os.environ.get("PYTEST_CURRENT_TEST")
            and not db_name.endswith(("_audit", "_autotest", "_replay", "_restorecheck")))


async def send_email(*, to: list[str], subject: str, html: str, idempotency_key: str | None = None) -> str:
    """Send one email; `html` comes from a server-side template. Returns the provider id."""
    _assert_safe_email(subject, html)
    if not sending_allowed():
        logger.info("Email blocked outside production: %s", subject[:120])
        try:
            from core import db, now_iso
            await db.system_events.insert_one({"type": "email.blocked", "at": now_iso(), "detail": f"Not sent (not the production app): {subject[:160]}", "recipients": len(to)})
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
