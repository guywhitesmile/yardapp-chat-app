# Access isolation: each professional only reaches its own portal; accounts/channels refused; pending refused
import sys
sys.path.insert(0, "/app/tests/browser_sync")
from sync_lib import call, DB  # noqa: E402

PROS = {"audit_visiting_vet": "vet", "audit_farrier": "farrier", "audit_clipper": "clipping", "audit_chiropractor": "chiropractor",
        "audit_physio": "physio", "audit_driver": "transport"}
KINDS = ["vet", "farrier", "clipping", "chiropractor", "physio", "transport"]
bad = []
for u, own in PROS.items():
    for k in KINDS:
        s = call(u, "GET", f"/api/portal/{k}").status_code
        if (k == own and s != 200) or (k != own and s != 403):
            bad.append((u, k, s))
    for p in ["/api/accounts/day", "/api/channels", "/api/dailies2", "/api/meds/day"]:
        s = call(u, "GET", p).status_code
        if s != 403:
            bad.append((u, p, s))
for p in ["/api/channels", "/api/portal/vet", "/api/dailies2"]:
    s = call("audit_pending", "GET", p).status_code
    if s not in (401, 403):
        bad.append(("audit_pending", p, s))
print("collections:", [c for c in DB.list_collection_names() if c in ("plans", "instructions", "operations", "events")])
print("ACCESS FAILURES:", bad if bad else "none")
