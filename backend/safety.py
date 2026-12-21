"""Guards that keep scripts, tests and replay away from any non-preview database."""
import os
import sys
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def unsafe_reasons() -> list:
    url, dbn = os.environ.get("MONGO_URL", ""), os.environ.get("DB_NAME", "")
    hosts = [h.rsplit(":", 1)[0].strip("[]") for h in urlparse(url).netloc.split("@")[-1].split(",") if h]
    out = []
    if not url or url.startswith("mongodb+srv") or not hosts or any(h not in LOCAL_HOSTS for h in hosts):
        out.append("the database is not the local preview database")
    if not dbn or any(w in dbn.lower() for w in ("prod", "live")):
        out.append(f"database name '{dbn}' looks like production")
    if not os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_test_"):
        out.append("live authentication keys are configured (production environment)")
    return out


def require_preview(purpose: str, destructive: bool = False, argv=None):
    bad = unsafe_reasons()
    if bad:
        sys.exit(f"REFUSED ({purpose}): " + "; ".join(bad))
    if destructive:
        argv = argv if argv is not None else sys.argv
        dbn = os.environ["DB_NAME"]
        if "--yes" not in argv or f"--confirm-db={dbn}" not in argv:
            sys.exit(f"REFUSED ({purpose}): destructive operation. Re-run with --yes --confirm-db={dbn}")
