"""The single intelligence engine: a scheduled contextual review of ordinary chat messages (with photos, vet boards, documents and
voice-note transcripts) compared with what YardApp already records. Structured chat input stays the source of truth. The review only
keeps source-linked SUGGESTIONS for material gaps; it never creates or changes operational records, completions, administrations,
travel, charges or prices. Off by default; paid AI additionally needs INTELLIGENCE_PAID_AI_APPROVED=1 and a configured Anthropic key."""
import asyncio
import hmac
import os
import re
from datetime import date, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

import intelligence_budget as budget
import intelligence_context as ctxm
from core import db, now_dt, now_iso, local_date, find_all, require_perm, has_perm, get_config, set_config, log, _norm, uid, users_by_id

router = APIRouter(prefix="/api")
DEFAULTS = {"enabled": False, "provider": "none", "frequency_hours": 24, "settle_minutes": 30, "lookback_hours": 48, "max_messages": 400,
            "model": "claude-sonnet-5-6", "max_output_tokens": ctxm.MAX_OUTPUT_TOKENS, "price_in_per_mtok": 2.0, "price_out_per_mtok": 10.0,
            "daily_cap_usd": 0.0, "monthly_cap_usd": 0.0, "review_times": ["16:30", "21:30"]}
PROVIDERS = {"anthropic": ctxm.send_anthropic}
STARTED_SLOT = __import__("datetime").datetime.now(__import__("zoneinfo").ZoneInfo("Europe/Dublin")).strftime("%Y-%m-%d %H:%M")
if os.environ.get("INTELLIGENCE_SIMULATED") == "1":  # isolated test environments only: same request path, captured instead of sent
    PROVIDERS["simulated"] = ctxm.send_simulated

# ---------- what an activity IS: a specific product / procedure / service, not a broad category ----------
PROCEDURES = {
    "scope": ["stomach scope", "gastroscopy", "endoscopy", "scoped", "scoping", "scope"], "xray": ["x-ray", "x ray", "xray", "x-rayed", "radiograph"],
    "scan": ["ultrasound", "scanned", "scan"], "bloods": ["blood test", "blood sample", "bloods"], "vaccination": ["vaccination", "vaccinated", "vaccine", "flu jab", "jab"],
    "nerve_block": ["nerve block", "nerve blocked"], "tracheal_wash": ["tracheal wash"], "sedation": ["sedation", "sedated", "sedate"],
    "injection": ["injection", "injected", "inject"], "exam": ["examination", "examined", "exam", "vet check", "looked at", "checked"],
    "lost_shoe": ["lost a shoe", "lost shoe", "pulled a shoe", "pulled shoe", "spread a shoe"], "shoeing": ["re-shod", "reshod", "shod", "shoeing", "full set", "front shoes", "hind shoes", "replace shoe", "remove shoes", "shoes", "shoe", "plates"],
    "trim": ["trimmed", "trim"], "clip": ["full clip", "hunter clip", "trace clip", "clipped", "clipping", "clip"],
    "bandage": ["poultice", "bandage", "dressing"], "trot_up": ["trotted up", "trot up", "trot-up", "trotted", "jog"]}
STOP = {"the", "a", "an", "of", "for", "his", "her", "on", "in", "to", "and", "with", "near", "off", "fore", "hind", "front", "back", "left", "right", "both"}


def subject_keys(text: str) -> set:
    t = f" {_norm(text)} "
    keys, rest = set(), t
    for k, words in PROCEDURES.items():
        for w in sorted(words, key=len, reverse=True):
            if f" {_norm(w)} " in rest:
                keys.add(k)
                rest = rest.replace(f" {_norm(w)} ", " ")
    return keys


def tokens(text: str) -> set:
    return {w for w in _norm(text).split() if w not in STOP and len(w) > 2}


# what distinguishes one clip / x-ray / scan / block / injection from another of the same kind
QUALIFIED = {"xray", "scan", "clip", "nerve_block", "injection"}
QUAL = {"clip_type": {"full": "full", "hunter": "hunter", "trace": "trace", "blanket": "blanket", "belly": "belly", "bib": "bib", "chaser": "chaser", "irish": "irish"},
        "side": {"left": "left", "near": "left", "right": "right", "off": "right", "lf": "left", "rf": "right", "lh": "left", "rh": "right"},
        "limb": {"fore": "fore", "front": "fore", "foreleg": "fore", "hind": "hind", "hindleg": "hind", "lf": "fore", "rf": "fore", "lh": "hind", "rh": "hind"},
        "site": {w: w for w in ("back", "neck", "stifle", "hock", "fetlock", "knee", "foot", "hoof", "pastern", "pelvis", "hip", "shoulder", "sacroiliac",
                                "tendon", "suspensory", "chest", "head", "sinus", "teeth", "withers", "spine", "coffin", "navicular", "elbow")} | {"feet": "foot", "sinuses": "sinus"}}


def qualifiers(text: str) -> dict:
    words = _norm(text).split()
    return {dim: {m[w] for w in words if w in m} for dim, m in QUAL.items() if any(w in m for w in words)}


def same_detail(f_subj: str, r_subj: str) -> bool:
    """Trace clip is not full clip; x-ray left fore is not x-ray back. Detail the finding names but the record lacks is ambiguous: kept for review."""
    fq, rq = qualifiers(f_subj), qualifiers(r_subj)
    return all(dim in rq and vals & rq[dim] for dim, vals in fq.items())


def same_subject(f: dict, rec: dict) -> bool:
    """Different medications or different procedures never match; only the same product / procedure does."""
    if f["category"] == "medication" or rec.get("category") == "medication":
        a, b = tokens(f["subject"]), tokens(rec["subject"])
        return bool(a and b) and (a <= b or b <= a or len(a & b) / len(a | b) >= 0.6)
    fk, rk = subject_keys(f["subject"]), rec.get("keys") if rec.get("keys") is not None else subject_keys(rec["subject"])
    if fk and rk:
        return bool(fk & rk) and (len(fk) == 1 or fk <= rk) and (not (fk & rk & QUALIFIED) or same_detail(f["subject"], rec["subject"]))
    a, b = tokens(f["subject"]), tokens(rec["subject"])
    return bool(a and b) and len(a & b) / len(a | b) >= 0.6


# finding status -> record statuses that already capture it (a plan never covers its completion or cancellation)
COMPAT = {"planned": {"planned", "completed"}, "completed": {"completed"}, "partial": {"completed"}, "cancelled": {"cancelled"},
          "on_hold": {"cancelled", "on_hold"}, "not_done": {"not_done", "cancelled"}, "reported": {"planned", "completed", "cancelled", "not_done", "on_hold"},
          "unresolved": {"planned", "completed", "cancelled", "not_done", "on_hold"}}
PLAN_STATE = {"planned": "planned", "reported_completed": "completed", "completed": "completed", "cancelled": "cancelled", "postponed": "on_hold"}
PLAN_CAT = {"vet": "veterinary", "farriery": "farrier", "clipping": "clipping", "chiropractor": "chiropractor", "physio": "physio"}


def _shift(d: str, n: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


async def records_for(horse_ids: list, scope: dict) -> list:
    """What YardApp already records for these horses, from every authoritative source, excluding anything derived from a confidential chat.
    Each row: category, subject, status, date span, and where it came from."""
    if not horse_ids:
        return []
    bad = list(scope["channels"])
    nc = {"source.channel_id": {"$nin": bad}}
    out = []
    for p in await find_all("plans", {"horse_ids": {"$in": horse_ids}, "withdrawn": {"$ne": True}, **nc}, limit=5000):
        cat = PLAN_CAT.get(p.get("category"))
        if cat:
            d = p.get("completed_date") if p.get("status") in ("reported_completed", "completed") and p.get("completed_date") else p.get("planned_date") or local_date(p["created_at"])
            subj = f"{p.get('form') or ''} {p.get('text') or ''}".replace("stomach_scope", "stomach scope").replace("vet_board", "")
            for hid in p.get("horse_ids") or []:
                out.append({"horse_id": hid, "category": cat, "subject": subj, "status": PLAN_STATE.get(p.get("status"), "planned"), "from": d, "to": d, "ref": ("plans", p["id"])})
    for i in await find_all("treatment_instructions", {"horse_id": {"$in": horse_ids}, "withdrawn": {"$ne": True}, **nc}, limit=5000):
        st = "cancelled" if (i.get("course") or {}).get("status") == "cancelled" or i.get("status") == "cancelled" else "planned"
        out.append({"horse_id": i["horse_id"], "category": "medication", "subject": f"{i.get('product') or ''} {(i.get('course') or {}).get('type') or ''}", "status": st,
                    "from": i.get("start_date") or local_date(i.get("created_at")), "to": i.get("end_date") or i.get("start_date") or local_date(i.get("created_at")), "ref": ("treatment_instructions", i["id"])})
    for a in await find_all("administrations", {"horse_id": {"$in": horse_ids}, "status": {"$in": ["given", "omitted"]}, **nc}, limit=10000):
        d = a.get("administered_on") or a.get("scheduled_date") or a.get("local_date") or local_date(a.get("due_at") or a.get("created_at"))
        out.append({"horse_id": a["horse_id"], "category": "medication", "subject": f"{a.get('product') or ''} {a.get('medication') or ''}",
                    "status": "completed" if a["status"] == "given" else "not_done", "from": d, "to": d, "ref": ("administrations", a["id"])})
    for coll, cat in (("vet_jobs", "veterinary"), ("farrier_jobs", "farrier"), ("clipping_jobs", "clipping"), ("chiropractor_jobs", "chiropractor"), ("physio_jobs", "physio")):
        for j in await find_all(coll, {"horse_ids": {"$in": horse_ids}, "done": True}, limit=5000):
            for hid in j.get("horse_ids") or []:
                out.append({"horse_id": hid, "category": cat, "subject": j.get("title") or cat, "status": "completed", "from": j["date"], "to": j["date"], "ref": (coll, j["row_id"])})
    for t in await find_all("transport_trips", {"$or": [{f"horses.{h}.went": {"$exists": True}} for h in horse_ids]}, limit=2000):
        for hid, h in (t.get("horses") or {}).items():
            if hid in horse_ids and h.get("went") is not None:
                out.append({"horse_id": hid, "category": "movement", "subject": f"racing travel {t.get('racecourse')}", "keys": set(), "status": "completed" if h["went"] else "not_done",
                            "from": t["date"], "to": t["date"], "ref": ("transport_trips", t["id"])})
    for m in await find_all("measurements", {"horse_id": {"$in": horse_ids}, "type": {"$in": ["temperature", "weight"]}, **nc}, limit=10000):
        d = m.get("local_date") or local_date(m.get("occurred_at"))
        out.append({"horse_id": m["horse_id"], "category": m["type"], "subject": m["type"], "keys": set(), "status": "completed", "from": d, "to": d, "ref": ("measurements", m["id"])})
    for v in await find_all("professional_history", {"horse_id": {"$in": horse_ids}, "void": {"$ne": True}}, limit=10000):  # imported historical visits
        out.append({"horse_id": v["horse_id"], "category": v["profession"], "subject": v["profession"], "keys": set(), "status": "completed", "from": v["date"], "to": v["date"], "ref": ("professional_history", v["id"])})
    forms = {"farrier": "farrier", "clipping": "clipping", "vet_board": "veterinary", "stomach_scope": "veterinary", "bandages": "bandage", "trot_up": "trot_up", "oats_left": "feeding",
             "chiropractor": "chiropractor", "physio": "physio"}
    for e in await find_all("structured_entries", {"horse_id": {"$in": horse_ids}, "withdrawn": {"$ne": True}, "type": {"$in": list(forms)}, "channel_id": {"$nin": bad}}, limit=5000):
        v = e.get("values") or {}
        d = v.get("date") if isinstance(v.get("date"), str) and len(v.get("date")) == 10 else local_date(e.get("reported_at"))
        st = {"instruction": "planned"}.get(v.get("kind"), "cancelled" if v.get("status") in ("Cancelled", "Postponed", "Stopped") else "completed")
        subj = " ".join(str(v[k]) for k in ("activity", "procedure", "xray_of", "clip", "mode", "type", "location", "leg", "site") if isinstance(v.get(k), str)) or e["type"]
        out.append({"horse_id": e["horse_id"], "category": forms[e["type"]], "subject": f"{e['type'].replace('_', ' ')} {subj}", "status": st, "from": d, "to": d, "ref": ("structured_entries", e["id"])})
    return out


def covering(f: dict, recs: list) -> Optional[dict]:
    """The existing record that already captures this finding: same horse, same category, the SAME product or procedure, a compatible
    status (a plan never covers its completion or cancellation), and an overlapping date."""
    if not f["horse_id"]:
        return None
    # a medication dose belongs to its exact day: yesterday's dose never stands for today's; other work allows a day either side (reported next morning)
    lo, hi = (f["day"], f["day"]) if f["category"] == "medication" else (_shift(f["day"], -1), _shift(f["day"], 1))
    for r in recs:
        if (r["horse_id"] == f["horse_id"] and r["category"] == f["category"] and r["status"] in COMPAT[f["status"]]
                and r["from"] <= hi and r["to"] >= lo and (f["category"] in ("temperature", "weight", "feeding", "movement", "chiropractor", "physio") or same_subject(f, r))):
            return r
    return None


def fingerprint(f: dict) -> str:
    """One occurrence = horse + category + the specific product/procedure + its day (+ an explicit separate-occasion quote). Status and
    sources are NOT in it, so repeats consolidate and a later completion or cancellation updates the same suggestion."""
    subj = sorted(subject_keys(f["subject"])) or sorted(tokens(f["subject"]))
    return ctxm.digest([f["horse_id"] or _norm(f["horse_mention"] or ""), f["category"], subj, f["day"], _norm(f.get("separate_quote") or "")])


async def _visible_channels(msg_ids: list) -> list:
    return sorted({m["channel_id"] for m in await find_all("messages", {"id": {"$in": msg_ids}}, proj={"_id": 0, "channel_id": 1}, limit=500)})


async def _close(fp: str, status: str, reason: str, run_id: str, extra: dict | None = None):
    await db.intelligence_suggestions.update_one({"fp": fp, "status": "open"}, {"$set": {"status": status, "closed_reason": reason, "updated_at": now_iso(), **(extra or {})},
                                                                                "$push": {"history": {"at": now_iso(), "run_id": run_id, "change": status, "reason": reason}}})


async def _earlier_plan(f: dict) -> Optional[dict]:
    """An open suggestion for the same horse and the same product/procedure that this later completion / cancellation follows."""
    if f["status"] not in ("completed", "partial", "cancelled", "not_done", "on_hold") or not (f["horse_id"] or f["horse_mention"]):
        return None
    q = {"status": "open", "category": f["category"], "finding_status": {"$in": ["planned", "reported", "on_hold"]},
         "day": {"$gte": _shift(f["day"], -14), "$lte": f["day"]}, **({"horse_id": f["horse_id"]} if f["horse_id"] else {"horse_mention_key": _norm(f["horse_mention"])})}
    for s in await find_all("intelligence_suggestions", q, sort=[("day", -1)], limit=20):
        if same_subject(f, {"category": s["category"], "subject": s["subject"]}):
            return s
    return None


async def reconcile(findings: list, ctx: dict, run_id: str) -> dict:
    out = {"kept": 0, "updated": 0, "already_recorded": 0, "consolidated": 0, "invalidated": 0}
    recs = await records_for(sorted({f["horse_id"] for f in findings if f["horse_id"]}), ctx["scope"])
    for f in findings:
        prior = await db.intelligence_suggestions.find_one({"fp": f["prior_id"], "status": "open"}, {"_id": 0}) if f.get("prior_id") else None
        prior = prior or await _earlier_plan(f)
        if prior and f["horse_id"] and prior.get("horse_id") and prior["horse_id"] != f["horse_id"]:  # "not Bob, it was Tom": the earlier one is withdrawn
            await _close(prior["fp"], "invalidated", "A later message corrected the horse", run_id)
            out["invalidated"] += 1
            prior = None
        hit = covering(f, recs)
        if prior and f["status"] in ("cancelled", "not_done") and not hit:
            await _close(prior["fp"], "invalidated", "Cancelled later in chat; nothing to record", run_id, {"finding_status": f["status"], "message_ids": sorted(set(prior["message_ids"]) | set(f["sources"]))})
            out["invalidated"] += 1
            continue
        if hit:
            if prior:
                await _close(prior["fp"], "covered_by_record", "Now recorded in YardApp", run_id, {"record": list(hit["ref"])})
            out["already_recorded"] += 1
            continue
        fp = prior["fp"] if prior else fingerprint(f)
        channels = await _visible_channels(f["sources"])
        summary = f"{f['activity']}" + (f" ({f['status'].replace('_', ' ')})" if f["status"] not in ("reported",) else "")
        cur = prior or await db.intelligence_suggestions.find_one({"fp": fp}, {"_id": 0})
        if cur:
            if cur["status"] != "open":
                out["consolidated"] += 1  # already reviewed or closed: a repeat report never reopens it as a new suggestion
                await db.intelligence_suggestions.update_one({"fp": fp}, {"$addToSet": {"message_ids": {"$each": f["sources"]}, "channel_ids": {"$each": channels}}})
                continue
            # an amendment (new dates, quantity or detail) counts even when the status is unchanged; the earlier version stays in history
            new_dates = {**(cur.get("dates") or {}), **{k: v for k, v in (f["dates"] or {}).items() if v}}
            amended = {k: v for k, v in (("dates", new_dates), ("quantities_or_doses", f.get("quantities_or_doses") or cur.get("quantities_or_doses")),
                                         ("subject", f["subject"] if prior and f["subject"] and f["subject"] != cur.get("subject") else cur.get("subject"))) if v != cur.get(k)}
            changed = cur.get("finding_status") != f["status"]
            note = "; ".join(([f"status {cur.get('finding_status')} -> {f['status']}"] if changed else []) + [f"{k} amended" for k in amended]) or "repeat report"
            await db.intelligence_suggestions.update_one({"fp": fp}, {
                "$set": {"updated_at": now_iso(), **amended, **({"finding_status": f["status"]} if changed else {}), **({"summary": summary[:500]} if changed or amended else {})},
                "$addToSet": {"message_ids": {"$each": f["sources"]}, "channel_ids": {"$each": channels}, "uncertainty": {"$each": f["uncertainty"]}, "media": {"$each": f["media"]}},
                "$push": {"history": {"at": now_iso(), "run_id": run_id, "change": note, "sources": f["sources"],
                                       **({"previous": {k: cur.get(k) for k in amended}} if amended else {})}}})
            out["updated" if changed or amended else "consolidated"] += 1
            continue
        doc = {"fp": fp, "category": f["category"], "subject": f["subject"], "summary": summary[:500], "finding_status": f["status"], "horse_mention": f["horse_mention"],
               "horse_mention_key": _norm(f["horse_mention"] or ""), "horse_id": f["horse_id"], "horse_status": "resolved" if f["horse_id"] else "unresolved",
               "day": f["day"], "date": f["day"], "dates": f["dates"], "message_ids": f["sources"], "channel_ids": channels, "media": f["media"],
               "quantities_or_doses": f["quantities_or_doses"], "uncertainty": f["uncertainty"], "separate_quote": f["separate_quote"], "status": "open",
               "run_id": run_id, "created_at": now_iso(), "updated_at": now_iso(), "kind": "missing", "concern": f.get("concern"), "suggested_action": f.get("suggested_action"),
               "history": [{"at": now_iso(), "run_id": run_id, "change": "created"}]}
        try:
            await db.intelligence_suggestions.insert_one(doc)
            out["kept"] += 1
        except DuplicateKeyError:
            out["consolidated"] += 1
    return out


async def recheck_open(run_id: str, scope: dict, horse_ids: list | None = None) -> dict:
    """Every run: an open suggestion that YardApp now records, whose sources were deleted, or that touches a now-confidential chat is closed."""
    out = {"now_recorded": 0, "source_gone": 0}
    opens = await find_all("intelligence_suggestions", {"status": "open", **({"horse_id": {"$in": horse_ids}} if horse_ids is not None else {})}, limit=2000)
    recs = await records_for(sorted({s["horse_id"] for s in opens if s.get("horse_id")}), scope)
    for s in opens:
        if set(s.get("channel_ids") or []) & scope["channels"] or set(s["message_ids"]) & scope["messages"]:
            await _close(s["fp"], "withdrawn_confidential", "Its chat is now confidential", run_id)
            continue
        live = {m["id"] for m in await find_all("messages", {"id": {"$in": s["message_ids"]}, "deleted": {"$ne": True}, "withdrawn": {"$ne": True}}, proj={"_id": 0, "id": 1}, limit=500)}
        if not live:
            await _close(s["fp"], "invalidated", "Its source messages were deleted", run_id)
            out["source_gone"] += 1
            continue
        if live != set(s["message_ids"]):
            await db.intelligence_suggestions.update_one({"fp": s["fp"]}, {"$set": {"message_ids": [m for m in s["message_ids"] if m in live]}})
        day = s.get("day") or s.get("date")
        f = {"horse_id": s.get("horse_id"), "category": s["category"], "subject": s.get("subject") or "", "status": s.get("finding_status") or "reported", "day": day}
        hit = covering(f, recs) if day and f["status"] in COMPAT else None
        if hit:
            await _close(s["fp"], "covered_by_record", "Now recorded in YardApp", run_id, {"record": list(hit["ref"])})
            out["now_recorded"] += 1
    return out


_PENDING: set = set()


def recheck_soon(horse_ids: list):
    """After a record is saved for these horses, re-match their open findings against what is now recorded (debounced, off the request path)."""
    new = set(horse_ids) - _PENDING
    if not new:
        return
    _PENDING.update(new)

    async def go():
        await asyncio.sleep(1.5)  # let the rest of the same save land
        ids = sorted(new)
        _PENDING.difference_update(new)
        try:
            if await db.intelligence_suggestions.count_documents({"status": "open", "horse_id": {"$in": ids}}, limit=1):
                await recheck_open(f"record:{uid()[:8]}", await ctxm.restricted_scope(), ids)
        except Exception as e:
            log.error("intelligence recheck: %s", e)
    try:
        asyncio.get_running_loop().create_task(go())
    except RuntimeError:
        _PENDING.difference_update(new)


async def settings() -> dict:
    approved = os.environ.get("INTELLIGENCE_PAID_AI_APPROVED") == "1" and bool(os.environ.get("ANTHROPIC_API_KEY"))
    base = {**DEFAULTS, "enabled": True, "provider": "anthropic", "daily_cap_usd": 5.0, "monthly_cap_usd": 50.0} if approved else DEFAULTS  # the owner's approved setup
    return {**base, **(await get_config("intelligence", {}) or {})}


def caps(s: dict) -> dict:
    return {"daily_usd": float(s["daily_cap_usd"]), "monthly_usd": float(s["monthly_cap_usd"])}


async def call_provider(s: dict, request: dict, attempt: str) -> dict:
    """Reserve -> send (bounded) -> settle with actual usage. Nothing is sent if the reservation does not fit."""
    send = PROVIDERS[s["provider"]]
    key = await budget.reserve(ctxm.reservation_usd(request, s), "contextual_review", attempt, caps(s))
    spent = None
    try:
        result, usage = await send(request)
        spent = ctxm.usage_usd(usage, s)
        await db.ai_usage.insert_one({"id": uid(), "at": now_iso(), "kind": "contextual_review", "model": request["model"], "ok": True, "usage": usage, "calc_cost_usd": spent, "attempt": attempt})
        return result
    except ctxm.ProviderFailed as e:
        spent = ctxm.usage_usd(e.usage, s)
        await db.ai_usage.insert_one({"id": uid(), "at": now_iso(), "kind": "contextual_review", "ok": False, "error": str(e)[:200], "attempt": attempt})
        raise
    finally:
        await budget.settle(key, spent)


async def run_once(reason: str = "schedule", slot: str | None = None) -> dict:
    s = await settings()
    if not s["enabled"]:
        return {"status": "disabled"}
    if s["provider"] not in PROVIDERS:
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
        end = (now - timedelta(minutes=s["settle_minutes"])).isoformat()  # late edits, replies and transcripts settle before a window closes
        slot = slot or current_slot(s)
        if end <= ctxm.split_cursor(start)[0]:
            await db.intelligence_runs.insert_one({"id": f"run:{start}:idle:{uid()[:6]}", "reason": reason, "slot": slot, "at": now_iso(), "messages": 0, "batches": 0, "status": "done"})
            return {"status": "nothing_due"}
        total = {"messages": 0, "batches": 0, "kept": 0, "updated": 0, "already_recorded": 0, "consolidated": 0, "invalidated": 0, "rejected": 0, "images": 0}
        first = start
        while True:  # a busy day is read in consecutive batches until the window is drained; a budget stop leaves the rest for the next review
            try:
                request, ctx = await ctxm.build_request(start, end, int(s["max_messages"]), s)
            except ctxm.ConfidentialLeak as e:
                await db.intelligence_runs.insert_one({"id": f"run:{start}:{uid()[:6]}", "slot": slot, "at": now_iso(), "status": "blocked_confidential", "detail": str(e)})
                return {"status": "blocked_confidential"}
            run_id = f"run:{start}:{ctx['end']}"
            if ctx["messages"]:
                fail = None
                try:
                    result = await call_provider(s, request, run_id)
                except budget.BudgetExhausted as e:
                    fail = ("budget_reached", str(e))
                except Exception as e:
                    fail = ("provider_failed", str(e)[:200])
                if fail:
                    await db.intelligence_runs.insert_one({"id": run_id, "reason": reason, "slot": slot, "start": first, "end": start, "at": now_iso(), **total,
                                                           "backlog_from": start, "status": fail[0], "detail": fail[1]})
                    return {"status": fail[0], "detail": fail[1], **total}
                findings, rejected = ctxm.validate(result, ctx)
                for k, v in (await reconcile(findings, ctx, run_id)).items():
                    total[k] = total.get(k, 0) + v
                total["rejected"] += len(rejected) if isinstance(rejected, list) else int(rejected or 0)
            total["messages"] += len(ctx["messages"])
            total["images"] += ctx["images"]
            total["batches"] += 1
            await db.intelligence_state.update_one({"_id": "checkpoint"}, {"$set": {"through": ctx["end"], "at": now_iso()}}, upsert=True)
            await db.intelligence_state.update_one({"_id": "lease"}, {"$set": {"until": (now_dt() + timedelta(minutes=15)).isoformat()}})
            if ctx["end"] == end or ctx["end"] == start or total["batches"] >= 25:
                break
            start = ctx["end"]
        run = {"id": f"run:{first}:{ctx['end']}", "reason": reason, "slot": slot, "start": first, "end": ctx["end"], "at": now_iso(), **total,
               "backlog": ctx["end"] != end}
        run.update(await recheck_open(run["id"], ctx["scope"]))
        await db.intelligence_runs.insert_one({**run, "status": "done"})
        return {"status": "done", **{k: v for k, v in run.items() if k != "_id"}}
    finally:
        await db.intelligence_state.update_one({"_id": "lease"}, {"$set": {"until": None}})


def current_slot(s: dict) -> str | None:
    """The most recent configured Dublin review time that has passed, as 'YYYY-MM-DD HH:MM' (each slot is monitored on its own)."""
    from core import TZ
    now = now_dt().astimezone(TZ)
    days = [now.date(), now.date() - timedelta(days=1)]
    past = sorted(f"{d.isoformat()} {t}" for d in days for t in s.get("review_times") or [] if len(t) == 5 and f"{d.isoformat()} {t}" <= now.strftime("%Y-%m-%d %H:%M"))
    return past[-1] if past else None


def expected_slots(s: dict, grace_minutes: int = 30) -> list:
    """Review slots in the last ~24 h that should have finished by now."""
    from core import TZ
    now = now_dt().astimezone(TZ)
    cut = (now - timedelta(minutes=grace_minutes)).strftime("%Y-%m-%d %H:%M")
    floor = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    days = [now.date() - timedelta(days=1), now.date()]
    return sorted(x for d in days for t in s.get("review_times") or [] if len(t) == 5 for x in [f"{d.isoformat()} {t}"] if floor < x <= cut)


async def loop(stop: asyncio.Event):
    while not stop.is_set():
        try:
            s = await settings()
            slot = current_slot(s)
            done = slot and await db.intelligence_runs.find_one({"slot": slot, "status": "done"})
            last = await db.intelligence_runs.find_one({"slot": slot}, sort=[("at", -1)]) if slot else None
            # each slot runs once; a failed slot is retried every 20 minutes until it completes (the backlog is kept)
            retry = last and not done and last["at"] < (now_dt() - timedelta(minutes=20)).isoformat()
            if s["enabled"] and slot and not done and (not last or retry):
                await run_once("schedule", slot)
        except Exception as e:
            log.error("intelligence loop: %s", e)
        try:
            await asyncio.wait_for(stop.wait(), timeout=120)
        except asyncio.TimeoutError:
            pass


def _review_due(s: dict, last_at: str | None) -> bool:
    """A review runs once after each configured Dublin time (e.g. 16:30 before the reminders, 21:30 final); a missed one runs on restart."""
    from core import TZ
    now = now_dt().astimezone(TZ)
    passed = [now.replace(hour=int(t[:2]), minute=int(t[3:5]), second=0, microsecond=0) for t in s.get("review_times") or [] if len(t) == 5]
    passed = [t for t in passed if t <= now]
    return bool(passed) and (not last_at or last_at < max(passed).astimezone(timezone.utc).isoformat())


class SettingsIn(BaseModel):
    enabled: bool = False
    provider: str = "none"
    frequency_hours: float = 24
    settle_minutes: int = 30
    lookback_hours: int = 48
    max_messages: int = 400
    model: str = DEFAULTS["model"]
    max_output_tokens: int = ctxm.MAX_OUTPUT_TOKENS
    price_in_per_mtok: float = 3.0
    price_out_per_mtok: float = 15.0
    daily_cap_usd: float = 0.0
    monthly_cap_usd: float = 0.0
    review_times: list[str] = ["16:30", "21:30"]


@router.get("/admin/intelligence")
async def status(member: dict = Depends(require_perm("system.admin"))):
    s = await settings()
    return {"settings": s, "providers": ["none", *PROVIDERS], "paid_ai_approved": os.environ.get("INTELLIGENCE_PAID_AI_APPROVED") == "1",
            "anthropic_key_configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "checkpoint": await db.intelligence_state.find_one({"_id": "checkpoint"}, {"_id": 0}),
            "runs": await find_all("intelligence_runs", {}, sort=[("at", -1)], limit=10), "spend": await budget.summary(caps(s)),
            "open": await db.intelligence_suggestions.count_documents({"status": "open"})}


@router.put("/admin/intelligence")
async def put_settings(body: SettingsIn, member: dict = Depends(require_perm("system.admin"))):
    if body.provider != "none" and body.provider not in PROVIDERS:
        raise HTTPException(422, "That provider is not installed")
    if body.enabled and body.provider == "none":
        raise HTTPException(422, "Choose an approved provider before switching it on")
    if (not 1 <= body.frequency_hours <= 168 or not 0 <= body.settle_minutes <= 720 or not 1 <= body.max_messages <= 2000
            or not 1000 <= body.max_output_tokens <= 32000 or min(body.daily_cap_usd, body.monthly_cap_usd, body.price_in_per_mtok, body.price_out_per_mtok) < 0
            or body.daily_cap_usd > body.monthly_cap_usd or not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", body.model)
            or not 1 <= len(body.review_times) <= 24 or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in body.review_times)):
        raise HTTPException(422, "Settings out of range")
    if body.enabled and body.provider == "anthropic" and not (body.daily_cap_usd > 0 and body.monthly_cap_usd > 0):
        raise HTTPException(422, "Set a daily and a monthly spending limit before switching paid review on")
    await set_config("intelligence", {**body.model_dump(), "review_times": sorted(set(body.review_times))}, member["user_id"])
    return await settings()


@router.post("/admin/intelligence/run")
async def run_now(member: dict = Depends(require_perm("system.admin"))):
    return await run_once("manual")


@router.post("/cron/intelligence-review")
async def cron_review(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    expected = os.environ.get("WEBHOOK_CRON_SECRET", "")
    auth = request.headers.get("authorization", "")
    if not expected or not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].encode(), expected.encode()):
        raise HTTPException(401, "Unauthorised")
    from core import CURRENT_ENV
    CURRENT_ENV.set("main")
    run_id = request.headers.get("x-webhook-id") or uid()
    if await db.cron_runs.find_one({"run_id": run_id}):
        return {"duplicate": True}  # a repeated delivery; overlapping runs are also held off by the review lease
    await db.cron_runs.insert_one({"run_id": run_id, "kind": "intelligence", "at": now_iso(), "status": "queued"})

    async def work():
        try:
            r = await run_once("schedule")
            await db.cron_runs.update_one({"run_id": run_id}, {"$set": {"status": r.get("status"), "done_at": now_iso()}})
        except Exception as e:
            log.error("intelligence cron: %s", e)
            await db.cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "failed", "error": str(e)[:200]}})
    asyncio.create_task(work())
    return {"accepted": True}


@router.post("/admin/intelligence/release-hold")
async def release(member: dict = Depends(require_perm("system.admin"))):
    """After an admin has checked the provider's own usage: stale in-flight reservations are charged in full and spending may resume."""
    row = await budget.snapshot()
    for key in list((row.get("pending") or {}).keys()):
        if budget.interrupted({"pending": {key: row["pending"][key]}}):
            await budget.settle(key, None)
    await budget.release_hold(member["user_id"])
    return await budget.summary(caps(await settings()))


async def _visible(member: dict) -> dict:
    mine = [m["channel_id"] async for m in db.memberships.find({"user_id": member["user_id"]}, {"channel_id": 1})]
    return {"channel_ids": {"$not": {"$elemMatch": {"$nin": mine}}}}  # only suggestions whose every source chat the reviewer can read


@router.get("/intelligence/suggestions")
async def suggestions(status: str = "open", date: str = "", member: dict = Depends(require_perm("meds.manage"))):
    q = {"$and": [{"status": status}, await _visible(member), *([{"day": date[:10]}] if date else [])]}  # a finding belongs to its operational day
    out = await find_all("intelligence_suggestions", q, sort=[("created_at", -1)], limit=200, proj={"_id": 0, "history": 0})
    ids = {m for s in out for m in (s.get("message_ids") or [])[:3]}
    msgs = {m["id"]: m for m in await find_all("messages", {"id": {"$in": list(ids)}, "deleted": {"$ne": True}}, limit=600,
                                               proj={"_id": 0, "id": 1, "text": 1, "transcript": 1, "author_name": 1, "author_id": 1, "created_at": 1})}
    us = await users_by_id({m.get("author_id") for m in msgs.values() if not m.get("author_name")} - {None})
    names = {h["id"]: h["name"] for h in await find_all("horses", {"id": {"$in": list({s["horse_id"] for s in out if s.get("horse_id")})}}, proj={"_id": 0, "id": 1, "name": 1})}
    for s in out:  # the reviewer can read every source chat (filtered above), so the words the finding rests on are shown with it
        s["horse_name"] = names.get(s.get("horse_id"))
        s["evidence"] = [{"text": (msgs[m].get("text") or msgs[m].get("transcript") or "")[:240], "by": msgs[m].get("author_name") or us.get(msgs[m].get("author_id"), {}).get("name"), "at": msgs[m]["created_at"]}
                         for m in (s.get("message_ids") or [])[:3] if m in msgs]
    return out


class ReviewIn(BaseModel):
    action: str
    note: str = ""


@router.post("/intelligence/suggestions/{fp}/review")
async def review(fp: str, body: ReviewIn, member: dict = Depends(require_perm("meds.manage"))):
    """'Recorded with the form' closes a finding only when the matching record really exists; 'Not needed' needs a reason. Both are audited."""
    if body.action not in ("recorded_via_form", "not_material", "dismissed"):
        raise HTTPException(422, "Unknown action")
    s = await db.intelligence_suggestions.find_one({"$and": [{"fp": fp, "status": "open"}, await _visible(member)]}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Not found")
    extra, status = {}, body.action
    if body.action == "recorded_via_form":
        day = s.get("day") or s.get("date")
        f = {"horse_id": s.get("horse_id"), "category": s["category"], "subject": s.get("subject") or "", "status": s.get("finding_status") or "reported", "day": day}
        hit = covering(f, await records_for([f["horse_id"]] if f["horse_id"] else [], await ctxm.restricted_scope())) if day and f["status"] in COMPAT else None
        if not hit:
            raise HTTPException(409, "No matching record found yet. Record it with the form first, or choose Not needed and give a reason.")
        status, extra = "covered_by_record", {"record": list(hit["ref"]), "closed_reason": "Recorded in YardApp (checked)"}
    elif len(body.note.strip()) < 3:
        raise HTTPException(422, "Give a short reason")
    r = await db.intelligence_suggestions.update_one({"fp": fp, "status": "open"},
                                                     {"$set": {"status": status, "reviewed_by": member.get("name"), "reviewed_by_id": member["user_id"], "reviewed_at": now_iso(),
                                                               "note": body.note[:500], **extra},
                                                      "$push": {"history": {"at": now_iso(), "change": status, "by": member.get("name"), "reason": body.note[:500]}}})
    if not r.matched_count:
        raise HTTPException(409, "Already closed")
    return {"ok": True, "status": status, "can_record": has_perm(member, "meds.manage")}
