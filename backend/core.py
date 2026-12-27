import os
import re
import asyncio
import uuid
import hashlib
import difflib
import logging
from datetime import datetime, timezone, timedelta, date
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from pathlib import Path

import requests
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument

load_dotenv(Path(__file__).parent / ".env")

try:
    from backend.clerk_auth import require_user, preview_auto_email
except ModuleNotFoundError:
    from clerk_auth import require_user, preview_auto_email

log = logging.getLogger("yardapp")
client = AsyncIOMotorClient(os.environ["MONGO_URL"])
import contextvars  # noqa: E402

# Separate databases per environment: the main DB_NAME holds the fictional demonstration data (and, later, production);
# automated tests and historical replay each get their own database. Only selectable in preview (never with live auth keys).
ENVS = {"main": os.environ["DB_NAME"], "autotest": os.environ["DB_NAME"] + "_autotest", "replay": os.environ["DB_NAME"] + "_replay",
        "fictional": os.environ["DB_NAME"] + "_fictionaltest"}
# history environments: replay (real data, behind the full security checkpoint) and fictional (independently prepared,
# declared-fictional test datasets). Both: no preview auto-login, read-only viewing, no notifications or Yardman writes.
HISTORY_ENVS = ("replay", "fictional")
CURRENT_ENV = contextvars.ContextVar("yard_env", default="main")
# historical replay: the simulated clock (occurrence time of the message being processed); real time stays available
SIM_NOW = contextvars.ContextVar("sim_now", default=None)
SPECIALIST = ("plans", "service_requests", "observations", "measurements", "treatment_instructions")


def env_switch_allowed() -> bool:
    return not (os.environ.get("CLERK_SECRET_KEY", "").startswith("sk_live") or os.environ.get("YARDAPP_PRODUCTION") == "1")


def fictional_dev_mode() -> bool:
    """Temporary developer testing mode (authorised by the yard owner 2026-12-05): preview auto-login may use the isolated
    FICTIONAL test database only. Off unless FICTIONAL_DEV_MODE=1, and never outside the development preview (environment
    switching must be allowed and MongoDB must be the preview pod's local server). Demo, replay and production are unaffected."""
    url = os.environ.get("MONGO_URL", "")
    return os.environ.get("FICTIONAL_DEV_MODE") == "1" and env_switch_allowed() and ("localhost" in url or "127.0.0.1" in url)


class _JournaledCollection:
    """Write-ahead intent for specialist records: the journal entry is written BEFORE the specialist write, so any write
    whose ledger follow-on never completed (new or existing record) is found and re-synced by ledger.recover()."""

    def __init__(self, real, name, raw_db):
        self._real, self._name, self._db = real, name, raw_db

    def __getattr__(self, n):
        return getattr(self._real, n)

    async def _intent(self, ids):
        now = datetime.now(timezone.utc).isoformat()
        for i in ids:
            if i:
                await self._db.write_journal.insert_one({"id": str(uuid.uuid4()), "collection": self._name, "record_id": i, "status": "intent", "at": now})

    async def _ids(self, flt):
        if isinstance(flt.get("id"), str):
            return [flt["id"]]
        return [d["id"] async for d in self._real.find(flt, {"_id": 0, "id": 1}).limit(500)]

    async def insert_one(self, doc, *a, **kw):
        await self._intent([doc.get("id")])
        return await self._real.insert_one(doc, *a, **kw)

    async def update_one(self, flt, *a, **kw):
        await self._intent(await self._ids(flt))
        return await self._real.update_one(flt, *a, **kw)

    async def update_many(self, flt, *a, **kw):
        await self._intent(await self._ids(flt))
        return await self._real.update_many(flt, *a, **kw)

    async def find_one_and_update(self, flt, *a, **kw):
        await self._intent(await self._ids(flt))
        return await self._real.find_one_and_update(flt, *a, **kw)


class _EnvDB:
    def _cur(self):
        return client[ENVS[CURRENT_ENV.get()]]

    @property
    def raw(self):
        return self._cur()

    def _wrap(self, name, real):
        return _JournaledCollection(real, name, self._cur()) if name in SPECIALIST else real

    def __getattr__(self, n):
        return self._wrap(n, getattr(self._cur(), n))

    def __getitem__(self, n):
        return self._wrap(n, self._cur()[n])


db = _EnvDB()
TZ = ZoneInfo("Europe/Dublin")
YARD_ID = "knockeen"


def uid() -> str:
    return str(uuid.uuid4())


def now_dt() -> datetime:
    return SIM_NOW.get() or datetime.now(timezone.utc)


def real_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def now_iso() -> str:
    return now_dt().isoformat()


def parse_dt(v) -> datetime | None:
    if not v:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=TZ).astimezone(timezone.utc)


def local_to_utc(local_str: str) -> str:
    """'YYYY-MM-DDTHH:MM' in Europe/Dublin -> UTC ISO (DST aware)."""
    d = datetime.fromisoformat(local_str)
    if d.tzinfo is None:
        d = d.replace(tzinfo=TZ)
    return d.astimezone(timezone.utc).isoformat()


def local_date(v) -> str | None:
    d = parse_dt(v)
    return d.astimezone(TZ).date().isoformat() if d else None


def local_fmt(v) -> str:
    d = parse_dt(v)
    return d.astimezone(TZ).strftime("%a %d %b %H:%M") if d else ""


def day_bounds(day: str) -> tuple[str, str]:
    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), TZ)
    end = start + timedelta(days=1)
    return start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()


def today_local() -> str:
    return now_dt().astimezone(TZ).date().isoformat()


def tasks_enabled() -> bool:
    """Formal staff task management (V1: off unless FEATURE_TASK_MANAGEMENT=on)."""
    return os.environ.get("FEATURE_TASK_MANAGEMENT", "").strip().lower() in ("1", "true", "on", "yes")



def money(v) -> str | None:
    if v is None or v == "":
        return None
    return str(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def clean(doc):
    if doc is None:
        return None
    doc.pop("_id", None)
    return doc


WITHDRAWABLE = {"events", "measurements", "observations", "treatment_instructions", "charge_candidates", "plans", "service_requests", "operations", "activities", "structured_entries"}


async def find_all(coll: str, q: dict, sort=None, limit=500, proj=None):
    if coll in WITHDRAWABLE and "withdrawn" not in q:
        q = {**q, "withdrawn": {"$ne": True}}  # records from a message deleted for everyone stay in the audit trail but out of every view
    cur = db[coll].find(q, proj or {"_id": 0})
    if sort:
        cur = cur.sort(sort)
    return await cur.to_list(limit)


def base_doc(actor_id: str, **fields) -> dict:
    t = now_iso()
    return {"id": uid(), "yard_id": YARD_ID, "created_at": t, "updated_at": t,
            "created_by": actor_id, "version": 1, **fields}


async def audit(actor_id: str, action: str, entity: str, entity_id: str, data: dict | None = None):
    await db.audit.insert_one({"id": uid(), "at": now_iso(), "actor": actor_id, "action": action,
                               "entity": entity, "entity_id": entity_id, "data": data or {}})


async def outbox(event_type: str, payload: dict):
    await db.outbox.insert_one({"id": uid(), "type": event_type, "payload": payload, "status": "pending",
                                "attempts": 0, "created_at": now_iso()})


async def record_event(actor_id: str, etype: str, horse_ids: list, occurred_at: str, summary: str,
                       ref: dict | None = None, source: dict | None = None, data: dict | None = None,
                       status: str = "confirmed", idem_key: str | None = None) -> dict:
    ev = base_doc(actor_id, type=etype, horse_ids=horse_ids or [], occurred_at=occurred_at or now_iso(),
                  recorded_at=now_iso(), summary=summary, ref=ref or {}, source=source or {},
                  data=data or {}, status=status, local_date=local_date(occurred_at or now_iso()))
    if idem_key:  # a follow-on write repeated after an interruption records its event once only
        from pymongo.errors import DuplicateKeyError
        ev["idem_key"] = idem_key
        try:
            r = await db.events.update_one({"idem_key": idem_key}, {"$setOnInsert": ev}, upsert=True)
        except DuplicateKeyError:
            r = None
        if not (r and r.upserted_id):
            return clean(await db.events.find_one({"idem_key": idem_key}, {"_id": 0}) or ev)
    else:
        await db.events.insert_one(ev)
    await outbox("event.recorded", {"event_id": ev["id"], "type": etype})
    if horse_ids:  # a newly saved record closes any open AI finding it answers, with no second confirmation
        import intelligence
        intelligence.recheck_soon(horse_ids)
    return clean(ev)


async def update_versioned(coll: str, doc_id: str, expected_version: int | None, changes: dict, actor_id: str):
    q = {"id": doc_id}
    if expected_version is not None:
        q["version"] = expected_version
    changes = {**changes, "updated_at": now_iso(), "updated_by": actor_id}
    doc = await db[coll].find_one_and_update(q, {"$set": changes, "$inc": {"version": 1}},
                                             projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if doc is None:
        exists = await db[coll].find_one({"id": doc_id}, {"_id": 0, "version": 1})
        if exists:
            raise HTTPException(409, f"Conflict: record changed (now version {exists['version']}). Review and retry.")
        raise HTTPException(404, "Not found")
    return doc


# ---------------- roles & permissions ----------------
ROLES = ["admin", "trainer", "accounts", "barn_manager", "racing_office", "vet", "hs_manager", "yard_staff", "medication_staff", "visiting_vet", "farrier", "clipper", "driver", "chiropractor", "physio", "pending"]
DEFAULT_ROLE = "pending"
RETIRED_ROLES: dict = {}
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
ROLE_LABELS = {"admin": "System administrator", "trainer": "Trainer", "accounts": "Accounts", "barn_manager": "Barn manager",
               "racing_office": "Racing office", "vet": "Veterinary-authorised", "hs_manager": "Health & safety manager",
               "yard_staff": "Yard staff", "medication_staff": "Medication staff", "visiting_vet": "Vet (portal)", "farrier": "Farrier (portal)", "clipper": "Clipper (portal)", "driver": "Lorry driver", "chiropractor": "Chiropractor (portal)", "physio": "Physio (portal)", "pending": "Awaiting approval"}
# vets and lorry drivers only ever see their own portal: every other part of the API is closed to them
PORTAL_ROLES = {"visiting_vet": "vet", "farrier": "farrier", "clipper": "clipping", "driver": "transport", "chiropractor": "chiropractor", "physio": "physio"}
PORTAL_PATHS = ("/api/portal/", "/api/push/", "/api/reliability/", "/api/notifications")
PORTAL_EXACT = {"/api/me", "/api/presence"}
ACTIVE = set(ROLES) - {"pending"}
PERMS = {
    "chat.use": ACTIVE,
    "horses.read_all": {"admin", "trainer", "accounts", "barn_manager", "racing_office", "vet", "hs_manager", "yard_staff"},  # staff need every horse to add instructions and data
    "horses.manage": {"admin", "trainer", "barn_manager", "racing_office"},
    "horses.merge_approve": {"admin"},
    "tasks.manage_all": {"admin", "trainer", "barn_manager"},
    "treat.authorise": {"trainer", "vet"},
    "treat.record": {"trainer", "barn_manager", "yard_staff", "vet"},
    "meds.manage": {"admin", "trainer", "vet", "barn_manager"},  # issue, change or cancel a Peptizole/Antepsin course in Dailies
    "meds.confirm": {"admin", "trainer", "vet", "barn_manager", "yard_staff"},  # tick a horse as given: the people who administer medication
    "vet.edit": {"trainer", "vet"},
    "monitor.record": {"trainer", "barn_manager", "yard_staff", "vet"},
    "services.manage": {"trainer", "barn_manager", "racing_office"},
    "racing.manage": {"trainer", "racing_office"},
    "racing.read": {"admin", "trainer", "barn_manager", "racing_office", "vet", "yard_staff"},
    "travel.manage": {"trainer", "racing_office"},
    "travel.bookings": {"trainer", "racing_office"},
    "incidents.manage": {"hs_manager"},
    "incidents.report": ACTIVE,
    "accounts.view": {"trainer", "accounts"},
    "accounts.decide": {"trainer", "accounts"},
    "accounts.manage": {"accounts"},
    "rates.view": {"trainer", "accounts"},
    "users.manage": {"admin"},
    "system.admin": {"admin"},
    "import.roster": {"admin", "racing_office"},
    "staff.manage": {"admin", "trainer", "barn_manager"},
    "accounts.daily": {"admin", "trainer", "accounts"},  # day-by-day Accounts with prices
    "portal.vet": {"visiting_vet", "admin", "trainer", "vet"},
    "portal.farrier": {"farrier", "admin", "trainer", "barn_manager"},
    "portal.clipping": {"clipper", "admin", "trainer", "barn_manager"},
    "portal.transport": {"driver", "admin", "trainer", "racing_office"},
    "portal.chiropractor": {"chiropractor", "admin", "trainer", "barn_manager"},
    "portal.physio": {"physio", "admin", "trainer", "barn_manager"},
    "import.visits": {"admin", "trainer"},
    "dailies.supplier_changes": {"trainer", "barn_manager", "racing_office"},  # a push when a vet / farrier / clipper / chiro / physio reschedules or cancels
    "chat.edit_structured_any": {"admin", "trainer", "racing_office"},  # edit anyone's structured chat entry (everyone may edit their own)
}
for _s in PERMS.values():  # medication staff: everything yard staff can do (their core job is confirming doses)
    if "yard_staff" in _s:
        _s.add("medication_staff")
PERMS["users.manage"].add("trainer")  # Henry approves staff, assigns roles below his own and manages chat groups
DEFAULT_PERMS = {p: set(r) for p, r in PERMS.items()}
# always kept, whatever the matrix says, so the yard can never lock itself out
LOCKED = {("system.admin", "admin"), ("users.manage", "admin"), ("users.manage", "trainer")}
PERM_LABELS = {
    "chat.use": "Use Chats", "horses.read_all": "See all horses", "horses.manage": "Edit horse register", "horses.merge_approve": "Approve horse merges",
    "treat.record": "Issue treatment instructions", "treat.authorise": "Authorise treatments", "meds.manage": "Amend / cancel medication courses",
    "meds.confirm": "Confirm medication given", "monitor.record": "Record temps / weights / trot-ups", "vet.edit": "Edit vet records",
    "racing.read": "See racing", "racing.manage": "Manage racing", "travel.manage": "Manage transport", "travel.bookings": "Travel bookings",
    "services.manage": "Manage services", "tasks.manage_all": "Manage all tasks", "staff.manage": "Manage staff roster",
    "incidents.report": "Report incidents", "incidents.manage": "Manage incidents", "import.roster": "Import roster", "import.visits": "Import past visits",
    "dailies.supplier_changes": "Told when a supplier reschedules or cancels", "chat.edit_structured_any": "Edit anyone's structured chat entries",
    "portal.vet": "Vet portal", "portal.farrier": "Farrier portal", "portal.clipping": "Clipping portal", "portal.chiropractor": "Chiropractor portal",
    "portal.physio": "Physio portal", "portal.transport": "Transport portal", "accounts.view": "See Accounts", "accounts.daily": "Accounts by day",
    "accounts.decide": "Accounts decisions", "accounts.manage": "Manage Accounts", "rates.view": "See prices", "users.manage": "Manage personnel",
    "system.admin": "System administration",
}
_matrix_at = 0.0


def apply_matrix(overrides: dict | None) -> None:
    """The Role Permissions Matrix: saved choices replace the defaults per permission; locked cells always stay on."""
    for p in PERMS:
        PERMS[p] = (set((overrides or {}).get(p, DEFAULT_PERMS[p])) & (set(ROLES) - {"pending"})) | {r for (lp, r) in LOCKED if lp == p}


async def refresh_matrix(force: bool = False) -> None:
    import time
    global _matrix_at
    if force or time.time() - _matrix_at > 20:
        _matrix_at = time.time()
        doc = await db.config.find_one({"key": "role_perms"}, {"_id": 0})
        apply_matrix((doc or {}).get("value"))

ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}


def effective_role(role) -> str:
    role = RETIRED_ROLES.get(role, role)
    return role if role in ROLES else DEFAULT_ROLE


def member_roles(member: dict) -> set:
    return {member["role"], *[effective_role(r) for r in (member.get("extra_roles") or []) if r != "pending"]}


def top_rank(u: dict) -> int:
    """Highest rank across someone's main and secondary roles: protection and granting always use the strongest one."""
    return max(RANK[effective_role(r)] for r in {u.get("role") or "pending", *(u.get("extra_roles") or [])})


ADMIN_Q = {"$or": [{"role": "admin"}, {"extra_roles": "admin"}], "active": {"$ne": False}}


def has_perm(member: dict, perm: str) -> bool:
    if perm == "incidents.manage" and member.get("incident_access"):
        return True
    return bool(member_roles(member) & PERMS.get(perm, set())) or perm in (member.get("grants") or [])


def _clerk_user(user_id: str) -> dict:
    r = requests.get(f"https://api.clerk.com/v1/users/{user_id}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "emergent-app"})
    r.raise_for_status()
    return r.json()


async def resolve_user(request: Request) -> dict:
    if request.headers.get("authorization") or request.cookies.get("__session"):
        return require_user(request)
    env = CURRENT_ENV.get()
    em = preview_auto_email() if env not in HISTORY_ENVS or (env == "fictional" and fictional_dev_mode()) else None  # real-data replay never auto-signs-in
    if em:
        u = await db.users.find_one({"email": em}, {"_id": 0, "user_id": 1})
        if u:
            return {"user_id": u["user_id"], "preview_auto": True}
    raise HTTPException(status_code=401, detail="Not signed in")


async def _tell_admins(member: dict):
    """Push to every active administrator; tapping it opens that person's row on Admin > Users."""
    try:
        from notify import notify
        who = member.get("name") or "Someone"
        how = member.get("phone") or member.get("email") or ""
        for a in await find_all("users", {"role": "admin", "active": {"$ne": False}, "user_id": {"$ne": member["user_id"]}}):
            await notify(a["user_id"], "New staff sign-up", f"{who}{f' ({how})' if how else ''} is waiting for approval",
                         f"/admin?user={member['user_id']}", urgent=True, dedupe_key=f"approve:{member['user_id']}:{a['user_id']}", kind="approval")
    except Exception as e:
        log.error("approval notification: %s", e)


async def current_member(user: dict = Depends(resolve_user)) -> dict:
    uid_ = user["user_id"]
    member = await db.users.find_one({"user_id": uid_}, {"_id": 0})
    if member is None or not member.get("role"):
        cu = _clerk_user(uid_)
        admins = {e.strip().lower() for e in os.environ.get("ADMIN_EMAIL", "").split(",") if e.strip()}
        emails = [e for e in cu.get("email_addresses", [])]
        is_admin = any(e["email_address"].lower() in admins and (e.get("verification") or {}).get("status") == "verified" for e in emails)
        role = "admin" if is_admin else DEFAULT_ROLE
        email = emails[0]["email_address"] if emails else ""
        phones = [p["phone_number"] for p in cu.get("phone_numbers", []) if (p.get("verification") or {}).get("status") == "verified"]
        meta = cu.get("unsafe_metadata") or {}
        first = (cu.get("first_name") or meta.get("first_name") or "").strip()[:60]
        last = (cu.get("last_name") or meta.get("last_name") or "").strip()[:60]
        name = " ".join(x for x in [first, last] if x) or email.split("@")[0] or (phones[0] if phones else "New user")
        await db.users.update_one({"user_id": uid_, "role": {"$in": [None, ""]}}, {"$set": {"role": role}})
        member = await db.users.find_one_and_update(
            {"user_id": uid_},
            {"$setOnInsert": {"user_id": uid_, "id": uid_, "role": role, "name": name, "email": email, "barn_ids": [],
                              "first_name": first, "last_name": last, "phone": phones[0] if phones else "", "auth_method": "email" if email else "phone",
                              "active": True, "created_at": now_iso(), "yard_id": YARD_ID}},
            upsert=True, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if role == "admin":
            for ch in await find_all("channels", {"type": "group"}):
                await db.memberships.update_one({"channel_id": ch["id"], "user_id": uid_},
                                                {"$setOnInsert": {"id": uid(), "channel_id": ch["id"], "user_id": uid_, "pinned": False,
                                                                  "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
    if member.get("role") == "pending" and not member.get("approval_notified_at"):
        claimed = await db.users.update_one({"user_id": uid_, "approval_notified_at": {"$exists": False}}, {"$set": {"approval_notified_at": now_iso()}})
        if claimed.modified_count:  # once per person, even if they sign in on several phones at once
            asyncio.create_task(_tell_admins(member))
    if member.get("env") != ENV:
        await db.users.update_one({"user_id": uid_}, {"$set": {"env": ENV}})
    if member.get("active") is False:
        raise HTTPException(403, "Account revoked")
    if user.get("preview_auto"):
        pr = member.get("preview_role") or "trainer"
        return {**member, "env": ENV, "real_role": member["role"], "preview_auto": True, "role": effective_role(pr)}
    return {**member, "env": ENV, "role": effective_role(member["role"])}


async def get_member_by_user(user_id: str) -> dict | None:
    m = await db.users.find_one({"user_id": user_id}, {"_id": 0})
    return m if m and m.get("role") and m["role"] != "pending" else None


async def active_member(request: Request, member: dict = Depends(current_member)) -> dict:
    if member["role"] == "pending":
        raise HTTPException(403, "Your account is awaiting approval by an administrator")
    qb = request.headers.get("x-queued-by")
    if qb and qb != member["user_id"]:  # something saved on this phone by another person is never sent under this person's name
        raise HTTPException(409, "Saved on this phone by another person — not sent under your name")
    await refresh_matrix()
    if (member_roles(member) <= set(PORTAL_ROLES)) and request.url.path not in PORTAL_EXACT and not request.url.path.startswith(PORTAL_PATHS):
        raise HTTPException(403, "Not available in your portal")
    return member


def require_perm(*perms: str):
    async def check(member: dict = Depends(active_member)) -> dict:
        if not any(has_perm(member, p) for p in perms):
            raise HTTPException(403, "Not allowed")
        return member
    return check


async def horse_scope(member: dict) -> dict:
    if has_perm(member, "horses.read_all"):
        return {}
    return {"barn_id": {"$in": member.get("barn_ids") or []}}


async def allowed_horse_ids(member: dict) -> set | None:
    if has_perm(member, "horses.read_all"):
        return None
    hs = await find_all("horses", await horse_scope(member), proj={"_id": 0, "id": 1}, limit=5000)
    return {h["id"] for h in hs}


async def get_config(key: str, default=None):
    doc = await db.config.find_one({"key": key}, {"_id": 0})
    return doc["value"] if doc else default


async def set_config(key: str, value, actor: str):
    await db.config.update_one({"key": key}, {"$set": {"value": value, "updated_at": now_iso(), "updated_by": actor}}, upsert=True)


# ---------------- horse resolution ----------------
def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


async def horse_index(member: dict | None = None) -> list[dict]:
    q = {"status": {"$ne": "archived"}}
    if member:
        q.update(await horse_scope(member))
    return await find_all("horses", q, proj={"_id": 0, "id": 1, "name": 1, "stable_name": 1, "aliases": 1,
                                             "barn_id": 1, "unnamed_id": 1, "location": 1}, limit=5000)


async def resolve_horse(mention: str, member: dict | None = None, index: list | None = None) -> dict:
    """Return {status: resolved|ambiguous|unknown, horse_id, candidates:[{id,name,score}]}."""
    index = index if index is not None else await horse_index(member)
    m = _norm(mention)
    if not m:
        return {"status": "unknown", "horse_id": None, "candidates": [], "mention": mention}
    exact = []
    for h in index:
        names = [h.get("name"), h.get("stable_name"), h.get("unnamed_id")] + list(h.get("aliases") or [])
        if any(_norm(n) == m for n in names if n):
            exact.append(h)
    if len(exact) == 1:
        return {"status": "resolved", "horse_id": exact[0]["id"], "name": exact[0]["name"], "candidates": [], "mention": mention}
    if len(exact) > 1:
        return {"status": "ambiguous", "horse_id": None, "mention": mention,
                "candidates": [{"id": h["id"], "name": h["name"], "score": 1.0} for h in exact]}
    # a full registered name contained word-for-word in a longer mention ("TEST_ Helvick Dancer", "old Helvick Dancer")
    padded = f" {m} "
    within = [h for h in index if any(n and len(_norm(n).split()) >= 2 and f" {_norm(n)} " in padded
                                      for n in [h.get("name"), h.get("stable_name")] + list(h.get("aliases") or []))]
    if len(within) == 1:
        return {"status": "resolved", "horse_id": within[0]["id"], "name": within[0]["name"], "candidates": [], "mention": mention}
    scored = []
    for h in index:
        names = [h.get("name"), h.get("stable_name")] + list(h.get("aliases") or [])
        best = max(difflib.SequenceMatcher(None, m, _norm(n)).ratio() for n in names if n)
        partial = any(m in _norm(n).split() or (len(m) > 3 and m in _norm(n)) for n in names if n)
        if best >= 0.72 or partial:
            scored.append({"id": h["id"], "name": h["name"], "score": round(max(best, 0.75 if partial else 0), 2)})
    scored.sort(key=lambda x: -x["score"])
    # spelling variants are never auto-resolved: a human selects
    return {"status": "ambiguous" if scored else "unknown", "horse_id": None, "candidates": scored[:5], "mention": mention}


async def users_by_id(ids) -> dict:
    us = await find_all("users", {"user_id": {"$in": list(ids)}}, proj={"_id": 0, "user_id": 1, "name": 1, "role": 1})
    return {u["user_id"]: u for u in us}


async def horses_by_id(ids) -> dict:
    hs = await find_all("horses", {"id": {"$in": list(ids)}}, proj={"_id": 0, "id": 1, "name": 1, "barn_id": 1})
    return {h["id"]: h for h in hs}



async def require_active(ids) -> None:
    """New operational work is only for horses in the yard; departed, archived and merged horses keep their history read-only."""
    for h in await find_all("horses", {"id": {"$in": list(ids)}}, proj={"_id": 0, "name": 1, "status": 1, "merged_into": 1}, limit=500):
        if h.get("status") in ("departed", "left", "archived") or h.get("merged_into"):
            raise HTTPException(422, f"{h['name']} is no longer in the yard register — choose a horse in the yard")
