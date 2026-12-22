"""Safe environment for the audit test environment. Applied before any backend module is imported.

- A dedicated local database whose name ends in `_audit` (refused otherwise).
- No AI: message-reading workers off and every AI key blanked, so nothing is ever sent to a model and nothing is paid for.
- No notifications: pushes and emails off, and their keys blanked.
- No HRI, When I Work or Clerk: credentials blanked, so the live services can never be signed in to.
- Files stored in a local folder instead of cloud storage.
"""
import os
from urllib.parse import urlparse

AUDIT_DB = os.environ.get("AUDIT_DB_NAME", "yardapp_audit")
PORT = int(os.environ.get("AUDIT_PORT", "8030"))
FILES = os.environ.get("AUDIT_FILES_DIR", "/tmp/yardapp_audit_files")
BLANK = ["EMERGENT_LLM_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CLERK_SECRET_KEY", "EMERGENT_EMAIL_KEY", "RESEND_API_KEY",
         "VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY", "VAPID_CLAIM_EMAIL", "HRI_ACCOUNT_NUMBER", "HRI_PIN", "HRI_PASSWORD", "HRI_FERNET_KEY",
         "WIW_EMAIL", "WIW_PASSWORD", "WIW_W_KEY", "WEBHOOK_CRON_SECRET", "PREVIEW_AUTO_LOGIN_EMAIL", "ADMIN_EMAIL", "INTEGRATION_PROXY_URL", "INTELLIGENCE_PAID_AI_APPROVED"]


def env() -> dict:
    url = os.environ.get("MONGO_URL")
    if not url:
        raise SystemExit("Set MONGO_URL to a LOCAL MongoDB, e.g. export MONGO_URL=mongodb://localhost:27017")
    hosts = [h.rsplit(":", 1)[0].strip("[]") for h in urlparse(url).netloc.split("@")[-1].split(",") if h]
    if url.startswith("mongodb+srv") or any(h not in ("localhost", "127.0.0.1", "::1", "mongo") for h in hosts):
        raise SystemExit("REFUSED: the audit environment only runs against a local MongoDB")
    if not AUDIT_DB.endswith("_audit"):
        raise SystemExit("REFUSED: the audit database name must end in _audit")
    if "retryWrites" not in url:  # the local test MongoDB is a standalone server: retryable writes are not available on it
        url += ("&" if "?" in url else "?") + "retryWrites=false"
    return {**{k: "" for k in BLANK}, "MONGO_URL": url, "DB_NAME": AUDIT_DB, "CLERK_PUBLISHABLE_KEY": "pk_test_audit_placeholder",
            "PROCESSING_WORKERS": "0", "NOTIFICATIONS_OFF": "1", "SEED_DEMO": "off", "FICTIONAL_DEV_MODE": "0", "LOCAL_STORAGE_DIR": FILES,
            "FEATURE_TASK_MANAGEMENT": "off", "INTELLIGENCE_SIMULATED": "1", "RELIABILITY_ALERT_EMAIL": "", "FILE_SIGNING_SECRET": os.environ.get("FILE_SIGNING_SECRET") or "audit-only-not-a-secret",
            "CORS_ORIGINS": "*"}


def apply():
    os.environ.update(env())
    os.makedirs(FILES, exist_ok=True)
