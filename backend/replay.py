"""Historical replay (Phase 7). WhatsApp exports from the seven groups are imported into the isolated replay database as
pending items (not messages), then replayed strictly in chronological order across groups with a simulated clock: each
message only becomes visible, and is interpreted, at its original Europe/Dublin time. Nothing notifies anyone, nothing is
written to external systems. Real (non-sample) exports and their AI interpretation are refused until the security
checkpoint is signed off and the caller is signed in for real (not preview auto-login)."""
import asyncio
import hashlib
import io
import json
import os
import re
import zipfile
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pymongo.errors import DuplicateKeyError

from core import (db, uid, real_now_iso, find_all, require_perm, audit, log, TZ, CURRENT_ENV, SIM_NOW, get_config, ENVS, clean, ROLES)
from storage import put_bytes, get_bytes
from pydantic import BaseModel

WORKER = uid()  # this process; a run is processed by exactly one worker holding its lease
LEASE_S = 180
ATTEMPTS = 3


class ReplayFailure(Exception):
    """A material processing failure: the run pauses on this message instead of letting later messages overtake it."""

router = APIRouter(prefix="/api/admin/replay")
SAMPLE_DIR = "/app/scripts/replay_samples"
GROUPS = ["Work", "Racing", "Horses for clipping", "Ted / Chiropractor", "Gallops and Entries", "H de B Travel", "Knockeen Accidents"]
CONFIDENTIAL = "Knockeen Accidents"
DATASET_CLASSES = ("real", "anonymised_reviewed")
STAGES = {"day": 1, "week": 7, "month": 31, "six_months": 183}
MAX_CONTEXT_DAYS = 7
LINE = [re.compile(r"^\[(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?\] ([^:]+): (.*)$"),
        re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])? - ([^:]+): (.*)$")]
ATTACHED = [re.compile(r"<attached: ([^>]+)>"), re.compile(r"^(\S+\.\w{2,5}) \(file attached\)", re.M)]
OMITTED = re.compile(r"<Media omitted>|(image|video|audio|document|sticker|GIF) omitted", re.I)
SYSTEMLINE = re.compile(r"end-to-end encrypted|created group|added |left$|changed the subject|changed this group|joined using|security code", re.I)
DELETED = re.compile(r"^(This message was deleted|You deleted this message)$", re.I)
KIND = {"photo": ("jpg", "jpeg", "png", "webp", "heic"), "voice": ("opus", "m4a", "mp3", "ogg", "aac", "wav"),
        "video": ("mp4", "mov", "3gp", "avi"), "document": ("pdf", "xlsx", "xls", "csv", "docx", "doc", "txt")}
MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "heic": "image/heic", "opus": "audio/ogg",
        "ogg": "audio/ogg", "m4a": "audio/mp4", "mp3": "audio/mpeg", "aac": "audio/aac", "wav": "audio/wav", "mp4": "video/mp4", "mov": "video/quicktime",
        "pdf": "application/pdf", "csv": "text/csv", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt": "text/plain"}
# unit costs used ONLY when no measured average exists yet (USD; calculated, not billed)
DEFAULT_UNIT = {"text": 0.0023, "escalation_rate": 0.3, "advanced": 0.0137, "photo": 0.02, "voice_minute": 0.006, "document": 0.01, "voice_avg_min": 0.5}
FICTIONAL_PER_MESSAGE = 0.035  # fictional replay 2026-12-04: $0.4177 over 12 interpreted messages
_tasks: dict = {}


def use_replay():
    if CURRENT_ENV.get() not in ("autotest", "fictional"):  # tests and the fictional test route keep their own databasests stay in their own database
        CURRENT_ENV.set("replay")


def kind_of(fn: str) -> str:
    ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
    return next((k for k, exts in KIND.items() if ext in exts), "document")


def to_utc(d, mo, y, h, mi, s, ap) -> tuple[datetime, list]:
    """WhatsApp export times are the phone's local time (Europe/Dublin). DST: a time inside the spring-forward gap or the
    repeated autumn hour is flagged, never silently shifted."""
    y = int(y) + (2000 if len(y) == 2 else 0)
    hh = (int(h) % 12 + (12 if ap.lower() == "pm" else 0)) if ap else int(h)
    naive = datetime(y, int(mo), int(d), hh, int(mi), int(s or 0))
    a, b = naive.replace(tzinfo=TZ, fold=0), naive.replace(tzinfo=TZ, fold=1)
    flags = []
    if a.astimezone(timezone.utc).astimezone(TZ).replace(tzinfo=None) != naive:
        flags.append("non-existent local time (clocks went forward)")
    elif a.utcoffset() != b.utcoffset():
        flags.append("ambiguous local time (clocks went back) — earlier occurrence used")
    return a.astimezone(timezone.utc), flags


def parse_text(text: str) -> list[dict]:
    out, cur = [], None
    for n, raw in enumerate(text.splitlines(), 1):
        raw = raw.replace("\u200e", "").replace("\u202f", " ")
        m = next((r.match(raw) for r in LINE if r.match(raw)), None)
        if m:
            d, mo, y, h, mi, s, ap, who, body = m.groups()
            at, flags = to_utc(d, mo, y, h, mi, s, ap)
            cur = {"line": n, "at": at, "who": who.strip(), "text": body, "time_flags": flags}
            out.append(cur)
        elif cur:
            cur["text"] += "\n" + raw  # multi-line message
    keep = []
    for m in out:
        t = m["text"]
        files = [f.strip() for r in ATTACHED for f in r.findall(t)]
        m["attachments"] = [{"filename": f, "kind": kind_of(f)} for f in files]
        if OMITTED.search(t):
            m["attachments"].append({"filename": None, "kind": (OMITTED.search(t).group(1) or "media").lower(), "missing": "omitted from export"})
        for r in ATTACHED:
            t = r.sub("", t)
        t = OMITTED.sub("", t).strip()
        if DELETED.match(t):
            m["deleted"] = True
            t = ""
        m["text"] = t
        if not t and not m["attachments"] and not m.get("deleted"):
            continue
        if SYSTEMLINE.search(t) and len(t) < 80 and not m["attachments"]:
            continue
        keep.append(m)
    return keep


def read_export(filename: str, raw: bytes) -> tuple[str, dict]:
    if filename.lower().endswith(".zip"):
        z = zipfile.ZipFile(io.BytesIO(raw))
        txt = next((n for n in z.namelist() if n.lower().endswith(".txt")), None)
        if not txt:
            raise HTTPException(422, "No chat .txt inside the export")
        files = {os.path.basename(n): z.read(n) for n in z.namelist() if n != txt and not n.endswith("/")}
        return z.read(txt).decode("utf-8-sig"), files
    return raw.decode("utf-8-sig"), {}


def item_key(group: str, m: dict, seq: int) -> str:
    return hashlib.sha256(f"{group}|{m['at'].isoformat()}|{m['who']}|{m['text']}|{[a.get('filename') for a in m['attachments']]}|{seq}".encode()).hexdigest()


async def import_export(member: dict, filename: str, raw: bytes, group: str, sample: bool) -> dict:
    if group not in GROUPS:
        raise HTTPException(422, f"Unknown group — choose one of: {', '.join(GROUPS)}")
    text, files = read_export(filename, raw)
    msgs = parse_text(text)
    imp = {"id": uid(), "filename": filename, "group": group, "sample": sample, "file_hash": hashlib.sha256(raw).hexdigest(), "imported_at": real_now_iso(),
           "imported_by": member["user_id"], "parsed": len(msgs)}
    added = dup = missing = 0
    seen = {}
    for m in msgs:
        k0 = (m["at"], m["who"], m["text"])
        seen[k0] = seen.get(k0, -1) + 1
        atts = []
        for a in m["attachments"]:
            if a.get("filename") and a["filename"] in files:
                data = files[a["filename"]]
                h = hashlib.sha256(data).hexdigest()
                ext = a["filename"].rsplit(".", 1)[-1].lower()
                if not await db.replay_files.find_one({"hash": h}):
                    await db.replay_files.insert_one({"hash": h, "path": await put_bytes(f"replay/{h}", data, MIME.get(ext, "application/octet-stream")),
                                                      "size": len(data), "mime": MIME.get(ext, "application/octet-stream")})
                atts.append({**a, "hash": h, "mime": MIME.get(ext, "application/octet-stream"), "size": len(data)})
            else:
                missing += 1
                atts.append({**a, "missing": a.get("missing") or "referenced but not in the export"})
        doc = {"id": uid(), "key": item_key(group, m, seen[k0]), "import_id": imp["id"], "group": group, "sample": sample, "line": m["line"],
               "occurred_at": m["at"].isoformat(), "local_date": m["at"].astimezone(TZ).date().isoformat(), "who": m["who"], "text": m["text"],
               "deleted": m.get("deleted", False), "time_flags": m["time_flags"], "attachments": atts, "status": "pending"}
        try:
            await db.replay_items.insert_one(doc)
            added += 1
        except DuplicateKeyError:
            dup += 1  # repeated import of the same export never duplicates messages
    imp.update(added=added, duplicates_skipped=dup, missing_attachments=missing,
               first=min((m["at"] for m in msgs), default=None), last=max((m["at"] for m in msgs), default=None))
    await db.replay_imports.insert_one({**imp})
    await audit(member["user_id"], "replay.import", "replay_import", imp["id"], {"group": group, "added": added, "sample": sample})
    return clean(imp)


async def checkpoint() -> dict:
    """Valid only if signed off, unchanged since (fingerprint) and every automated check passes NOW (re-run each time)."""
    from security import checkpoint_valid
    return await checkpoint_valid()


async def reference_status() -> dict:
    ref = await get_config("replay_reference")
    return {"approved": bool(ref and ref.get("approved_by")), **(ref or {}),
            "horses": await db.horses.count_documents({}), "staff": await db.users.count_documents({"roster": True})}


async def load_reference(member: dict, pack: dict, sample: bool) -> dict:
    """Approved reference pack: horses (+aliases), staff roster with roles, accounts, ownership, charging rules. Replaces
    the replay database's reference data only; roles are never inferred from names."""
    for s in pack.get("staff") or []:
        if s.get("role") not in ROLES or s.get("role") == "pending":
            raise HTTPException(422, f"Staff '{s.get('whatsapp_name')}' needs an approved role: one of {', '.join(r for r in ROLES if r != 'pending')}")
    if not pack.get("approved_by"):
        raise HTTPException(422, "The reference pack must name who approved it (approved_by)")
    bad = [o for o in pack.get("horse_owners") or [] if not (o.get("horse_id") and o.get("account_id") and o.get("from") and o.get("share"))]
    if bad:
        raise HTTPException(422, f"{len(bad)} ownership row(s) need horse_id, account_id, share and from (date ownership began)")
    if await db.replay_items.count_documents({"status": {"$ne": "pending"}}):
        raise HTTPException(409, "Reset the replay before changing reference data")
    if db.name not in (ENVS["replay"], ENVS["autotest"], ENVS["fictional"]):  # isolated history databases only, never demo/production
        raise HTTPException(500, "Refused: not an isolated replay or fictional test database")
    # the replay database holds ONLY the approved pack: anything else (e.g. copied demo records) is replaced
    for coll, key in (("horses", "horses"), ("accounts", "accounts"), ("horse_owners", "horse_owners"), ("charge_rules", "charge_rules")):
        await db[coll].delete_many({})
        docs = [{**d, "id": d.get("id") or uid(), "replay_reference": True, "created_at": real_now_iso(), "yard_id": "knockeen"} for d in pack.get(key) or []]
        if coll == "horses":
            docs = [{"status": "active", "aliases": [], "location": {"type": "yard", "label": "Knockeen (home)"}, "barn_id": None, **d,
                     "register_source": "approved_reference"} for d in docs]
        if docs:
            await db[coll].insert_many(docs, bypass_document_validation=True)
    await db.users.delete_many({})
    await db.memberships.delete_many({})
    for s in pack.get("staff") or []:
        if not s.get("role"):
            raise HTTPException(422, f"Staff '{s.get('whatsapp_name')}' has no approved role")
        u = {"user_id": f"wa_{hashlib.sha256(s['whatsapp_name'].encode()).hexdigest()[:12]}", "name": s.get("name") or s["whatsapp_name"],
             "whatsapp_name": s["whatsapp_name"], "role": s["role"], "grants": s.get("grants") or [], "barn_ids": [], "active": True, "roster": True,
             "created_at": real_now_iso(), "yard_id": "knockeen"}
        await db.users.insert_one({**u, "id": u["user_id"]})
    if not await db.channels.count_documents({}):
        for g in GROUPS:
            await db.channels.insert_one({"id": uid(), "name": g, "type": "group", "confidential": g == "Knockeen Accidents", "created_at": real_now_iso()})
    ref = {"approved_by": pack["approved_by"], "approved_at": pack.get("approved_at") or real_now_iso(), "sample": sample, "loaded_by": member["user_id"],
           "notes": pack.get("notes"), "counts": {k: len(pack.get(k) or []) for k in ("horses", "staff", "accounts", "horse_owners", "charge_rules")}}
    await db.config.update_one({"key": "replay_reference"}, {"$set": {"key": "replay_reference", "value": ref}}, upsert=True)
    await audit(member["user_id"], "replay.reference", "config", "replay_reference", ref["counts"])
    return ref


async def unit_costs() -> dict:
    """Measured average cost per replayed message (all calls: text, escalation, vision, voice, documents) once 10+ exist; else defaults."""
    out, basis = dict(DEFAULT_UNIT), {}
    agg = await db.ai_usage.aggregate([{"$match": {"message_id": {"$ne": None}, "ok": True}},
                                       {"$group": {"_id": "$message_id", "c": {"$sum": {"$ifNull": ["$calc_cost_usd", 0]}}}}]).to_list(100000)
    if len(agg) >= 10:
        out["per_message"] = sum(a["c"] for a in agg) / len(agg)
        basis["per_message"] = f"measured average over {len(agg)} interpreted messages in this database (calculated, not billed)"
    else:
        out["per_message"] = FICTIONAL_PER_MESSAGE
        basis["per_message"] = "measured on the fictional sample pack: about $0.035 per interpreted message incl. escalation, photos, voice and documents (calculated, not billed)"
    return {"unit": out, "basis": basis or {"all": "defaults from the fictional benchmark (not measured on real data)"}}


def selection(start: str, end: str, groups: list) -> dict:
    return {"local_date": {"$gte": start, "$lte": end}, "group": {"$in": groups or GROUPS}}


async def estimate(start: str, end: str, groups: list, media: dict) -> dict:
    q = selection(start, end, groups)
    items = await find_all("replay_items", q, limit=200000, proj={"_id": 0, "text": 1, "attachments": 1, "group": 1, "status": 1, "sample": 1})
    done = sum(1 for i in items if i["status"] != "pending")
    items = [i for i in items if i["status"] == "pending"]  # cost and counts only for what would actually be replayed
    ai_items = [i for i in items if i["group"] != "Knockeen Accidents"]
    n_text = sum(1 for i in ai_items if i["text"])
    att = [a for i in ai_items for a in i["attachments"] if not a.get("missing")]
    n = {k: sum(1 for a in att if a["kind"] == k) for k in ("photo", "voice", "video", "document")}
    u = (await unit_costs())
    c = u["unit"]
    cost = n_text * (c["text"] + c["escalation_rate"] * c["advanced"])
    cost += (n["photo"] * c["photo"] if media.get("photos", True) else 0) + (n["document"] * c["document"] if media.get("documents", True) else 0)
    cost += (n["voice"] * c["voice_avg_min"] * (c["voice_minute"] + c["text"]) if media.get("voice", True) else 0)
    if c.get("per_message"):
        cost = max(cost, c["per_message"] * (n_text + n["photo"] + n["voice"] + n["document"]))
    return {"messages": len(items) + done, "already_replayed": done, "pending": len(items), "excluded_confidential": len(items) - len(ai_items),
            "text_messages": n_text, "attachments": n, "missing_attachments": sum(1 for i in items for a in i["attachments"] if a.get("missing")),
            "videos_not_processed": n["video"], "estimated_cost_usd": round(cost * 1.15, 2), "includes": "text + escalation + vision + voice + documents, +15% retries/Ask",
            "unit_costs": u, "sample_only": all(i.get("sample") for i in items)}


async def stand_in(who: str) -> dict:
    u = await db.users.find_one({"whatsapp_name": who}, {"_id": 0})
    if u:
        return u
    # not on the approved roster: kept as an unverified author with no role permissions (never inferred from the name)
    u = {"user_id": f"wa_{hashlib.sha256(who.encode()).hexdigest()[:12]}", "name": who, "whatsapp_name": who, "role": "unverified", "grants": [],
         "barn_ids": [], "active": True, "roster": False, "unverified_author": True, "created_at": real_now_iso(), "yard_id": "knockeen"}
    await db.users.update_one({"user_id": u["user_id"]}, {"$setOnInsert": {**u, "id": u["user_id"]}}, upsert=True)
    return u


async def interpret(u: dict, msg: dict, media: dict):
    """Interpretation + document routing, then a check that nothing materially failed (a failed AI step must not pass silently)."""
    from ai import process_message
    from invoices import route_chat_documents, process_invoice
    await process_message(u, msg)
    p = await db.proposals.find_one({"message_id": msg["id"]}, {"_id": 0, "status": 1, "error": 1})
    if p and p.get("status") in ("failed", "processing"):
        raise ReplayFailure(f"interpretation failed: {p.get('error') or p['status']}")
    if media.get("documents", True):
        await route_chat_documents(msg)
        for inv in await find_all("invoices", {"provenance.message_id": msg["id"], "status": "extraction_failed"}, proj={"_id": 0, "id": 1}):
            await process_invoice(inv["id"])  # retry of an earlier failed extraction (the file itself is deduplicated by hash)
            if (await db.invoices.find_one({"id": inv["id"]}, {"_id": 0, "status": 1}) or {}).get("status") == "extraction_failed":
                raise ReplayFailure("invoice/document extraction failed")


async def replay_item(item: dict, run: dict):
    from ai import BudgetExhausted
    from chat import transcribe_bytes
    media = run["media"]
    SIM_NOW.set(datetime.fromisoformat(item["occurred_at"]))
    ch = await db.channels.find_one({"name": item["group"]}, {"_id": 0})
    u = await stand_in(item["who"])
    prior = await db.messages.find_one({"replay_key": item["key"]}, {"_id": 0})
    if prior:  # retry after a partial failure: the stored message is reused, never duplicated; later steps are idempotent
        vis = [a["id"] for a in await find_all("attachments", {"message_id": prior["id"]}, proj={"_id": 0, "id": 1, "processing_note": 1}) if not a.get("processing_note")]
        await interpret(u, {**prior, "attachment_ids": vis}, media)
        return prior["id"]
    await db.memberships.update_one({"channel_id": ch["id"], "user_id": u["user_id"]},
                                    {"$setOnInsert": {"id": uid(), "channel_id": ch["id"], "user_id": u["user_id"], "replay_run": run["id"]}}, upsert=True)
    mid, att_ids, transcript, notes = uid(), [], None, []
    for a in item["attachments"]:
        if a.get("missing"):
            notes.append(f"{a['kind']} {a.get('filename') or ''} missing: {a['missing']}".strip())
            continue
        f = await db.replay_files.find_one({"hash": a["hash"]}, {"_id": 0})
        att = {"id": uid(), "message_id": mid, "channel_id": ch["id"], "filename": a["filename"], "mime": a["mime"], "size": a["size"], "path": f["path"],
               "hash": a["hash"], "uploaded_by": u["user_id"], "created_at": item["occurred_at"], "replay_run": run["id"], "kind": a["kind"]}
        if a["kind"] == "video":
            att["processing_note"] = "video is preserved but not interpreted (unsupported)"
            notes.append(att["processing_note"])
        if a["kind"] == "photo" and not media.get("photos", True):
            att["processing_note"] = "photo preserved, not interpreted (photos switched off for this run)"
        await db.attachments.insert_one(dict(att))
        att_ids.append(att["id"])
        if a["kind"] == "voice" and media.get("voice", True) and ch.get("confidential") is not True:
            try:
                transcript = await transcribe_bytes(await get_bytes(f["path"]), a["filename"], {"message_id": mid, "replay_run": run["id"]})
            except BudgetExhausted:
                raise
            except Exception as e:
                raise ReplayFailure(f"voice note could not be transcribed: {str(e)[:120]}")
    msg = {"id": mid, "channel_id": ch["id"], "author_id": u["user_id"], "text": item["text"], "kind": "voice" if transcript and not item["text"] else "text",
           "client_id": f"replay:{item['key']}", "reply_to": None, "attachment_ids": [x for x in att_ids if x], "mentions": [], "reactions": {}, "acks": [],
           "transcript": transcript, "created_at": item["occurred_at"], "server_received_at": real_now_iso(), "yard_id": "knockeen",
           "replay_run": run["id"], "replay_key": item["key"], "job_id": f"replay:{run['id']}", "deleted_in_source": item.get("deleted", False),
           "replay_phase": "context" if item["local_date"] < run["start"] else "evaluated",
           "source_notes": notes + item.get("time_flags", [])}
    await db.messages.insert_one(dict(msg))
    await db.message_identity.update_one({"message_id": mid}, {"$setOnInsert": {"message_id": mid, "at": item["occurred_at"], "snapshot": u}}, upsert=True)
    # photos (HEIC converted to a JPEG copy) reach the model only when the run allows them; video never does
    vis = [x for x in att_ids if (await db.attachments.find_one({"id": x}, {"_id": 0, "processing_note": 1, "kind": 1}) or {}).get("processing_note") is None]
    await interpret(u, {**msg, "attachment_ids": vis}, media)
    return mid


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _lease(run_id: str) -> bool:
    """Exactly one worker (process or host) advances a run; a crashed worker's lease expires and another may take over."""
    r = await db.replay_runs.find_one_and_update(
        {"id": run_id, "status": "running", "$or": [{"worker": None}, {"worker": WORKER}, {"lease_until": {"$lt": _now().isoformat()}}]},
        {"$set": {"worker": WORKER, "lease_until": (_now() + timedelta(seconds=LEASE_S)).isoformat()}})
    return r is not None


async def _release(run_id: str, final: bool = False):
    await db.replay_runs.update_one({"id": run_id, "worker": WORKER}, {"$set": {"worker": None, "lease_until": None}})
    if final:
        await db.replay_locks.delete_one({"_id": "active", "run_id": run_id})


async def _pause(run_id: str, reason: str, item: dict | None = None):
    await db.replay_runs.update_one({"id": run_id, "status": "running"}, {"$set": {"status": "paused", "paused_reason": reason, "paused_at": real_now_iso(),
                                                                              "paused_on": {k: item.get(k) for k in ("id", "key", "group", "occurred_at", "who")} if item else None}})


async def run_loop(run_id: str):
    """Strictly sequential: one message at a time in original order. A message that still fails after ATTEMPTS pauses the run on
    that message, so nothing later can be interpreted without it; resuming retries it first. Budget is checked before every
    provider request (ai.reserve); a shortfall pauses the run with the message returned to pending."""
    from ai import BUDGET_RUN, BudgetExhausted
    use_replay()
    while True:
        run = await db.replay_runs.find_one({"id": run_id}, {"_id": 0})
        if not run or run["status"] != "running":
            await _release(run_id, final=bool(run) and run["status"] in ("completed", "cancelled"))
            return
        if not await _lease(run_id):
            await asyncio.sleep(30)  # another worker holds the run (or a crashed worker's lease has not expired yet)
            continue
        blocked = await db.replay_items.find_one({"run_id": run_id, "status": "failed"}, {"_id": 0})
        if blocked:
            await _pause(run_id, f"Paused on a failed message ({blocked['group']}, {blocked['occurred_at'][:16]}): {blocked.get('error')}. Resume retries it first.", blocked)
            continue
        item = await db.replay_items.find_one({**selection(run.get("context_start") or run["start"], run["end"], run["groups"]), "status": {"$in": ["pending", "processing"]}},
                                              {"_id": 0}, sort=[("occurred_at", 1), ("group", 1), ("line", 1)])
        if not item:
            await db.replay_runs.update_one({"id": run_id}, {"$set": {"status": "completed", "finished_at": real_now_iso()}})
            await db.config.update_one({"key": "replay_clock"}, {"$set": {"key": "replay_clock", "value": run.get("clock")}}, upsert=True)
            continue
        await db.replay_items.update_one({"id": item["id"]}, {"$set": {"status": "processing", "run_id": run_id}})
        tok = BUDGET_RUN.set(run_id)
        err = None
        try:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    mid = await replay_item(item, run)
                    err = None
                    break
                except BudgetExhausted:
                    raise
                except Exception as e:
                    err = f"attempt {attempt}/{ATTEMPTS}: {str(e)[:250]}"
                    log.error("replay item %s failed (%s)", item["id"], err)
                    await db.replay_items.update_one({"id": item["id"]}, {"$push": {"failures": {"at": real_now_iso(), "error": err}}})
                    if attempt < ATTEMPTS:
                        await asyncio.sleep(2 * attempt)
            if err:
                await db.replay_items.update_one({"id": item["id"]}, {"$set": {"status": "failed", "error": err}})
                await db.replay_runs.update_one({"id": run_id}, {"$inc": {"failed": 1}})
                continue  # the next pass pauses the run on this message
            await db.replay_items.update_one({"id": item["id"]}, {"$set": {"status": "done", "message_id": mid, "processed_at": real_now_iso()}})
            await db.replay_runs.update_one({"id": run_id}, {"$inc": {"done": 1}, "$set": {"clock": item["occurred_at"]}})
        except BudgetExhausted as e:
            await db.replay_items.update_one({"id": item["id"]}, {"$set": {"status": "pending"}})
            await _pause(run_id, f"Paused before an AI request: {e}. Approve a higher total to continue; this message is retried first.", item)
        finally:
            BUDGET_RUN.reset(tok)
            SIM_NOW.set(None)


def start_task(run_id: str):
    t = _tasks.get(run_id)
    if not t or t.done():
        _tasks[run_id] = asyncio.create_task(run_loop(run_id))


async def resume_runs():
    """Server restart: an interrupted message goes back to pending and is re-run idempotently (its stored message, items and
    charges are reused, never duplicated); running runs continue from that message once their lease is free."""
    use_replay()
    for it in await find_all("replay_items", {"status": "processing"}, proj={"_id": 0, "id": 1}):
        await db.replay_items.update_one({"id": it["id"]}, {"$set": {"status": "pending"}, "$push": {"failures": {"at": real_now_iso(), "error": "interrupted by restart (resumed)"}}})
    for r in await find_all("replay_runs", {"status": "running"}, proj={"_id": 0, "id": 1}):
        start_task(r["id"])


async def results(run: dict) -> dict:
    """Evaluated-day results; messages from the preceding context period are summarised separately."""
    done = await find_all("replay_items", {"run_id": run["id"], "status": "done"}, limit=200000, proj={"_id": 0, "message_id": 1, "local_date": 1})
    res = await summarise(run, [i["message_id"] for i in done if i["local_date"] >= run["start"]])
    ctx = await summarise(run, [i["message_id"] for i in done if i["local_date"] < run["start"]])
    res["context"] = {k: ctx[k] for k in ("messages", "items", "operations", "ai_calls", "calc_cost_usd")}
    res["total_calc_cost_usd"] = round(res["calc_cost_usd"] + ctx["calc_cost_usd"], 4)
    return res


async def summarise(run: dict, mids: list) -> dict:
    props = await find_all("proposals", {"message_id": {"$in": mids}}, limit=200000, proj={"_id": 0, "items": 1})
    items = [i for p in props for i in p.get("items") or []]
    by = {}
    for i in items:
        by[i.get("status")] = by.get(i.get("status"), 0) + 1
    unresolved = sorted({h.get("mention") for i in items for h in i.get("horses") or [] if h.get("status") != "resolved" and h.get("mention")})
    usage = await find_all("ai_usage", {"message_id": {"$in": mids}}, limit=200000, proj={"_id": 0, "calc_cost_usd": 1, "kind": 1, "actual_input_tokens": 1})
    return {"messages": len(mids), "items": len(items), "items_by_handling": by,
            "operations": await db.operations.count_documents({"evidence.message_id": {"$in": mids}}),
            "treatment_instructions": await db.treatment_instructions.count_documents({"source.message_id": {"$in": mids}}),
            "charge_candidates": await db.charge_candidates.count_documents({"source.message_id": {"$in": mids}}),
            "invoices": await db.invoices.count_documents({"provenance.message_id": {"$in": mids}}),
            "open_clarifications": by.get("needs_clarification", 0),
            "unresolved_horse_mentions": unresolved[:200],
            "failed_items": await find_all("replay_items", {"run_id": run["id"], "status": "failed"}, limit=200, proj={"_id": 0, "id": 1, "group": 1, "occurred_at": 1, "error": 1, "who": 1}),
            "ai_calls": len(usage), "calc_cost_usd": round(sum(u.get("calc_cost_usd") or 0 for u in usage), 4),
            "provider_reported_calls": sum(1 for u in usage if u.get("actual_input_tokens"))}


# ---------------- API (admin only; always acts on the isolated replay database) ----------------
_admin = require_perm("users.manage")


def fictional() -> bool:
    return CURRENT_ENV.get() == "fictional"


FICTIONAL_LABEL = "FICTIONAL TEST DATA — independently prepared, declared fully fictional; not real yard data"


async def holds_real_data() -> bool:
    if fictional():
        return False
    ref = await get_config("replay_reference") or {}
    return bool(await db.replay_imports.find_one({"sample": False}, {"_id": 1})) or ref.get("sample") is False


async def admin(member: dict = Depends(_admin)) -> dict:
    """Admins only; once the replay database holds real data, preview auto-login can't even see counts or names."""
    use_replay()
    from core import fictional_dev_mode
    if fictional() and member.get("preview_auto") and not fictional_dev_mode():
        raise HTTPException(403, "The fictional test route needs a genuine administrator sign-in (preview auto-login is not used here)")
    if member.get("preview_auto") and await holds_real_data():
        raise HTTPException(403, "This replay database holds real data. Sign in for real to use it.")
    return member


async def gate_real(member: dict, sample_only: bool):
    if sample_only:
        return
    if fictional():  # independently prepared fictional data: genuine admin (or developer test mode) + recorded declaration
        from core import fictional_dev_mode
        if member.get("preview_auto") and not fictional_dev_mode():
            raise HTTPException(403, "The fictional test route needs a genuine administrator sign-in")
        if not await get_config("fictional_declaration"):
            raise HTTPException(403, "Record the fictional-dataset declaration first (approver, independent review reference, confirmations)")
        return
    cp = await checkpoint()
    if not cp.get("passed"):
        raise HTTPException(403, f"Real (non-sample) data is blocked: security checkpoint not valid ({cp.get('reason')})")
    if member.get("preview_auto"):
        raise HTTPException(403, "Real data needs a real sign-in (preview auto-login is not allowed)")


@router.get("")
async def overview(member: dict = Depends(admin)):
    use_replay()
    imports = await find_all("replay_imports", {}, sort=[("imported_at", -1)], limit=50)
    agg = await db.replay_items.aggregate([{"$group": {"_id": {"g": "$group", "s": "$status"}, "n": {"$sum": 1}, "first": {"$min": "$local_date"},
                                                        "last": {"$max": "$local_date"}}}]).to_list(200)
    runs = await find_all("replay_runs", {}, sort=[("created_at", -1)], limit=20)
    clock = await get_config("replay_clock")
    mode = {"mode": "fictional_test", "label": FICTIONAL_LABEL, "declaration": await get_config("fictional_declaration"),
            "checkpoint": {"passed": False, "not_required": True, "reason": "not required for declared fictional test data"}} if fictional() else \
        {"mode": "historical_replay", "checkpoint": await checkpoint()}
    return {"database": ENVS[CURRENT_ENV.get()], "groups": GROUPS, "stages": STAGES, "imports": imports, "reference": await reference_status(),
            "items": [{"group": a["_id"]["g"], "status": a["_id"]["s"], "count": a["n"], "first": a["first"], "last": a["last"]} for a in agg],
            "runs": runs, "clock": clock, "routing": await get_config("ai_routing", "advanced_only"), **mode,
            "samples": sorted(f for f in os.listdir(SAMPLE_DIR) if f.endswith((".zip", ".txt")) and "FICTIONAL" in f)}


class DeclarationIn(BaseModel):
    approved_by: str
    review_ref: str
    fully_fictional: bool
    no_real_personal_or_confidential_information: bool


@router.post("/fictional-declaration")
async def fictional_declaration(body: DeclarationIn, member: dict = Depends(admin)):
    """Fictional test route only. A named approver declares the dataset fully fictional; recorded and audited."""
    if not fictional():
        raise HTTPException(409, "Declarations apply to the fictional test route only; real data needs the full security checkpoint")
    from core import fictional_dev_mode
    if member.get("preview_auto") and not fictional_dev_mode():
        raise HTTPException(403, "A genuine administrator sign-in is required")
    if not (body.approved_by.strip() and body.review_ref.strip() and body.fully_fictional and body.no_real_personal_or_confidential_information):
        raise HTTPException(422, "Name the approver, give the independent review reference and confirm both statements")
    rec = {"id": uid(), "approved_by": body.approved_by.strip(), "review_ref": body.review_ref.strip(), "by_user": member["user_id"], "at": real_now_iso(),
           "statements": ["The dataset is fully fictional", "It contains no real personal or confidential information"]}
    await db.config.update_one({"key": "fictional_declaration"}, {"$set": {"key": "fictional_declaration", "value": rec}}, upsert=True)
    await db.fictional_declarations.insert_one({**rec})
    await audit(member["user_id"], "fictional.declaration", "fictional_dataset", rec["id"], {"approved_by": rec["approved_by"], "review_ref": rec["review_ref"]})
    return rec


@router.post("/reference")
async def api_reference(file: UploadFile = File(...), member: dict = Depends(admin)):
    use_replay()
    await gate_real(member, False)  # anything uploaded is treated as real data (or, on the fictional route, needs the declaration)
    raw = await file.read()
    pack = pack_from_xlsx(raw) if file.filename.lower().endswith(".xlsx") else json.loads(raw)
    res = await load_reference(member, pack, sample=False)
    if fictional():
        await db.config.update_one({"key": "replay_reference"}, {"$set": {"value.data_class": "fictional_test",
                                                                         "value.declaration_id": (await get_config("fictional_declaration"))["id"]}})
    return res


SHEETS = {"Approval": ["approved_by", "approved_at", "notes"], "Horses": ["id", "name", "aliases"], "Staff": ["whatsapp_name", "name", "role", "grants"],
          "Accounts": ["id", "name"], "Ownership": ["horse_id", "account_id", "share", "from", "to"],
          "ChargeRules": ["code", "unit_price", "vat_rate", "basis", "office_signed_off", "effective_from", "effective_to"]}


def _split(v) -> list:
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


def pack_from_xlsx(raw: bytes) -> dict:
    """Reference spreadsheet (one sheet per list, header row first) -> reference pack. Aliases and grants are comma-separated."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)

    def rows(name):
        if name not in wb.sheetnames:
            return []
        ws = wb[name]
        hdr = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
        return [{h: (v.isoformat()[:10] if hasattr(v, "isoformat") else (str(v).strip() if v not in (None, "") else None)) for h, v in zip(hdr, r) if h}
                for r in ws.iter_rows(min_row=2, values_only=True) if any(v not in (None, "") for v in r)]
    ap = (rows("Approval") or [{}])[0]
    return {**ap, "horses": [{**h, "aliases": _split(h.get("aliases"))} for h in rows("Horses")],
            "staff": [{**s, "grants": _split(s.get("grants"))} for s in rows("Staff")], "accounts": rows("Accounts"), "horse_owners": rows("Ownership"),
            "charge_rules": [{**r, "office_signed_off": str(r.get("office_signed_off") or "").lower() in ("yes", "y", "true", "1"), "status": "active", "version": 1}
                             for r in rows("ChargeRules")]}


@router.get("/reference/template")
async def api_reference_template(member: dict = Depends(admin)):
    """Spreadsheet template pre-filled with the FICTIONAL example rows (replace them with the yard's records)."""
    import openpyxl
    from fastapi.responses import Response
    ex = json.load(open(f"{SAMPLE_DIR}/reference_FICTIONAL.json"))
    src = {"Approval": [ex], "Horses": [{**h, "aliases": ", ".join(h["aliases"])} for h in ex["horses"]],
           "Staff": [{**s, "grants": ", ".join(s.get("grants") or [])} for s in ex["staff"]], "Accounts": ex["accounts"], "Ownership": ex["horse_owners"],
           "ChargeRules": [{**r, "office_signed_off": "yes" if r["office_signed_off"] else "no"} for r in ex["charge_rules"]]}
    wb = openpyxl.Workbook()
    info = wb.active
    info.title = "ReadMe"
    for line in ["YardApp historical replay — reference pack. Replace every FICTIONAL example row with the yard's records for the replayed period.",
                 "Horses: id = any unique code; aliases = nicknames used in WhatsApp, comma-separated.",
                 "Staff: whatsapp_name exactly as it appears in the exports; role = one of " + ", ".join(r for r in ROLES if r != "pending") + ".",
                 "Ownership: share as a fraction (0.5); from/to = dates the ownership applied (to blank = still owned).",
                 "ChargeRules: code (CLIP, CHIRO, FARR …), price excl. VAT, VAT rate as a fraction, office_signed_off yes/no.",
                 "Approval: the name of the person approving this data."]:
        info.append([line])
    for name, cols in SHEETS.items():
        ws = wb.create_sheet(name)
        ws.append(cols)
        for r in src[name]:
            ws.append([r.get(c) for c in cols])
    out = io.BytesIO()
    wb.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="yardapp_reference_template.xlsx"'})


@router.post("/reference/sample")
async def api_reference_sample(member: dict = Depends(admin)):
    use_replay()
    return await load_reference(member, json.load(open(f"{SAMPLE_DIR}/reference_FICTIONAL.json")), sample=True)


@router.post("/imports")
async def api_import(file: UploadFile = File(...), group: str = Form(...), dataset_class: str = Form("real"), dataset_review_ref: str = Form(""),
                     member: dict = Depends(admin)):
    """Uploaded exports are always treated as real data (checkpoint + real sign-in), including an independently reviewed
    anonymised dataset; for that class the reviewer's approval reference is recorded with the import."""
    use_replay()
    await gate_real(member, False)  # anything uploaded is treated as real data (fictional route: genuine admin + declaration)
    if fictional():
        dataset_class, dataset_review_ref = "fictional_test", (await get_config("fictional_declaration"))["review_ref"]
    elif dataset_class not in DATASET_CLASSES:
        raise HTTPException(422, f"dataset_class must be one of {', '.join(DATASET_CLASSES)}")
    if dataset_class == "anonymised_reviewed" and not dataset_review_ref.strip():
        raise HTTPException(422, "An anonymised dataset needs the independent review/approval reference")
    raw = await file.read()
    if len(raw) > 200 * 1024 * 1024:
        raise HTTPException(413, "Export too large — split it by date range")
    res = await import_export(member, file.filename, raw, group, sample=False)
    await db.replay_imports.update_one({"id": res["id"]}, {"$set": {"dataset_class": dataset_class, "dataset_review_ref": dataset_review_ref.strip() or None,
                                                                **({"declaration_id": (await get_config("fictional_declaration"))["id"]} if fictional() else {})}})
    return {**res, "dataset_class": dataset_class}


@router.post("/imports/sample")
async def api_import_sample(body: dict, member: dict = Depends(admin)):
    use_replay()
    name = os.path.basename(body.get("name") or "")
    if "FICTIONAL" not in name or not os.path.exists(f"{SAMPLE_DIR}/{name}"):
        raise HTTPException(404, "Unknown sample")
    return await import_export(member, name, open(f"{SAMPLE_DIR}/{name}", "rb").read(), body.get("group") or "", sample=True)


@router.post("/estimate")
async def api_estimate(body: dict, member: dict = Depends(admin)):
    use_replay()
    c = int(body.get("context_days") or 0)
    cstart = (datetime.fromisoformat(body["start"]) - timedelta(days=max(0, min(c, MAX_CONTEXT_DAYS)))).date().isoformat()
    return {**await estimate(cstart, body["end"], body.get("groups") or [], body.get("media") or {}), "context_start": cstart}


@router.post("/runs")
async def api_start(body: dict, member: dict = Depends(admin)):
    use_replay()
    start, end, stage = body["start"], body["end"], body.get("stage") or "day"
    days = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days + 1
    if stage not in STAGES or days < 1 or days > STAGES[stage]:
        raise HTTPException(422, f"A '{stage}' replay covers at most {STAGES.get(stage, 0)} day(s); this selection is {days}")
    cdays = int(body.get("context_days") or 0)
    if not 0 <= cdays <= MAX_CONTEXT_DAYS:
        raise HTTPException(422, f"The context period is 0 to {MAX_CONTEXT_DAYS} days before the evaluated period")
    cstart = (datetime.fromisoformat(start) - timedelta(days=cdays)).date().isoformat()
    if not (await reference_status())["approved"]:
        raise HTTPException(409, "Load an approved reference pack (horses, staff roles, ownership, charging rules) first")
    if await db.replay_runs.find_one({"status": {"$in": ["running", "paused"]}}):
        raise HTTPException(409, "Another replay run is in progress — finish or cancel it first")
    est = await estimate(cstart, end, body.get("groups") or [], body.get("media") or {})
    if not est["pending"]:
        raise HTTPException(409, "Nothing pending in that range (already replayed, or not imported)")
    await gate_real(member, est["sample_only"])
    if float(body.get("approved_cost_usd") or 0) < est["estimated_cost_usd"]:
        raise HTTPException(402, f"Approve at least ${est['estimated_cost_usd']} (the estimate) to start")
    clock = await get_config("replay_clock")
    first = await db.replay_items.find_one({**selection(cstart, end, body.get("groups") or []), "status": "pending"}, {"_id": 0, "occurred_at": 1}, sort=[("occurred_at", 1)])
    if clock and first["occurred_at"] < clock:
        raise HTTPException(409, f"The replay clock is already at {clock[:16]}; earlier periods would see later information. Reset the replay first.")
    run = {"id": uid(), "start": start, "end": end, "context_start": cstart, "context_days": cdays, "stage": stage, "groups": body.get("groups") or GROUPS, "media": {"photos": True, "voice": True, "documents": True, **(body.get("media") or {})},
           "estimate": est, "approved_cost_usd": float(body["approved_cost_usd"]), "approved_by": member["user_id"], "status": "running", "done": 0, "failed": 0,
           "spent_usd": 0.0, "reserved_usd": 0.0, "worker": None, "lease_until": None,
           "created_at": real_now_iso(), "sample_only": est["sample_only"], "data_class": "fictional_test" if fictional() else ("fictional_sample" if est["sample_only"] else "real"),
           "routing": await get_config("ai_routing", "advanced_only")}
    try:  # one active run at a time, enforced by the database (two simultaneous starts can't both succeed)
        lk = await db.replay_locks.find_one({"_id": "active"})
        if lk and not await db.replay_runs.find_one({"id": lk.get("run_id"), "status": {"$in": ["running", "paused"]}}):
            await db.replay_locks.delete_one({"_id": "active", "run_id": lk.get("run_id")})  # stale lock of a finished run
        await db.replay_locks.insert_one({"_id": "active", "run_id": run["id"], "at": real_now_iso()})
    except DuplicateKeyError:
        raise HTTPException(409, "Another replay run is in progress — finish or cancel it first")
    await db.replay_runs.insert_one({**run})
    await audit(member["user_id"], "replay.start", "replay_run", run["id"], {"start": start, "end": end, "approved_cost_usd": run["approved_cost_usd"]})
    start_task(run["id"])
    return clean(run)


@router.get("/runs/{rid}")
async def api_run(rid: str, member: dict = Depends(admin)):
    use_replay()
    run = await db.replay_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        raise HTTPException(404, "Not found")
    cost = {"estimated_usd": (run.get("estimate") or {}).get("estimated_cost_usd"), "approved_usd": run.get("approved_cost_usd"),
            "calculated_spent_usd": round(run.get("spent_usd") or 0, 4), "reserved_in_flight_usd": round(run.get("reserved_usd") or 0, 4), "billed_usd": None,
            "note": "Calculated = provider-reported tokens (or estimates) x configured list prices. Billed cost is not available from the provider; "
                    "the budget is checked before every request, but this is an application-level control, not a provider-enforced billing limit."}
    return {**run, "cost": cost, "results": await results(run)}


@router.post("/runs/{rid}/{action}")
async def api_run_action(rid: str, action: str, body: dict | None = None, member: dict = Depends(admin)):
    use_replay()
    run = await db.replay_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        raise HTTPException(404, "Not found")
    if action == "pause" and run["status"] == "running":
        await db.replay_runs.update_one({"id": rid}, {"$set": {"status": "paused"}})
    elif action in ("resume", "retry-failed") and run["status"] in ("paused", "completed", "running"):
        await gate_real(member, run.get("sample_only", False))  # real data: checkpoint revalidated before any further processing
        more = float((body or {}).get("approved_cost_usd") or run["approved_cost_usd"])
        if (run.get("spent_usd") or 0) >= more:
            raise HTTPException(402, f"${round(run.get('spent_usd') or 0, 2)} already spent; approve a higher total to continue")
        # the failed message is retried FIRST, at its original simulated time; nothing after it has been processed
        failed = await find_all("replay_items", {"run_id": rid, "status": "failed"}, proj={"_id": 0, "id": 1})
        await db.replay_items.update_many({"id": {"$in": [f["id"] for f in failed]}}, {"$set": {"status": "pending"}, "$unset": {"error": ""}})
        await db.replay_runs.update_one({"id": rid}, {"$set": {"status": "running", "approved_cost_usd": more}, "$inc": {"failed": -len(failed)},
                                                    "$unset": {"paused_reason": "", "paused_on": ""}})
        await db.replay_locks.update_one({"_id": "active"}, {"$setOnInsert": {"run_id": rid, "at": real_now_iso()}}, upsert=True)
        start_task(rid)
    elif action == "cancel":
        await db.replay_runs.update_one({"id": rid}, {"$set": {"status": "cancelled"}})
        await db.replay_locks.delete_one({"_id": "active", "run_id": rid})
    else:
        raise HTTPException(409, f"Cannot {action} a {run['status']} run")
    await audit(member["user_id"], f"replay.{action}", "replay_run", rid)
    return {"ok": True}


REPLAY_DERIVED = ("messages", "proposals", "plans", "events", "charge_candidates", "service_requests", "measurements", "observations",
                  "treatment_instructions", "administrations", "operations", "invoices", "invoice_lines", "attachments", "memberships",
                  "message_identity", "ai_usage", "processing_jobs", "outbox", "write_journal")


@router.post("/reset")
async def api_reset(body: dict, member: dict = Depends(admin)):
    """User-triggered, replay database only: removes replayed records and returns every imported item to pending.
    Imports, stored files and the approved reference pack are kept, so the same period can be replayed reproducibly."""
    use_replay()
    if body.get("confirm") != "RESET REPLAY":
        raise HTTPException(422, "Type RESET REPLAY to confirm")
    if db.name not in (ENVS["replay"], ENVS["autotest"], ENVS["fictional"]):  # isolated history databases only, never demo/production
        raise HTTPException(500, "Refused: not an isolated replay or fictional test database")
    n = {c: (await db[c].delete_many({})).deleted_count for c in REPLAY_DERIVED}
    await db.users.delete_many({"roster": False})
    await db.replay_items.update_many({}, {"$set": {"status": "pending"}, "$unset": {"run_id": "", "message_id": "", "error": "", "processed_at": ""}})
    await db.replay_runs.update_many({"status": {"$in": ["running", "paused"]}}, {"$set": {"status": "cancelled"}})
    await db.replay_locks.delete_many({})
    await db.config.delete_one({"key": "replay_clock"})
    await audit(member["user_id"], "replay.reset", "replay", db.name, n)
    return {"removed": n}


REVIEW_COLS = ["data_class", "source_message_id", "position", "phase", "occurred_local", "group", "author", "author_role", "message", "processing_status",
               "skipped_or_failed_reason", "attachments", "captured_items", "horses", "operations", "potential_charges", "open_questions", "ai_calls",
               "ai_calculated_cost_usd", "reviewer_correct (Y/N/partly)", "reviewer_missed_items", "reviewer_incorrect_items", "reviewer_duplicates",
               "reviewer_incorrect_status", "reviewer_incorrect_horse", "reviewer_unnecessary_question", "reviewer_notes"]


def _skip_reason(it: dict, m: dict, p: dict | None) -> str | None:
    if it["group"] == "Knockeen Accidents":
        return "confidential group: never sent to AI (by design)"
    if it.get("deleted"):
        return "deleted in the WhatsApp export"
    if m.get("ai_skipped"):
        return f"not interpreted: {m['ai_skipped']}"
    if not (m.get("text") or m.get("transcript")) and not m.get("attachment_ids"):
        return "no text or readable attachment"
    if p is None and m:
        return "no interpretation recorded"
    return None


async def export_records(run: dict) -> list:
    """Structured assessment records: EVERY selected source message of the run (context and evaluated), in original order,
    including skipped, failed and unprocessed ones. Contains what YardApp produced only; no expected answers are involved."""
    q = selection(run.get("context_start") or run["start"], run["end"], run["groups"])
    items = await find_all("replay_items", q, sort=[("occurred_at", 1), ("group", 1), ("line", 1)], limit=None, proj={"_id": 0})
    users = {u["user_id"]: u for u in await find_all("users", {}, limit=None, proj={"_id": 0, "user_id": 1, "role": 1, "whatsapp_name": 1})}
    by_wa = {u.get("whatsapp_name"): u for u in users.values()}
    hs = {h["id"]: h["name"] for h in await find_all("horses", {}, limit=None, proj={"_id": 0, "id": 1, "name": 1})}
    out = []
    for pos, it in enumerate(items, 1):
        mine = it.get("run_id") == run["id"]
        m = (await db.messages.find_one({"id": it.get("message_id")}, {"_id": 0}) if mine and it.get("message_id") else None) or \
            (await db.messages.find_one({"replay_key": it["key"]}, {"_id": 0}) if mine else None) or {}
        mid = m.get("id")
        atts = await find_all("attachments", {"message_id": mid}, proj={"_id": 0, "filename": 1, "kind": 1, "processing_note": 1}) if mid else []
        p = await db.proposals.find_one({"message_id": mid}, {"_id": 0}) if mid else None
        ops = await find_all("operations", {"evidence.message_id": mid}, proj={"_id": 0, "id": 1, "title": 1, "state": 1, "horse_ids": 1, "channel_ids": 1, "group": 1}) if mid else []
        chg = await find_all("charge_candidates", {"source.message_id": mid}, proj={"_id": 0, "id": 1, "description": 1, "amount": 1, "account_id": 1, "status": 1,
                                                                               "horse_id": 1, "service_date": 1, "dup_status": 1}) if mid else []
        use = await find_all("ai_usage", {"message_id": mid}, limit=None, proj={"_id": 0, "kind": 1, "model": 1, "tier": 1, "escalation": 1, "routing": 1, "ok": 1,
                                                                               "cache_hit": 1, "actual_input_tokens": 1, "actual_output_tokens": 1, "calc_cost_usd": 1,
                                                                               "audio_seconds": 1, "error": 1}) if mid else []
        att_rows = [{"filename": a.get("filename"), "kind": a.get("kind"), "status": "missing", "note": a.get("missing")} for a in it["attachments"] if a.get("missing")]
        att_rows += [{"filename": a.get("filename"), "kind": a.get("kind"), "status": "not interpreted" if a.get("processing_note") else "interpreted",
                      "note": a.get("processing_note")} for a in atts]
        if not mid:
            att_rows += [{"filename": a.get("filename"), "kind": a.get("kind"), "status": "not yet processed"} for a in it["attachments"] if not a.get("missing")]
        status = it["status"] if mine else "not processed in this run"
        conf = it["group"] == CONFIDENTIAL
        if conf:  # confidential content never leaves YardApp in an assessment export
            it = {**it, "text": ""}
            m = {**m, "transcript": None}
            att_rows = [{"kind": a.get("kind"), "status": a["status"], "filename": None} for a in att_rows]
        out.append({
            "source_message_id": it["key"], "replay_item_id": it["id"], "position": pos, "line_in_export": it.get("line"),
            "phase": "context" if it["local_date"] < run["start"] else "evaluated", "group": it["group"], "author": it["who"],
            "author_role": (by_wa.get(it["who"]) or {}).get("role", "unverified (not on the approved roster)"),
            "occurred_at": it["occurred_at"], "occurred_local": datetime.fromisoformat(it["occurred_at"]).astimezone(TZ).strftime("%Y-%m-%d %H:%M"),
            "reported_at": it["occurred_at"], "processed_at": it.get("processed_at"), "time_flags": it.get("time_flags") or [],
            "text": it.get("text") or "", "transcript": m.get("transcript"), "processing_status": status,
            "skipped_reason": _skip_reason(it, m, p) if status == "done" else None, "error": it.get("error"), "failures": it.get("failures") or [],
            "attachments": att_rows,
            "extracted_items": [{"idx": i.get("idx"), "type": i.get("type"), "status": i.get("status"), "summary": i.get("summary") or i.get("title"),
                                 "horses": [{"mention": h.get("mention"), "name": h.get("name"), "horse_id": h.get("horse_id"), "resolution": h.get("status")} for h in i.get("horses") or []],
                                 "confidence": i.get("confidence"), "questions": i.get("questions") or [], "flags": i.get("flags") or [],
                                 "linked_activity_id": i.get("activity_id") or i.get("task_id"), "answer_only": i.get("answer_only")} for i in (p or {}).get("items") or []],
            "interpretation": {"classification": (p or {}).get("classification"), "ai_tiers": (p or {}).get("ai_tiers"), "status": (p or {}).get("status")},
            "operations": [{"id": o["id"], "title": o.get("title"), "state": o.get("state"), "category_group": o.get("group"),
                            "horses": [hs.get(h, h) for h in o.get("horse_ids") or []], "groups_count": len(o.get("channel_ids") or [])} for o in ops],
            "potential_charges": [{**c, "horse": hs.get(c.get("horse_id")), "amount": c.get("amount") or "unknown"} for c in chg],
            "clarifications": [{"idx": i.get("idx"), "questions": i.get("questions") or [], "summary": i.get("summary") or i.get("title")}
                               for i in (p or {}).get("items") or [] if i.get("status") == "needs_clarification"],
            "ai_usage": use, "ai_calls": sum(1 for u in use if not u.get("cache_hit")),
            "ai_calculated_cost_usd": round(sum(u.get("calc_cost_usd") or 0 for u in use), 6)})
    return out


def _flat(r: dict) -> dict:
    return {"data_class": "FICTIONAL TEST DATA" if fictional() else "", "source_message_id": r["source_message_id"], "position": r["position"], "phase": r["phase"], "occurred_local": r["occurred_local"], "group": r["group"],
            "author": r["author"], "author_role": r["author_role"],
            "message": r["text"] + (f"\n[voice transcript] {r['transcript']}" if r.get("transcript") else ""), "processing_status": r["processing_status"],
            "skipped_or_failed_reason": r.get("error") or r.get("skipped_reason") or "",
            "attachments": "; ".join(f"{a['kind']} {a.get('filename') or ''} [{a['status']}]" + (f" {a['note']}" if a.get("note") else "") for a in r["attachments"]),
            "captured_items": "\n".join(f"#{i['idx']} {i['type']} [{i['status']}]: {i['summary'] or ''}" for i in r["extracted_items"]),
            "horses": "\n".join(f"#{i['idx']}: " + ", ".join(f"{h['mention']} -> {h['name'] or '?'} ({h['resolution']})" for h in i["horses"]) for i in r["extracted_items"] if i["horses"]),
            "operations": "\n".join(f"{o['title']} [{o['state']}] {', '.join(o['horses'])}" + (" (several groups)" if o["groups_count"] > 1 else "") for o in r["operations"]),
            "potential_charges": "\n".join(f"{c.get('description')} {c['amount']} {c.get('horse') or ''} [{c.get('status')}]" for c in r["potential_charges"]),
            "open_questions": "\n".join("; ".join(c["questions"]) or (c["summary"] or "") for c in r["clarifications"]),
            "ai_calls": r["ai_calls"], "ai_calculated_cost_usd": r["ai_calculated_cost_usd"], **{c: "" for c in REVIEW_COLS if c.startswith("reviewer")}}


async def export_rows(run: dict) -> list:
    return [_flat(r) for r in await export_records(run)]


@router.get("/runs/{rid}/export")
async def api_export(rid: str, format: str = "csv", member: dict = Depends(admin)):
    """Review workbook for an independent assessor: one row per replayed message, context rows marked, blank reviewer columns."""
    import csv
    from fastapi.responses import Response
    run = await db.replay_runs.find_one({"id": rid}, {"_id": 0})
    if not run:
        raise HTTPException(404, "Not found")
    rows = await export_rows(run)
    await audit(member["user_id"], "replay.export", "replay_run", rid, {"rows": len(rows), "format": format})
    name = f"{'FICTIONAL_TEST_' if fictional() else ''}yardapp_replay_{run['start']}_{rid[:8]}"
    if format == "json":
        body = json.dumps({"schema": "yardapp-replay-assessment-v2", "data_class": run.get("data_class"), **({"label": FICTIONAL_LABEL} if fictional() else {}),
                           "run": clean(run), "results": await results(run), "records": await export_records(run),
                           "note": "Every selected source message in original order. YardApp output only; no expected answers were given to the AI."},
                          indent=1, default=str)
        return Response(body, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"', "Cache-Control": "no-store"})
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=REVIEW_COLS)
    w.writeheader()
    w.writerows(rows)
    return Response("\ufeff" + out.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"', "Cache-Control": "no-store"})


@router.post("/purge")
async def api_purge(body: dict, member: dict = Depends(admin)):
    """User-triggered deletion of ALL historical data from the replay database (imports, reference pack, results).
    Stored files can't be physically deleted from object storage (the platform refuses deletion); their paths are recorded
    here so they can be removed on request, and nothing in the app can reach them once their records are gone."""
    if body.get("confirm") != "DELETE HISTORICAL DATA":
        raise HTTPException(422, "Type DELETE HISTORICAL DATA to confirm")
    if db.name not in (ENVS["replay"], ENVS["autotest"], ENVS["fictional"]):  # isolated history databases only, never demo/production
        raise HTTPException(500, "Refused: not an isolated replay or fictional test database")
    if await db.replay_runs.find_one({"status": {"$in": ["running", "paused"]}}):
        raise HTTPException(409, "Cancel the running replay first")
    paths = sorted({f["path"] for f in await find_all("replay_files", {}, limit=500000, proj={"_id": 0, "path": 1})} |
                   {a["path"] for a in await find_all("attachments", {}, limit=500000, proj={"_id": 0, "path": 1}) if a.get("path")})
    n = {c: (await db[c].delete_many({})).deleted_count for c in await db.list_collection_names()}  # every collection incl. AI cache
    from pymongo import MongoClient
    main = MongoClient(os.environ["MONGO_URL"])[ENVS["autotest" if CURRENT_ENV.get() == "autotest" else "main"]]
    rec = {"id": uid(), "at": real_now_iso(), "by": member["user_id"], "removed": n, "orphaned_storage_paths": paths,
           "note": "object storage refuses deletion; these files are unreachable from the app and must be removed by the platform on request"}
    main.replay_purges.insert_one({**rec})
    main.audit.insert_one({"id": uid(), "at": real_now_iso(), "actor_id": member["user_id"], "action": "replay.purge", "entity": "replay", "entity_id": ENVS["replay"],
                           "data": {"records": sum(n.values()), "orphaned_files": len(paths)}})
    return {"removed": n, "orphaned_storage_files": len(paths), "purge_id": rec["id"]}
