import os
import hmac
import time
import hashlib
import asyncio
import mimetypes
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import Response
from storage import put_bytes, get_bytes
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from core import (db, uid, now_iso, find_all, active_member, has_perm, base_doc, audit, users_by_id, clean, sha256, log, get_config)

router = APIRouter(prefix="/api")
ALLOWED = {"image/jpeg", "image/png", "image/webp", "image/heic", "application/pdf", "audio/webm", "audio/mp4", "audio/mpeg", "audio/ogg",
           "audio/wav", "video/mp4", "video/quicktime", "video/webm", "text/csv", "application/vnd.ms-excel",
           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "text/plain",
           "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
MAGIC = {"application/pdf": [b"%PDF"], "image/png": [b"\x89PNG"], "image/jpeg": [b"\xff\xd8\xff"]}
MAX_BYTES = 25 * 1024 * 1024
SIGN_TTL = 300


async def membership(member, channel_id):
    m = await db.memberships.find_one({"channel_id": channel_id, "user_id": member["user_id"]}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Chat not found")
    return m


def sign(att_id: str, exp: int) -> str:
    return hmac.new(os.environ["FILE_SIGNING_SECRET"].encode(), f"{att_id}:{exp}".encode(), hashlib.sha256).hexdigest()


async def can_access_attachment(member, att) -> bool:
    if att.get("scope") == "invoice":
        return has_perm(member, "accounts.view")
    if att.get("scope") == "incident":
        return has_perm(member, "incidents.manage") or att["uploader_id"] == member["user_id"]
    if att.get("channel_id"):
        return bool(await db.memberships.find_one({"channel_id": att["channel_id"], "user_id": member["user_id"]}))
    return att["uploader_id"] == member["user_id"]


async def save_upload(member, file: UploadFile, scope: str, channel_id: str | None = None) -> dict:
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "File too large (25 MB max)")
    mime = (file.content_type or mimetypes.guess_type(file.filename or "")[0] or "").split(";")[0]
    if mime not in ALLOWED:
        raise HTTPException(415, f"File type {mime or 'unknown'} not allowed")
    if mime in MAGIC and not any(raw.startswith(m) for m in MAGIC[mime]):
        raise HTTPException(415, "File content does not match its type")
    h = sha256(raw)
    dup = await db.attachments.find_one({"hash": h, "scope": scope, "channel_id": channel_id}, {"_id": 0, "path": 0})
    if dup:
        return {**dup, "duplicate": True}
    aid = uid()
    path = await put_bytes(f"{scope}/{aid}", raw, mime)
    att = {"id": aid, "filename": file.filename, "mime": mime, "size": len(raw), "hash": h, "path": path, "scope": scope,
           "channel_id": channel_id, "uploader_id": member["user_id"], "uploader_name": member.get("name"), "created_at": now_iso(), "horse_ids": []}
    await db.attachments.insert_one(att)
    att.pop("path")
    return clean(att)


class ChannelIn(BaseModel):
    name: str = ""
    type: str = "group"
    member_ids: list[str]


class MsgIn(BaseModel):
    text: str = ""
    client_id: str
    reply_to: Optional[str] = None
    attachment_ids: list[str] = []
    kind: str = "text"
    analyse: bool = True
    client_created_at: Optional[str] = None


def entered_at(client_at: str | None, server_at: str) -> str:
    """When the person actually entered it on the phone (kept while offline); only trusted if it is in the past 30 days."""
    from datetime import datetime, timedelta, timezone
    try:
        t = datetime.fromisoformat((client_at or "").replace("Z", "+00:00"))
        s = datetime.fromisoformat(server_at)
        if t.tzinfo and s - timedelta(days=30) < t <= s + timedelta(minutes=2):
            return min(t, s).astimezone(timezone.utc).isoformat()
    except ValueError:
        pass
    return server_at


@router.get("/channels")
async def channels(member: dict = Depends(active_member)):
    # the app polls this every few seconds while it is on screen: that is how we know not to also push a lock-screen notification
    await db.presence.update_one({"user_id": member["user_id"]}, {"$set": {"user_id": member["user_id"], "at": now_iso()}}, upsert=True)
    ms = await find_all("memberships", {"user_id": member["user_id"]})
    chans = {c["id"]: c for c in await find_all("channels", {"id": {"$in": [m["channel_id"] for m in ms]}})}
    out = []
    for m in ms:
        c = chans.get(m["channel_id"])
        if not c:
            continue
        last = await db.messages.find_one({"channel_id": c["id"], "deleted": {"$ne": True}, "hidden_for": {"$ne": member["user_id"]}}, {"_id": 0}, sort=[("created_at", -1)])
        unread = await db.messages.count_documents({"channel_id": c["id"], "author_id": {"$ne": member["user_id"]},
                                                    "created_at": {"$gt": m.get("last_read_at") or ""}})
        name = c["name"]
        if c["type"] == "direct":
            others = [x["user_id"] for x in await find_all("memberships", {"channel_id": c["id"]}) if x["user_id"] != member["user_id"]]
            name = (await users_by_id(others)).get(others[0], {}).get("name", "Direct message") if others else "Notes to self"
        author = (last.get("author_name") or (await users_by_id([last["author_id"]])).get(last["author_id"], {}).get("name")) if last else None
        out.append({**c, "name": name, "pinned": m.get("pinned"), "archived": m.get("archived"), "favorite": m.get("favorite"), "muted": m.get("muted"),
                    "unread": unread, "last_message": {"text": last.get("text") or f"[{last['kind']}]", "author": author, "author_id": last["author_id"], "id": last["id"],
                                                       "created_at": last["created_at"], "kind": last["kind"]} if last else None})
    out = sorted(out, key=lambda c: c["last_message"]["created_at"] if c["last_message"] else "", reverse=True)
    out = sorted(out, key=lambda c: not c["pinned"])
    return out


@router.post("/channels")
async def create_channel(body: ChannelIn, member: dict = Depends(active_member)):
    ids = sorted(set(body.member_ids + [member["user_id"]]))
    if body.type == "direct":
        if len(ids) != 2:
            raise HTTPException(400, "Direct messages have exactly two people")
        key = ":".join(ids)
        ex = await db.channels.find_one({"dm_key": key}, {"_id": 0})
        if ex:
            return ex
        c = base_doc(member["user_id"], name="", type="direct", dm_key=key, photo=None)
    else:
        if not body.name.strip():
            raise HTTPException(400, "Group name required")
        c = base_doc(member["user_id"], name=body.name.strip(), type="group", photo=None, confidential=False)
    await db.channels.insert_one(c)
    for u in ids:
        await db.memberships.insert_one({"id": uid(), "channel_id": c["id"], "user_id": u, "pinned": False, "archived": False, "favorite": False,
                                         "last_read_at": None, "role": "admin" if u == member["user_id"] else "member"})
    await audit(member["user_id"], "channel.create", "channel", c["id"])
    return clean(c)


@router.get("/channels/{cid}")
async def channel_info(cid: str, member: dict = Depends(active_member)):
    await membership(member, cid)
    c = await db.channels.find_one({"id": cid}, {"_id": 0})
    ms = await find_all("memberships", {"channel_id": cid})
    us = await users_by_id([m["user_id"] for m in ms])
    c["members"] = [{"user_id": m["user_id"], "name": us.get(m["user_id"], {}).get("name"), "role": us.get(m["user_id"], {}).get("role")} for m in ms]
    pins = await find_all("messages", {"id": {"$in": c.get("pinned_message_ids") or []}, "deleted": {"$ne": True}}, proj={"_id": 0, "id": 1, "text": 1, "kind": 1, "author_id": 1, "author_name": 1})
    order = {p: i for i, p in enumerate(c.get("pinned_message_ids") or [])}
    c["pinned"] = sorted([{**p, "author_name": p.get("author_name") or us.get(p["author_id"], {}).get("name")} for p in pins], key=lambda p: order.get(p["id"], 9))
    return c


@router.post("/presence")
async def presence(body: dict, member: dict = Depends(active_member)):
    """App left the screen: lock-screen notifications resume straight away."""
    await db.presence.update_one({"user_id": member["user_id"]}, {"$set": {"user_id": member["user_id"], "at": now_iso() if body.get("active") else ""}}, upsert=True)
    return {"ok": True}


@router.post("/channels/{cid}/flags")
async def flags(cid: str, body: dict, member: dict = Depends(active_member)):
    await membership(member, cid)
    ch = {k: bool(v) for k, v in body.items() if k in ("pinned", "archived", "favorite", "muted")}
    await db.memberships.update_one({"channel_id": cid, "user_id": member["user_id"]}, {"$set": ch})
    return ch


@router.post("/channels/{cid}/read")
async def mark_read(cid: str, member: dict = Depends(active_member)):
    await membership(member, cid)
    await db.memberships.update_one({"channel_id": cid, "user_id": member["user_id"]}, {"$set": {"last_read_at": now_iso()}})
    return {"ok": True}


@router.get("/channels/{cid}/wait")
async def wait_for_message(cid: str, after: str, member: dict = Depends(active_member)):
    """Held open until a newer message lands in this chat (or 25 s pass), so an open chat shows it within a fraction of a second."""
    import asyncio
    await membership(member, cid)
    for _ in range(100):
        if await db.messages.find_one({"channel_id": cid, "created_at": {"$gt": after}}, {"_id": 0, "id": 1}):
            return {"new": True}
        await asyncio.sleep(0.25)
    return {"new": False}



@router.get("/channels/{cid}/messages")
async def messages(cid: str, before: str = "", limit: int = 60, member: dict = Depends(active_member)):
    await membership(member, cid)
    q = {"channel_id": cid, "hidden_for": {"$ne": member["user_id"]}}
    if before:
        q["created_at"] = {"$lt": before}
    rows = await find_all("messages", q, sort=[("created_at", -1)], limit=min(limit, 200))
    rows.reverse()
    ms = await find_all("memberships", {"channel_id": cid})
    us = await users_by_id({r["author_id"] for r in rows} | {m["user_id"] for m in ms})
    att_ids = [a for r in rows for a in r.get("attachment_ids", [])]
    atts = {a["id"]: a for a in await find_all("attachments", {"id": {"$in": att_ids}}, proj={"_id": 0, "path": 0})}
    props = {p["message_id"]: p for p in await find_all("proposals", {"message_id": {"$in": [r["id"] for r in rows]}})}
    mine = next((m for m in ms if m["user_id"] == member["user_id"]), {})
    last_read = mine.get("last_read_at") or ""
    divider = next((r["id"] for r in rows if r["author_id"] != member["user_id"] and r["created_at"] > last_read), None) if last_read else None
    for r in rows:
        r["unread_divider"] = r["id"] == divider
        r["starred"] = member["user_id"] in (r.pop("starred_by", None) or [])
        r.pop("hidden_for", None)
        r.pop("edit_history", None)
        r.pop("st_claim", None)
        p = r.pop("structured_pending", None)
        if p and not r.get("structured"):  # horse records still being written: show the same card it will have once saved
            from structured import TYPES
            r["structured"] = {"type": p["type"], "label": TYPES[p["type"]]["label"], "entries": [
                {"id": f"{r['id']}:{i}", "horse_id": e["horse_id"], "horse_name": e["horse_name"], "values": e["values"], "status": "saving"} for i, e in enumerate(p["entries"])]}
        r["author_name"] = r.get("author_name") or us.get(r["author_id"], {}).get("name", "YardApp")  # the name as it was when sent
        r["attachments"] = [atts[a] for a in r.get("attachment_ids", []) if a in atts]
        r["read_by"] = sum(1 for m in ms if m["user_id"] != r["author_id"] and (m.get("last_read_at") or "") >= r["created_at"])
        r["member_count"] = len(ms) - 1
        r["proposal"] = props.get(r["id"])
        if r.get("reply_to"):
            p = await db.messages.find_one({"id": r["reply_to"], "channel_id": cid}, {"_id": 0, "text": 1, "author_id": 1, "author_name": 1, "deleted": 1, "kind": 1})  # only a message in this chat
            if p:
                r["reply_preview"] = {"id": r["reply_to"], "text": "This message was deleted" if p.get("deleted") else (p.get("text") or f"[{p.get('kind')}]")[:120],
                                      "author": p.get("author_name") or (await users_by_id([p["author_id"]])).get(p["author_id"], {}).get("name")}
    await db.memberships.update_one({"channel_id": cid, "user_id": member["user_id"]}, {"$set": {"last_read_at": now_iso()}})
    return rows


async def post_message(member, cid, body: MsgIn, transcript: str | None = None, extra: dict | None = None):
    await membership(member, cid)
    ex = await db.messages.find_one({"client_id": body.client_id, "author_id": member["user_id"]}, {"_id": 0})
    if ex:
        return {**ex, "duplicate": True}
    users = await find_all("users", {}, proj={"_id": 0, "user_id": 1, "name": 1})
    mentions = [u["user_id"] for u in users if u.get("name") and f"@{u['name'].split()[0].lower()}" in (body.text or "").lower()]
    # only files uploaded to THIS group can be attached (a file id from another group is ignored, never re-linked)
    allowed = {a["id"] for a in await find_all("attachments", {"id": {"$in": body.attachment_ids or []}, "channel_id": cid}, proj={"_id": 0, "id": 1})}
    body.attachment_ids = [a for a in dict.fromkeys(body.attachment_ids or []) if a in allowed]  # keeps the order the user picked
    msg = {"id": uid(), "channel_id": cid, "author_id": member["user_id"], "author_name": member.get("name"), "text": body.text, "kind": body.kind, "client_id": body.client_id,
           "reply_to": body.reply_to, "attachment_ids": body.attachment_ids, "mentions": mentions, "reactions": {}, "acks": [],
           "transcript": transcript, "transcript_edited": False, "created_at": now_iso(), "server_received_at": now_iso(), "yard_id": "knockeen",
           "push_pending": True, **({"analyse": False} if not body.analyse else {}), **(extra or {})}  # not-for-AI is set before the message exists, so recovery never queues it
    msg["entered_at"] = entered_at(body.client_created_at, msg["created_at"])
    # reporting authority at posting time, kept apart from the message so it is never sent to readers
    await db.message_identity.update_one({"message_id": msg["id"]}, {"$setOnInsert": {"message_id": msg["id"], "at": msg["created_at"],
                                         "snapshot": {k: v for k, v in member.items() if k != "_id"}}}, upsert=True)
    try:
        await db.messages.insert_one(msg)
    except DuplicateKeyError:
        return {**clean(await db.messages.find_one({"client_id": body.client_id, "author_id": member["user_id"]}, {"_id": 0})), "duplicate": True}
    await db.attachments.update_many({"id": {"$in": body.attachment_ids}, "channel_id": cid}, {"$set": {"message_id": msg["id"]}})
    await db.memberships.update_one({"channel_id": cid, "user_id": member["user_id"]}, {"$set": {"last_read_at": now_iso()}})
    from messages_ext import _spawn
    from notify import message_push
    _spawn(message_push(clean(msg), member, cid))  # WhatsApp-style: everyone else in the chat gets a notification
    if body.analyse and (body.text or transcript or body.attachment_ids):
        from jobs import enqueue
        await enqueue(clean(msg), member)
    else:
        await db.messages.update_one({"id": msg["id"]}, {"$set": {"analyse": False}})
    if body.text and "http" in body.text and body.kind != "structured":
        from messages_ext import link_preview, _spawn
        _spawn(link_preview(msg["id"], body.text))
    return clean(msg)


@router.post("/channels/{cid}/messages")
async def api_post(cid: str, body: MsgIn, member: dict = Depends(active_member)):
    return await post_message(member, cid, body)


@router.post("/messages/{mid}/react")
async def react(mid: str, body: dict, member: dict = Depends(active_member)):
    m = await db.messages.find_one({"id": mid}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Not found")
    await membership(member, m["channel_id"])
    if m.get("deleted"):
        raise HTTPException(400, "Deleted messages cannot be reacted to")
    e = (body.get("emoji") or "👍")[:8]
    users = m.get("reactions", {}).get(e, [])
    if member["user_id"] in users:
        await db.messages.update_one({"id": mid}, {"$pull": {f"reactions.{e}": member["user_id"]}})
    else:  # one reaction per person, like WhatsApp: a new emoji replaces the old one
        pulls = {f"reactions.{k}": member["user_id"] for k in (m.get("reactions") or {}) if k != e}
        if pulls:
            await db.messages.update_one({"id": mid}, {"$pull": pulls})
        await db.messages.update_one({"id": mid}, {"$addToSet": {f"reactions.{e}": member["user_id"]}})
    return {"ok": True}


@router.post("/messages/{mid}/ack")
async def ack(mid: str, member: dict = Depends(active_member)):
    m = await db.messages.find_one({"id": mid}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Not found")
    await membership(member, m["channel_id"])
    await db.messages.update_one({"id": mid}, {"$addToSet": {"acks": {"user_id": member["user_id"], "name": member["name"], "at": now_iso()}}})
    return {"ok": True}


@router.patch("/messages/{mid}/transcript")
async def edit_transcript(mid: str, body: dict, member: dict = Depends(active_member)):
    m = await db.messages.find_one({"id": mid, "author_id": member["user_id"]}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Not found")
    await db.messages.update_one({"id": mid}, {"$set": {"transcript": body.get("transcript", ""), "transcript_edited": True, "updated_at": now_iso(),  # re-read by intelligence
                                                         "original_transcript": m.get("original_transcript") or m.get("transcript")}})
    if body.get("reanalyse"):
        from jobs import enqueue
        await enqueue({**m, "transcript": body.get("transcript", "")}, member, force=True, reason="transcript_edited")
    return {"ok": True}


@router.post("/attachments")
async def upload(file: UploadFile = File(...), channel_id: str = Form(""), scope: str = Form("channel"), member: dict = Depends(active_member)):
    if scope not in ("channel", "incident", "personal"):
        raise HTTPException(400, "Invalid scope")
    if channel_id:
        await membership(member, channel_id)
    return await save_upload(member, file, scope, channel_id or None)


_bg_tasks: set = set()


async def _transcribe_voice(mid: str, att_id: str):
    transcript, status = None, "failed"
    m0 = await db.messages.find_one({"id": mid}, {"_id": 0, "channel_id": 1})
    ch = await db.channels.find_one({"id": (m0 or {}).get("channel_id")}, {"_id": 0, "confidential": 1, "restricted": 1})
    if not ch or ch.get("confidential") or ch.get("restricted"):  # confidential chats never go to any AI provider, transcription included
        await db.messages.update_one({"id": mid}, {"$set": {"transcript_status": "not_sent_confidential"}})
        return
    if not (await get_config("ai_processing", {"enabled": False})).get("enabled"):  # paid AI stays off until approved
        await db.messages.update_one({"id": mid}, {"$set": {"transcript_status": "ai_off"}})
        return
    try:
        from emergentintegrations.llm.openai import OpenAISpeechToText
        stt = OpenAISpeechToText(api_key=__import__("ai").llm_key("openai"))
        import io
        att_doc = await db.attachments.find_one({"id": att_id})
        f = io.BytesIO(await get_bytes(att_doc["path"]))
        f.name = att_doc["filename"] or "voice.webm"
        r = await stt.transcribe(file=f, model="whisper-1", response_format="json", language="en",
                                 prompt="Irish racing yard: horse names, trot, gallop, clipping, farrier, bute, temperatures.")
        transcript, status = r.text, "done"
        await db.ai_usage.insert_one({"id": uid(), "at": now_iso(), "kind": "transcription", "ok": True})
    except Exception as e:
        log.error("transcription failed: %s", e)
        await db.ai_usage.insert_one({"id": uid(), "at": now_iso(), "kind": "transcription", "ok": False, "error": str(e)[:200]})
    await db.messages.update_one({"id": mid, "transcript_edited": {"$ne": True}},
                                 {"$set": {"transcription_status": status, "transcript": transcript, "original_transcript": transcript}})


@router.post("/channels/{cid}/voice")
async def voice(cid: str, file: UploadFile = File(...), client_id: str = Form(...), client_created_at: str = Form(""), member: dict = Depends(active_member)):
    await membership(member, cid)
    ex = await db.messages.find_one({"client_id": client_id, "author_id": member["user_id"]}, {"_id": 0})
    if ex:
        return {**ex, "duplicate": True}
    att = await save_upload(member, file, "channel", cid)
    # the voice note lands in the chat at once; the written transcript follows a few seconds later
    msg = await post_message(member, cid, MsgIn(text="", client_id=client_id, attachment_ids=[att["id"]], kind="voice", analyse=False, client_created_at=client_created_at or None), None)
    if not msg.get("transcription_status"):
        await db.messages.update_one({"id": msg["id"]}, {"$set": {"transcription_status": "pending"}})
        t = asyncio.create_task(_transcribe_voice(msg["id"], att["id"]))
        _bg_tasks.add(t); t.add_done_callback(_bg_tasks.discard)
        msg = {**msg, "transcription_status": "pending"}
    return msg


async def transcribe_bytes(raw: bytes, name: str, meta: dict | None = None) -> str:
    """Speech-to-text (whisper-1, billed per audio minute). The provider-reported duration is logged with a calculated cost;
    during a historical replay the approved budget is checked BEFORE the request (conservative reservation)."""
    if not (await get_config("ai_processing", {"enabled": False})).get("enabled"):
        raise HTTPException(503, "Voice transcription is switched off")
    import io
    import time as _t
    from emergentintegrations.llm.openai import OpenAISpeechToText
    from ai import reserve, settle
    rate = float((await get_config("ai_prices", {}) or {}).get("whisper-1-per-minute", 0.006))
    est_min = max(1.0, len(raw) / 4000 / 60)  # conservative: ~32 kbit/s audio, at least one minute
    held = round(est_min * rate * 1.2, 6)
    run_id = await reserve(held, "transcription")
    f = io.BytesIO(raw)
    f.name = name
    t0 = _t.time()
    cost = 0.0
    try:
        r = await OpenAISpeechToText(api_key=__import__("ai").llm_key("openai")).transcribe(file=f, model="whisper-1", response_format="verbose_json", language="en")
        dur = getattr(r, "duration", None)
        basis = "provider-reported audio duration" if dur else "duration not reported: estimated from file size (~32 kbit/s)"
        dur = float(dur) if dur else len(raw) / 4000
        cost = round(dur / 60 * rate, 6)
        await db.ai_usage.insert_one({"id": uid(), "at": now_iso(), "kind": "transcription", "model": "whisper-1", "ok": True, "bytes": len(raw),
                                      "audio_seconds": round(dur, 1), "duration_basis": basis, "calc_cost_usd": cost, "billed_cost_usd": None,
                                      "cost_basis": f"calculated: audio minutes x ${rate}/min list price; billed cost not available",
                                      "duration_s": round(_t.time() - t0, 2), "budget": {"run_id": run_id, "reserved_usd": held} if run_id else None, **(meta or {})})
        return r.text
    except Exception as e:
        cost = round(len(raw) / 4000 / 60 * rate, 6)  # conservative: a failed transcription is counted at its estimated length
        await db.ai_usage.insert_one({"id": uid(), "at": now_iso(), "kind": "transcription", "model": "whisper-1", "ok": False, "error": str(e)[:200],
                                      "calc_cost_usd": cost, "cost_basis": "conservative: failed request counted at its estimated audio length",
                                      "budget": {"run_id": run_id, "reserved_usd": held} if run_id else None, **(meta or {})})
        raise
    finally:
        await settle(run_id, held, cost)


@router.post("/transcribe")
async def transcribe(file: UploadFile = File(...), member: dict = Depends(active_member)):
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Too large")
    try:
        return {"text": await transcribe_bytes(raw, file.filename or "q.webm")}
    except Exception as e:
        log.error("transcribe failed: %s", e)
        raise HTTPException(503, "Transcription unavailable — please type instead")


@router.get("/attachments/{aid}/url")
async def signed_url(aid: str, member: dict = Depends(active_member)):
    att = await db.attachments.find_one({"id": aid}, {"_id": 0})
    if not att or not await can_access_attachment(member, att):
        raise HTTPException(404, "Not found")
    exp = int(time.time()) + SIGN_TTL
    await audit(member["user_id"], "attachment.url", "attachment", aid)
    return {"url": f"/api/files/{aid}?exp={exp}&sig={sign(aid, exp)}", "expires_in": SIGN_TTL}


@router.get("/files/{aid}")
async def serve(aid: str, exp: int, sig: str):
    if exp < time.time() or not hmac.compare_digest(sign(aid, exp), sig):
        raise HTTPException(403, "Link expired or invalid")
    att = await db.attachments.find_one({"id": aid}, {"_id": 0})
    if not att:
        raise HTTPException(404, "Not found")
    return Response(await get_bytes(att["path"]), media_type=att["mime"],
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                             "Content-Disposition": f'inline; filename="{att["filename"]}"'})
