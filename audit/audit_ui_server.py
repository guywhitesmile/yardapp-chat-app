"""Audit backend for multi-user browser tests: the audit server (fictional `yardapp_audit` DB, X-Audit-User sign-in)
plus what the unmodified frontend needs to open without a Clerk session. The browser test sets X-Audit-User per
browser context (Playwright route), so Henry, a staff member and each professional are separate sessions.
Run with `python audit/audit_ui.py start`, never against a real database.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PK = os.environ.get("CLERK_PUBLISHABLE_KEY", "")  # public key, read before the safe environment blanks Clerk
if not PK.startswith("pk_test_"):
    raise SystemExit("REFUSED: browser audit runs only with a Clerk development (pk_test_) key")

from fastapi.responses import JSONResponse  # noqa: E402

from audit_server import app  # noqa: E402


@app.middleware("http")
async def audit_ui(request, call_next):
    cors = {"Access-Control-Allow-Origin": request.headers.get("origin") or "*", "Access-Control-Allow-Credentials": "true"}
    if request.url.path == "/api/preview-login":
        return JSONResponse({"enabled": True}, headers=cors)
    if request.url.path == "/api/clerk/config":
        return JSONResponse({"enabled": True, "publishable_key": PK, "proxy_url": None}, headers=cors)
    return await call_next(request)
