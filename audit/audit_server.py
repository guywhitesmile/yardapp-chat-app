"""YardApp audit server: the real backend app (backend/server.py) with only the sign-in swapped for a test substitute.

Clerk sign-in is replaced by the `X-Audit-User: <user_id>` header (the fictional users created by audit/fixtures.py).
Everything else (routes, permissions, database writes, background workers) is the unmodified application code.
Start it through `python audit/audit_env.py start`, never directly against a real database.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit_safety  # noqa: E402  (sets the safe environment before the app is imported)

audit_safety.apply()
sys.path.insert(0, os.path.join(HERE, "..", "backend"))

from fastapi import HTTPException, Request  # noqa: E402

import core  # noqa: E402
from server import app  # noqa: E402,F401


async def audit_user(request: Request) -> dict:
    uid = request.headers.get("x-audit-user", "").strip()
    if not uid:
        raise HTTPException(401, "Not signed in (audit server: send X-Audit-User)")
    if not await core.db.users.find_one({"user_id": uid}, {"_id": 1}):
        raise HTTPException(401, "Unknown audit user (create it with audit/fixtures.py)")
    return {"user_id": uid}


app.dependency_overrides[core.resolve_user] = audit_user
import server  # noqa: E402
# the request limiter counts per signed-in person; here the person is the test header (real sign-in uses the token's subject)
server._who = lambda r: ("u:" + r.headers["x-audit-user"]) if r.headers.get("x-audit-user") else None
if not os.environ.get("AUDIT_REAL_LIMITS"):  # the load test runs with the real per-person limits
    server.LIMITS.update(user=10**6, user_write=10**6)  # the suite is one machine firing thousands of calls per person; address ceilings stay as real

