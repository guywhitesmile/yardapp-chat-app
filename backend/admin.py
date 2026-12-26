from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import (db, now_iso, find_all, current_member, require_perm, has_perm, audit, ROLES, RANK, ROLE_LABELS, IN_ENV, effective_role, PORTAL_ROLES,
                  get_config, set_config, PERMS, uid, tasks_enabled, member_roles, top_rank, ADMIN_Q, DEFAULT_PERMS, LOCKED, PERM_LABELS, refresh_matrix)
from notify import DEFAULT_NOTIFY

router = APIRouter(prefix="/api")


@router.get("/me")
async def me(member: dict = Depends(current_member)):
    perms = [p for p in PERMS if has_perm(member, p)] if member["role"] != "pending" else []
    portals = [PORTAL_ROLES[r] for r in sorted(member_roles(member)) if r in PORTAL_ROLES] if member["role"] != "pending" else []
    import portals as transport
    assigned = member["role"] != "pending" and "portal.transport" not in perms and await transport.has_assigned_journey(member)  # a journey to drive without the Driver role
    return {**member, "role_label": ROLE_LABELS[member["role"]], "perms": perms, "demo_environment": True, "transport_assigned": bool(assigned),
            "features": {"tasks": tasks_enabled()}, "portal": PORTAL_ROLES.get(member["role"]), "portals": portals,
            "view_as_roles": [{"role": r, "label": ROLE_LABELS[r]} for r in ROLES if r != "pending"] if member.get("preview_auto") else []}


class ViewAsIn(BaseModel):
    role: str


class ProfileIn(BaseModel):
    first_name: str
    last_name: str


@router.post("/me/profile")
async def set_profile(body: ProfileIn, member: dict = Depends(current_member)):
    """New staff give their first and last name once, while waiting for approval; after that only an administrator changes names."""
    first, last = body.first_name.strip()[:60], body.last_name.strip()[:60]
    if not first or not last:
        raise HTTPException(422, "First name and last name are both required")
    if member["role"] != "pending" and member.get("first_name") and member.get("last_name"):
        raise HTTPException(409, "Ask an administrator to change your name")
    await db.users.update_one({"user_id": member["user_id"]}, {"$set": {"first_name": first, "last_name": last, "name": f"{first} {last}"}})
    await audit(member["user_id"], "user.profile", "user", member["user_id"], {"name": f"{first} {last}"})
    return {"ok": True, "name": f"{first} {last}"}


@router.post("/preview-role")
async def preview_role(body: ViewAsIn, member: dict = Depends(current_member)):
    if not member.get("preview_auto"):
        raise HTTPException(404, "Not found")
    if body.role not in ROLES or body.role == "pending":
        raise HTTPException(422, "Unknown role")
    await db.users.update_one({"user_id": member["user_id"]}, {"$set": {"preview_role": body.role}})
    return {"ok": True, "role": body.role}


@router.get("/users")
async def list_users(admin: dict = Depends(require_perm("users.manage"))):
    people = await find_all("users", IN_ENV, sort=[("name", 1)])
    return {"roles": [{"key": r, "label": ROLE_LABELS[r]} for r in ROLES if RANK[r] <= top_rank(admin)],
            "users": [{**p, "role": effective_role(p.get("role"))} for p in people]}


class RoleIn(BaseModel):
    role: str
    extra_roles: list[str] | None = None


async def _apply_role(admin: dict, user_id: str, role: str, extra: list[str] | None) -> dict:
    allowed = {r for r in ROLES if r != "pending" and RANK[r] <= top_rank(admin)}
    if role not in ROLES or (role != "pending" and role not in allowed) or any(r not in allowed for r in extra or []):
        raise HTTPException(403, "You can only give roles up to your own")
    if user_id == admin["user_id"]:
        raise HTTPException(403, "Nobody can change their own role")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if top_rank(target) > top_rank(admin):
        raise HTTPException(403, "Not allowed")
    was_admin = "admin" in {effective_role(target.get("role")), *(target.get("extra_roles") or [])}
    stays_admin = role == "admin" or "admin" in (extra if extra is not None else (target.get("extra_roles") or []))
    if was_admin and not stays_admin and await db.users.count_documents({**ADMIN_Q, **IN_ENV}) <= 1:
        raise HTTPException(409, "Keep at least one admin")
    ch = {"role": role}
    if extra is not None:
        ch["extra_roles"] = sorted({r for r in extra if r != role})
    if target.get("role") == "pending" and role != "pending":
        ch.update({"approved_at": now_iso(), "approved_by": admin["user_id"]})
    await db.users.update_one({"user_id": user_id}, {"$set": ch})
    await audit(admin["user_id"], "user.role", "user", user_id, {k: str(v) for k, v in ch.items()})
    return {"user_id": user_id, **ch}


class BulkIn(BaseModel):
    user_ids: list[str]
    role: str
    extra_roles: list[str] | None = None
    add_channels: list[str] = []


@router.post("/users/bulk")
async def bulk_role(body: BulkIn, admin: dict = Depends(require_perm("users.manage"))):
    """Approve or re-role several people at once; each person is checked and recorded on their own."""
    done, refused = [], []
    chans = [c["id"] for c in await find_all("channels", {"id": {"$in": body.add_channels}, "type": "group"}, proj={"_id": 0, "id": 1})] if body.add_channels else []
    if len(chans) != len(set(body.add_channels)):
        raise HTTPException(400, "Only existing group chats can be assigned")
    for u in body.user_ids[:200]:
        try:
            await _apply_role(admin, u, body.role, body.extra_roles)
            for cid in chans:
                await db.memberships.update_one({"channel_id": cid, "user_id": u}, {"$setOnInsert": {"id": uid(), "channel_id": cid, "user_id": u, "pinned": False,
                                                                                       "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
            done.append(u)
        except HTTPException as e:
            refused.append({"user_id": u, "reason": e.detail})
    return {"done": done, "refused": refused}


def _shown_grid() -> dict:
    """Portal-only roles reach their own portal and nothing else, so only their portal cells show as on (and stay fixed)."""
    return {p: sorted(set(PERMS[p]) if p.startswith("portal.") else set(PERMS[p]) - set(PORTAL_ROLES)) for p in PERMS}


@router.get("/admin/role-matrix")
async def role_matrix(admin: dict = Depends(require_perm("users.manage"))):
    await refresh_matrix(force=True)
    roles = [r for r in ROLES if r != "pending"]
    return {"roles": [{"key": r, "label": ROLE_LABELS[r]} for r in roles],
            "perms": [{"key": p, "label": PERM_LABELS.get(p, p), "default": sorted(DEFAULT_PERMS[p])} for p in PERMS],
            "grid": _shown_grid(),
            "locked": [list(x) for x in LOCKED] + [[p, r] for p in PERMS for r in PORTAL_ROLES],  # portal-only roles reach their portal only
            "editable": has_perm(admin, "system.admin") or admin["role"] == "trainer"}


class MatrixIn(BaseModel):
    grid: dict[str, list[str]] = {}


@router.put("/admin/role-matrix")
async def save_role_matrix(body: MatrixIn, admin: dict = Depends(require_perm("users.manage"))):
    if not (has_perm(admin, "system.admin") or admin["role"] == "trainer"):
        raise HTTPException(403, "Only the trainer or a system administrator can change role permissions")
    grid = body.grid
    roles = set(ROLES) - {"pending"}
    value = {p: sorted((set(grid.get(p, PERMS[p])) & (roles - set(PORTAL_ROLES))) | (set(DEFAULT_PERMS[p]) & set(PORTAL_ROLES))) for p in PERMS}
    for p in ("system.admin",):  # nobody but admins ever gets system administration from the matrix
        value[p] = ["admin"]
    await db.config.update_one({"key": "role_perms"}, {"$set": {"key": "role_perms", "value": value, "updated_at": now_iso(), "by": admin["user_id"]}}, upsert=True)
    await refresh_matrix(force=True)
    await audit(admin["user_id"], "role_matrix.update", "config", "role_perms", {p: ",".join(v) for p, v in value.items()})
    return {"grid": _shown_grid()}


@router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_perm("users.manage"))):
    return await _apply_role(admin, user_id, body.role, body.extra_roles)



@router.patch("/users/{user_id}")
async def update_user(user_id: str, body: dict, admin: dict = Depends(require_perm("users.manage"))):
    ch = {k: body[k] for k in ("active", "incident_access", "barn_ids", "grants", "name") if k in body}
    if user_id == admin["user_id"] and ("active" in ch or "grants" in ch or "incident_access" in ch):
        raise HTTPException(403, "Nobody can change their own access")
    if "grants" in ch and not has_perm(admin, "system.admin"):
        raise HTTPException(403, "Only a system administrator can give individual permissions")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0, "role": 1, "extra_roles": 1})
    if target and top_rank(target) > top_rank(admin):
        raise HTTPException(403, "Not allowed")
    if (ch.get("active") is False and target and "admin" in {effective_role(target.get("role")), *(target.get("extra_roles") or [])}
            and await db.users.count_documents({**ADMIN_Q, **IN_ENV}) <= 1):
        raise HTTPException(409, "Keep at least one admin")
    if "name" in ch:
        ch["name"] = str(ch["name"]).strip()[:120]
        if not ch["name"]:
            raise HTTPException(422, "Name cannot be empty")
        parts = ch["name"].split(" ", 1)
        ch["first_name"], ch["last_name"] = parts[0], parts[1] if len(parts) > 1 else ""
    if "barn_ids" in ch and not (isinstance(ch["barn_ids"], list) and all(isinstance(b, str) for b in ch["barn_ids"])):
        raise HTTPException(422, "barn_ids must be a list of barn ids")
    for k in ("active", "incident_access"):
        if k in ch and not isinstance(ch[k], bool):
            raise HTTPException(422, f"{k} must be true or false")
    if not await db.users.find_one({"user_id": user_id, **IN_ENV}):
        raise HTTPException(404, "Not found")
    await db.users.update_one({"user_id": user_id}, {"$set": ch})
    if ch.get("active") is False:
        await db.push_subscriptions.update_many({"user_id": user_id}, {"$set": {"status": "revoked", "revoked_at": now_iso()}})
    await audit(admin["user_id"], "user.update", "user", user_id, {k: str(v) for k, v in ch.items()})
    return {"ok": True, **ch}


@router.post("/channels/{cid}/members")
async def channel_members(cid: str, body: dict, admin: dict = Depends(require_perm("users.manage"))):
    if not await db.channels.find_one({"id": cid, "type": "group"}, {"_id": 1}):
        raise HTTPException(404, "Group chat not found")
    for u in body.get("add", []):
        await db.memberships.update_one({"channel_id": cid, "user_id": u}, {"$setOnInsert": {"id": uid(), "channel_id": cid, "user_id": u, "pinned": False,
                                                                                             "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
    for u in body.get("remove", []):
        await db.memberships.delete_one({"channel_id": cid, "user_id": u})
    await audit(admin["user_id"], "channel.members", "channel", cid, body)
    return {"ok": True}


@router.get("/admin/channels")
async def all_channels(admin: dict = Depends(require_perm("users.manage"))):
    chans = await find_all("channels", {"type": "group"}, sort=[("sort_order", 1)])
    for c in chans:
        c["member_ids"] = [m["user_id"] for m in await find_all("memberships", {"channel_id": c["id"]})]
    return chans


@router.get("/admin/health")
async def health(admin: dict = Depends(require_perm("system.admin"))):
    async def cnt(coll, q):
        return await db[coll].count_documents(q)
    jobs = {s: await cnt("jobs", {"status": s}) for s in ("queued", "running", "done", "dead", "cancelled")}
    lag = await db.jobs.find_one({"status": "queued", "run_at": {"$lte": now_iso()}}, {"_id": 0, "run_at": 1}, sort=[("run_at", 1)])
    ai_total, ai_fail = await cnt("ai_usage", {}), await cnt("ai_usage", {"ok": False})
    return {"jobs": jobs, "oldest_due_job": lag["run_at"] if lag else None,
            "outbox": {s: await cnt("outbox", {"status": s}) for s in ("pending", "done", "dead")},
            "notifications": {s: await cnt("notification_attempts", {"status": s}) for s in ("queued", "provider_accepted", "failed", "failed_subscription_revoked")},
            "push_devices": {s: await cnt("push_subscriptions", {"status": s}) for s in ("active", "revoked")},
            "ai": {"calls": ai_total, "failures": ai_fail, "by_kind": await db.ai_usage.aggregate([{"$group": {"_id": "$kind", "n": {"$sum": 1}}}]).to_list(20)},
            "proposals_failed": await cnt("proposals", {"status": "failed"}),
            "dead_letters": await find_all("jobs", {"status": "dead"}, limit=20), "backup": "Platform-managed MongoDB backups — restore drill pending (see runbook)"}


CONFIG_KEYS = {"notifications": DEFAULT_NOTIFY, "thresholds": {"temperature_c": 38.5},
               "feature_flags": {"ai_extraction": True, "push": True}}


@router.get("/admin/config")
async def get_cfg(admin: dict = Depends(require_perm("system.admin"))):
    return {k: {**d, **(await get_config(k, {}) or {})} for k, d in CONFIG_KEYS.items()}


@router.put("/admin/config/{key}")
async def put_cfg(key: str, body: dict, admin: dict = Depends(require_perm("system.admin"))):
    if key not in CONFIG_KEYS:
        raise HTTPException(404, "Unknown key")
    if key == "feature_flags" and body.get("yardman_live"):
        raise HTTPException(409, "Live Yardman integration cannot be enabled: no verified connector")
    await set_config(key, body, admin["user_id"])
    await audit(admin["user_id"], "config.update", "config", key)
    return body


@router.get("/admin/audit")
async def audit_log(entity: str = "", admin: dict = Depends(require_perm("system.admin"))):
    return await find_all("audit", {"entity": entity} if entity else {}, sort=[("at", -1)], limit=300)


@router.post("/admin/demo-reset")
async def demo_reset(body: dict, admin: dict = Depends(require_perm("system.admin"))):
    if body.get("confirm") != "RESET DEMO DATA":
        raise HTTPException(400, "Type RESET DEMO DATA to confirm")
    if await db.horses.find_one({"hri_id": {"$exists": True}}, {"_id": 1}):
        raise HTTPException(409, "Real HRI horses are in this database, so the demo reset is disabled")
    from seed import seed
    await seed(reset=True)
    await audit(admin["user_id"], "demo.reset", "system", "-")
    return {"ok": True}
