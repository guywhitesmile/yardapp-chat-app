"""WhatsApp-style message actions: delete (for me / for everyone, withdrawing horse records), edit, star, pin, forward,
message info, search, and link previews."""
import asyncio
import ipaddress
import re
import socket
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core import db, uid, now_iso, find_all, active_member, has_perm, audit, users_by_id, clean, log, WITHDRAWABLE

router = APIRouter(prefix="/api")
DELETE_WINDOW = timedelta(days=2)
EDIT_WINDOW = timedelta(minutes=15)
URL_RE = re.compile(r"https?://[^\s<>\"]+", re.I)
_tasks: set = set()


async def _msg(mid: str, member: dict) -> dict:
    from chat import membership
    m = await db.messages.find_one({"id": mid}, {"_id": 0})
    if not m:
        raise HTTPException(404, "Message not found")
    await membership(member, m["channel_id"])
    return m


def _age(m: dict) -> timedelta:
    return datetime.now(timezone.utc) - datetime.fromisoformat(m.get("first_created_at") or m["created_at"])


async def withdraw_records(mid: str, actor: str, reason: str) -> dict:
    """Withdraw (never delete) every record created from this message; find_all hides withdrawn records everywhere."""
    at, out = now_iso(), {}
    mark = {"withdrawn": True, "withdrawn_at": at, "withdrawn_by": actor, "withdrawn_reason": reason}
    for c in WITHDRAWABLE:
        field = "evidence.message_id" if c == "operations" else "message_id" if c == "structured_entries" else "source.message_id"
        r = await db[c].update_many({field: mid, "withdrawn": {"$ne": True}}, {"$set": mark})
        if r.modified_count:
            out[c] = r.modified_count
    await db.proposals.update_many({"message_id": mid, "status": {"$in": ["pending", "proposed", "open"]}}, {"$set": {"status": "withdrawn", "updated_at": at}})
    await db.jobs.update_many({"message_id": mid, "status": {"$in": ["queued", "pending", "retry"]}}, {"$set": {"status": "cancelled", "error": reason}})
    return out


class DeleteIn(BaseModel):
    scope: str  # "me" | "everyone"


def can_delete_for_everyone(member: dict, m: dict) -> bool:
    return has_perm(member, "users.manage") or (m["author_id"] == member["user_id"] and _age(m) <= DELETE_WINDOW)


@router.post("/messages/{mid}/delete")
async def delete_message(mid: str, body: DeleteIn, member: dict = Depends(active_member)):
    m = await _msg(mid, member)
    if body.scope == "me":
        await db.messages.update_one({"id": mid}, {"$addToSet": {"hidden_for": member["user_id"]}})
        return {"ok": True, "scope": "me"}
    if body.scope != "everyone":
        raise HTTPException(400, "scope must be 'me' or 'everyone'")
    if m.get("deleted"):
        return {"ok": True, "scope": "everyone", "withdrawn": {}}
    if not can_delete_for_everyone(member, m):
        raise HTTPException(403, "You can delete your own messages for everyone within 2 days; admins can delete any message")
    # the original content is kept only in the restricted deletion log (audit), never shown in chat
    await db.message_deletions.insert_one({"id": uid(), "message_id": mid, "channel_id": m["channel_id"], "deleted_by": member["user_id"], "at": now_iso(),
                                           "original": {k: m.get(k) for k in ("text", "transcript", "attachment_ids", "kind", "structured", "author_id", "created_at")}})
    await db.messages.update_one({"id": mid}, {"$set": {"deleted": True, "deleted_at": now_iso(), "deleted_by": member["user_id"], "text": "", "transcript": None,
                                                        "attachment_ids": [], "structured": None, "link_preview": None, "reactions": {}}})
    await db.channels.update_one({"id": m["channel_id"]}, {"$pull": {"pinned_message_ids": mid}})
    withdrawn = await withdraw_records(mid, member["user_id"], "message deleted for everyone")
    await audit(member["user_id"], "message.delete_everyone", "message", mid, {"withdrawn": withdrawn})
    return {"ok": True, "scope": "everyone", "withdrawn": withdrawn}


class EditIn(BaseModel):
    text: str


@router.patch("/messages/{mid}")
async def edit_message(mid: str, body: EditIn, member: dict = Depends(active_member)):
    m = await _msg(mid, member)
    if m["author_id"] != member["user_id"]:
        raise HTTPException(403, "You can only edit your own messages")
    if m.get("deleted") or m.get("kind") not in ("text", None) or m.get("attachment_ids"):
        raise HTTPException(400, "Only text messages can be edited")
    if _age(m) > EDIT_WINDOW:
        raise HTTPException(400, "Messages can be edited for 15 minutes after sending")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Message cannot be empty")
    if text == m.get("text"):
        return clean(m)
    await db.messages.update_one({"id": mid}, {"$set": {"text": text, "edited": True, "edited_at": now_iso()},
                                               "$push": {"edit_history": {"text": m.get("text"), "at": now_iso()}}})
    if m.get("analyse") is not False:  # re-read the corrected message; records from the old wording are withdrawn first
        await withdraw_records(mid, member["user_id"], "message edited")
        from jobs import enqueue
        await enqueue({**m, "text": text}, member, force=True, reason="message_edited")
    _spawn(link_preview(mid, text))
    return {**clean(m), "text": text, "edited": True}


@router.post("/messages/{mid}/star")
async def star(mid: str, member: dict = Depends(active_member)):
    m = await _msg(mid, member)
    on = member["user_id"] not in (m.get("starred_by") or [])
    await db.messages.update_one({"id": mid}, {"$addToSet" if on else "$pull": {"starred_by": member["user_id"]}})
    return {"starred": on}


@router.post("/messages/{mid}/pin")
async def pin(mid: str, member: dict = Depends(active_member)):
    m = await _msg(mid, member)
    if m.get("deleted"):
        raise HTTPException(400, "Deleted messages cannot be pinned")
    c = await db.channels.find_one({"id": m["channel_id"]}, {"_id": 0, "pinned_message_ids": 1}) or {}
    pins = c.get("pinned_message_ids") or []
    if mid in pins:
        pins = [p for p in pins if p != mid]
    else:
        pins = ([mid] + pins)[:3]  # WhatsApp keeps up to 3 pinned messages
    await db.channels.update_one({"id": m["channel_id"]}, {"$set": {"pinned_message_ids": pins}})
    return {"pinned": mid in pins, "pinned_message_ids": pins}


class ForwardIn(BaseModel):
    channel_ids: list[str]


@router.post("/messages/{mid}/forward")
async def forward(mid: str, body: ForwardIn, member: dict = Depends(active_member)):
    from chat import post_message, MsgIn, membership
    m = await _msg(mid, member)
    if m.get("deleted"):
        raise HTTPException(400, "Deleted messages cannot be forwarded")
    if not 1 <= len(body.channel_ids) <= 5:
        raise HTTPException(400, "Forward to between 1 and 5 chats")
    atts = {a["id"]: a for a in await find_all("attachments", {"id": {"$in": m.get("attachment_ids") or []}})}
    atts = [atts[i] for i in m.get("attachment_ids") or [] if i in atts]
    targets = list(dict.fromkeys(body.channel_ids))
    for cid in targets:  # every target is checked before anything is written
        await membership(member, cid)
    out = []
    for cid in targets:
        ids = []
        for a in atts:  # the same stored file, re-shared into the target chat
            na = {**a, "id": uid(), "channel_id": cid, "message_id": None, "forwarded_from": a["id"], "created_at": now_iso()}
            await db.attachments.insert_one(na)
            ids.append(na["id"])
        kind = m.get("kind") if m.get("kind") in ("photo", "video", "document", "voice", "structured") else "text"
        msg = await post_message(member, cid, MsgIn(text=m.get("text") or "", client_id=f"fwd|{mid}|{cid}|{uid()}", attachment_ids=ids, kind=kind, analyse=False))
        extra = {"forwarded": True, "forwarded_from": mid, "transcript": m.get("transcript")}
        if m.get("structured"):
            extra["structured"] = m["structured"]  # display only; the horse records stay with the original message
        await db.messages.update_one({"id": msg["id"]}, {"$set": extra})
        out.append({"channel_id": cid, "message_id": msg["id"]})
    return {"forwarded": out}


@router.get("/messages/{mid}/info")
async def message_info(mid: str, member: dict = Depends(active_member)):
    m = await _msg(mid, member)
    ms = await find_all("memberships", {"channel_id": m["channel_id"], "user_id": {"$ne": m["author_id"]}})
    us = await users_by_id([x["user_id"] for x in ms])
    rows = [{"user_id": x["user_id"], "name": us.get(x["user_id"], {}).get("name") or "Unknown",
             "read_at": x.get("last_read_at") if (x.get("last_read_at") or "") >= m["created_at"] else None} for x in ms]
    return {"sent_at": m["created_at"], "read": [r for r in rows if r["read_at"]], "not_read": [r for r in rows if not r["read_at"]]}


@router.get("/channels/{cid}/search")
async def search(cid: str, q: str, member: dict = Depends(active_member)):
    from chat import membership
    await membership(member, cid)
    q = q.strip()
    if len(q) < 2:
        return []
    rows = await find_all("messages", {"channel_id": cid, "deleted": {"$ne": True}, "hidden_for": {"$ne": member["user_id"]},
                                       "$or": [{"text": {"$regex": re.escape(q), "$options": "i"}}, {"transcript": {"$regex": re.escape(q), "$options": "i"}}]},
                          proj={"_id": 0, "id": 1, "text": 1, "transcript": 1, "author_id": 1, "created_at": 1}, sort=[("created_at", -1)], limit=50)
    us = await users_by_id({r["author_id"] for r in rows})
    return [{**r, "author_name": r.get("author_name") or us.get(r["author_id"], {}).get("name")} for r in rows]


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


def _meta(html: str, *names) -> str | None:
    for n in names:
        mt = re.search(rf'<meta[^>]+(?:property|name)=["\']{re.escape(n)}["\'][^>]*content=["\']([^"\']*)', html, re.I) or \
            re.search(rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(n)}["\']', html, re.I)
        if mt and mt.group(1).strip():
            return unescape(mt.group(1).strip())[:300]
    return None


async def link_preview(mid: str, text: str):
    """Title/description of the first link (no images are fetched or hotlinked). Private and internal addresses are refused."""
    m = URL_RE.search(text or "")
    if not m:
        await db.messages.update_one({"id": mid}, {"$unset": {"link_preview": ""}})
        return
    url = m.group(0).rstrip(").,!?")
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname or not await asyncio.to_thread(_public_host, p.hostname):
            return
        async with httpx.AsyncClient(timeout=5, follow_redirects=False, headers={"User-Agent": "YardApp link preview"}) as c:
            r = await c.get(url)
            if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                return
            html = r.text[:300000]
        title = _meta(html, "og:title", "twitter:title") or (re.search(r"<title[^>]*>([^<]{1,300})", html, re.I) or [None, None])[1]
        if not title:
            return
        prev = {"url": url, "domain": p.hostname.removeprefix("www."), "title": unescape(title.strip())[:200],
                "description": _meta(html, "og:description", "description", "twitter:description")}
        await db.messages.update_one({"id": mid}, {"$set": {"link_preview": prev}})
    except Exception as e:
        log.info("link preview skipped for %s: %s", mid, type(e).__name__)
