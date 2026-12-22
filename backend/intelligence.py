"""Contextual reconciliation: the single, scheduled intelligence engine. Structured chat input stays the source of truth.
Once per configured period it reads a bounded window of ordinary (non-structured) messages from non-confidential chats,
compares what the model reports with records already captured, and keeps a source-linked suggestion only for a material gap.
It never creates operational records, completions, administrations, travel, charges or prices. Off and provider-less by default."""
import asyncio
import hashlib
import json
import os
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core import db, now_dt, now_iso, local_date, find_all, require_perm, has_perm, get_config, set_config, log

router = APIRouter(prefix="/api")
DEFAULTS = {"enabled": False, "provider": "none", "frequency_hours": 24, "settle_minutes": 30, "lookback_hours": 48,
            "max_messages": 400, "daily_cap_eur": 0.0, "monthly_cap_eur": 0.0}
# a finding's category -> structured types that already capture it (same horse, within a day = already recorded)
COVERS = {"clipping": {"clipping"}, "farrier": {"farrier"}, "medication": {"peptizole", "antepsin", "antibiotics", "other_medication"},
          "veterinary": {"vet", "scope", "vet_board"}, "movement": {"going_racing"}, "temperature": {"temperatures", "leavers"},
          "weight": {"weights"}, "bandage": {"bandages"}, "trot_up": {"trot_up"}, "correction": set(), "other": set()}
PROVIDERS = {}  # name -> async fn(packet) -> (findings, cost_eur); a real provider is added only after approval


class BudgetReached(Exception):
    pass


async def settings() -> dict:
    return {**DEFAULTS, **(await get_config("intelligence", {}) or {})}


async def eligible_channels() -> list[str]:
    """Confidential and restricted chats (e.g. Knockeen Accidents) never enter any AI path."""
    return [c["id"] for c in await find_all("channels", {"confidential": {"$ne": True}, "restricted": {"$ne": True}}, proj={"_id": 0, "id": 1}, limit=2000)]


async def build_packet(start: str, end: str, cap: int) -> dict:
    chans = await eligible_channels()
    msgs = await find_all("messages", {"channel_id": {"$in": chans}, "created_at": {"$gt": start, "$lte": end}, "deleted": {"$ne": True}, "withdrawn": {"$ne": True}},
                          sort=[("created_at", 1)], limit=cap)
    native = [m for m in msgs if m.get("kind") != "structured"]
    atts = {a["id"]: a for a in await find_all("attachments", {"message_id": {"$in": [m["id"] for m in native]}}, proj={"_id": 0, "id": 1, "mime": 1, "name": 1}, limit=5000)}
    horses = await find_all("horses", {}, proj={"_id": 0, "id": 1, "name": 1, "aliases": 1, "stable_name": 1, "hri_id": 1, "hri.horse_id": 1, "status": 1}, limit=5000)
    day0 = local_date(start)
    existing = await find_all("structured_entries", {"withdrawn": {"$ne": True}, "reported_at": {"$gte": (now_dt() - timedelta(days=14)).isoformat()}},
                              proj={"_id": 0, "type": 1, "horse_id": 1, "reported_at": 1, "message_id": 1, "values": 1}, limit=5000)
    return {"window": {"start": start, "end": msgs[-1]["created_at"] if len(msgs) == cap else end, "from_day": day0},
            "messages": [{"id": m["id"], "channel_id": m["channel_id"], "at": m["created_at"], "author": m.get("author_name"), "text": m.get("text") or "",
                          "transcript": m.get("transcript"), "reply_to": m.get("reply_to"), "edited": bool(m.get("edited_at")),
                          "attachments": [atts[a] for a in m.get("attachment_ids") or [] if a in atts]} for m in native],
            "structured_message_ids": [m["id"] for m in msgs if m.get("kind") == "structured"],
            "register": horses, "existing": existing}


def resolve(mention: str, register: list) -> Optional[str]:
    """One horse only when the name, stable name, alias or HRI id matches exactly one register horse; otherwise unresolved."""
    m = (mention or "").strip().casefold()
    if not m:
        return None
    hits = {h["id"] for h in register if m in {str(x).casefold() for x in [h.get("name"), h.get("stable_name"), h.get("hri_id"), (h.get("hri") or {}).get("horse_id"),
                                                                           *(h.get("aliases") or [])] if x}}
    return next(iter(hits)) if len(hits) == 1 else None


def covered(f: dict, horse_id: Optional[str], existing: list) -> bool:
    types = COVERS.get(f.get("category"), set())
    day = f.get("date")
    if not horse_id or not types or not day:
        return False
    return any(e["horse_id"] == horse_id and e["type"] in types and abs(_days(local_date(e["reported_at"]), day)) <= 1 for e in existing)


def _days(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def fingerprint(f: dict, horse_id: Optional[str]) -> str:
    key = [f.get("category"), horse_id or (f.get("horse") or "").casefold(), f.get("date"), sorted(f.get("message_ids") or [])]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32]


async def reconcile(findings: list, packet: dict, run_id: str) -> dict:
    """Keeps one source-linked suggestion per material gap. Already-recorded items, structured messages and repeats are dropped."""
    ids = {m["id"] for m in packet["messages"]}
    structured = set(packet["structured_message_ids"])
    out = {"kept": 0, "already_recorded": 0, "duplicate": 0, "not_from_window": 0}
    for f in findings:
        src = [i for i in f.get("message_ids") or [] if i in ids and i not in structured]
        if not src:
            out["not_from_window"] += 1  # structured messages are never reinterpreted as new activity
            continue
        hid = resolve(f.get("horse"), packet["register"])
        if covered(f, hid, packet["existing"]):
            out["already_recorded"] += 1
            continue
        doc = {"fp": fingerprint({**f, "message_ids": src}, hid), "category": f.get("category") or "other", "summary": (f.get("summary") or "")[:500],
               "horse_mention": f.get("horse"), "horse_id": hid, "horse_status": "resolved" if hid else "unresolved", "date": f.get("date"),
               "message_ids": src, "channel_ids": sorted({m["channel_id"] for m in packet["messages"] if m["id"] in src}),
               "status": "open", "run_id": run_id, "created_at": now_iso(), "kind": f.get("kind") or "missing"}
        try:
            await db.intelligence_suggestions.insert_one(doc)
            out["kept"] += 1
        except DuplicateKeyError:
            out["duplicate"] += 1
    return out


def _periods():
    d = local_date(now_iso())
    return d, d[:7]


async def reserve(estimate: float, s: dict):
    day, month = _periods()
    row = await db.intelligence_spend.find_one({"_id": "spend"}) or {}
    if (row.get("daily") or {}).get(day, 0) + estimate > s["daily_cap_eur"] or (row.get("monthly") or {}).get(month, 0) + estimate > s["monthly_cap_eur"]:
        raise BudgetReached("Daily or monthly AI spending limit reached")


async def settle(cost: float):
    day, month = _periods()
    await db.intelligence_spend.update_one({"_id": "spend"}, {"$inc": {f"daily.{day}": cost, f"monthly.{month}": cost}}, upsert=True)


async def run_once(reason: str = "schedule") -> dict:
    s = await settings()
    if not s["enabled"]:
        return {"status": "disabled"}
    provider = PROVIDERS.get(s["provider"])
    if not provider:
        return {"status": "no_provider"}
    now = now_dt()
    lease = await db.intelligence_state.find_one_and_update({"_id": "lease", "$or": [{"until": {"$lt": now.isoformat()}}, {"until": None}]},
                                                             {"$set": {"until": (now + timedelta(minutes=15)).isoformat()}}, return_document=ReturnDocument.AFTER)
    if not lease:
        try:
            await db.intelligence_state.insert_one({"_id": "lease", "until": (now + timedelta(minutes=15)).isoformat()})
        except DuplicateKeyError:
            return {"status": "busy"}
    try:
        cp = await db.intelligence_state.find_one({"_id": "checkpoint"}) or {}
        start = cp.get("through") or (now - timedelta(hours=s["lookback_hours"])).isoformat()
        end = (now - timedelta(minutes=s["settle_minutes"])).isoformat()  # late edits and replies settle before a window closes
        if end <= start:
            return {"status": "nothing_due"}
        packet = await build_packet(start, end, int(s["max_messages"]))
        run = {"id": f"run:{start}:{packet['window']['end']}", "reason": reason, "start": start, "end": packet["window"]["end"], "at": now_iso(),
               "messages": len(packet["messages"])}
        if packet["messages"]:
            try:
                await reserve(0.0 if s["provider"] == "simulated" else max(0.01, len(json.dumps(packet)) / 4e6 * 15), s)
            except BudgetReached as e:
                await db.intelligence_runs.insert_one({**run, "status": "budget_reached", "detail": str(e)})
                return {"status": "budget_reached"}
            findings, cost = await provider(packet)
            await settle(cost)
            run.update({"cost_eur": cost, **await reconcile(findings, packet, run["id"])})
        await db.intelligence_state.update_one({"_id": "checkpoint"}, {"$set": {"through": packet["window"]["end"], "at": now_iso()}}, upsert=True)
        await db.intelligence_runs.insert_one({**run, "status": "done"})
        return {"status": "done", **{k: v for k, v in run.items() if k != "_id"}}
    finally:
        await db.intelligence_state.update_one({"_id": "lease"}, {"$set": {"until": None}})


async def loop(stop: asyncio.Event):
    while not stop.is_set():
        try:
            s = await settings()
            last = await db.intelligence_runs.find_one({"status": "done"}, sort=[("at", -1)])
            due = not last or last["at"] < (now_dt() - timedelta(hours=float(s["frequency_hours"]))).isoformat()
            if s["enabled"] and due:
                await run_once()
        except Exception as e:
            log.error("intelligence loop: %s", e)
        try:
            await asyncio.wait_for(stop.wait(), timeout=600)
        except asyncio.TimeoutError:
            pass


async def _simulated(packet: dict):
    """Test-only provider: returns findings stored for fictional messages. Never registered outside isolated test environments."""
    out = []
    for m in packet["messages"]:
        for f in (await db.intelligence_simulated.find_one({"message_id": m["id"]}, {"_id": 0}) or {}).get("findings") or []:
            out.append({**f, "message_ids": f.get("message_ids") or [m["id"]]})
    return out, 0.0


if os.environ.get("INTELLIGENCE_SIMULATED") == "1":
    PROVIDERS["simulated"] = _simulated


class SettingsIn(BaseModel):
    enabled: bool = False
    provider: str = "none"
    frequency_hours: float = 24
    settle_minutes: int = 30
    lookback_hours: int = 48
    max_messages: int = 400
    daily_cap_eur: float = 0.0
    monthly_cap_eur: float = 0.0


@router.get("/admin/intelligence")
async def status(member: dict = Depends(require_perm("system.admin"))):
    return {"settings": await settings(), "providers": ["none", *PROVIDERS], "checkpoint": await db.intelligence_state.find_one({"_id": "checkpoint"}, {"_id": 0}),
            "runs": await find_all("intelligence_runs", {}, sort=[("at", -1)], limit=10), "spend": await db.intelligence_spend.find_one({"_id": "spend"}, {"_id": 0}),
            "open": await db.intelligence_suggestions.count_documents({"status": "open"})}


@router.put("/admin/intelligence")
async def put_settings(body: SettingsIn, member: dict = Depends(require_perm("system.admin"))):
    if body.provider != "none" and body.provider not in PROVIDERS:
        raise HTTPException(422, "That provider is not installed")
    if body.enabled and body.provider == "none":
        raise HTTPException(422, "Choose an approved provider before switching it on")
    if not 1 <= body.frequency_hours <= 168 or not 0 <= body.settle_minutes <= 720 or not 1 <= body.max_messages <= 2000 or min(body.daily_cap_eur, body.monthly_cap_eur) < 0:
        raise HTTPException(422, "Settings out of range")
    await set_config("intelligence", body.model_dump(), member["user_id"])
    return await settings()


@router.post("/admin/intelligence/run")
async def run_now(member: dict = Depends(require_perm("system.admin"))):
    return await run_once("manual")


async def _visible(member: dict) -> dict:
    mine = [m["channel_id"] async for m in db.memberships.find({"user_id": member["user_id"]}, {"channel_id": 1})]
    return {"channel_ids": {"$not": {"$elemMatch": {"$nin": mine}}}}  # only suggestions whose every source chat the reviewer can read


@router.get("/intelligence/suggestions")
async def suggestions(status: str = "open", member: dict = Depends(require_perm("meds.manage"))):
    q = {"$and": [{"status": status}, await _visible(member)]}
    return await find_all("intelligence_suggestions", q, sort=[("created_at", -1)], limit=200)


class ReviewIn(BaseModel):
    action: str
    note: str = ""


@router.post("/intelligence/suggestions/{fp}/review")
async def review(fp: str, body: ReviewIn, member: dict = Depends(require_perm("meds.manage"))):
    """A reviewer closes a suggestion. Recording the activity itself is done through the normal structured form, never from here."""
    if body.action not in ("recorded_via_form", "not_material", "dismissed"):
        raise HTTPException(422, "Unknown action")
    r = await db.intelligence_suggestions.update_one({"$and": [{"fp": fp, "status": "open"}, await _visible(member)]},
                                                     {"$set": {"status": body.action, "reviewed_by": member.get("name"), "reviewed_at": now_iso(), "note": body.note[:500]}})
    if not r.matched_count:
        raise HTTPException(404, "Not found")
    return {"ok": True, "can_record": has_perm(member, "meds.manage")}
