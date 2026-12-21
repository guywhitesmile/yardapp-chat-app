import csv
import io
from decimal import Decimal
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
from pydantic import BaseModel
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core import (db, uid, now_iso, now_dt, find_all, require_perm, has_perm, base_doc, audit, money, sha256, clean,
                  get_config, set_config, horses_by_id, users_by_id, update_versioned, parse_dt)
from notify import notify

router = APIRouter(prefix="/api")
DEFAULT_RIGHTS = {"trainer": ["approve", "decline", "query", "defer"],
                  "accounts": ["approve", "decline", "query", "defer", "amend", "resolve_query", "reverse"]}
from finance import OUTSTANDING, HELD_DUP, CLASSES  # noqa: E402  (one shared definition for every financial view)
import finance  # noqa: E402
STALE_HOURS = 24


async def load_for(member: dict, cid: str) -> dict:
    """Object-level check: a charge on a horse outside the caller's scope is reported as not found."""
    c = await db.charge_candidates.find_one({"id": cid}, {"_id": 0})
    if not c or not await finance.may_access(member, c):
        raise HTTPException(404, "Not found")
    return c


async def owners_on(horse_id: str, day: str) -> list[dict]:
    rows = await find_all("horse_owners", {"horse_id": horse_id, "from": {"$lte": day}, "$or": [{"to": None}, {"to": {"$gte": day}}]})
    return rows


async def find_rule(service_code: str, day: str, account_id: str | None):
    q = {"code": service_code, "effective_from": {"$lte": day}, "$or": [{"effective_to": None}, {"effective_to": {"$gte": day}}], "status": "active"}
    rules = await find_all("charge_rules", q)
    exc = [r for r in rules if account_id and account_id in (r.get("account_ids") or [])]
    gen = [r for r in rules if not r.get("account_ids")]
    return (exc or gen or [None])[0]


async def dup_check(c: dict) -> dict:
    """Never silently merges: only flags. Returns {dup_status, matches}."""
    matches = []
    others = await find_all("charge_candidates", {"id": {"$ne": c["id"]}, "horse_id": c["horse_id"], "service_code": c["service_code"],
                                                 "service_date": c["service_date"], "status": {"$nin": ["rejected", "reversed", "converted", "potential"]},
                                                 "event_ids": {"$nin": c.get("event_ids") or []}, "reverses_id": None})
    if c.get("reverses_id"):
        others = []
    for o in others:
        matches.append({"kind": "internal_candidate", "id": o["id"], "status": o["status"], "amount": o.get("amount")})
    snap_q = {"horse_id": c["horse_id"], "service_code": c["service_code"], "service_date": c["service_date"]}
    if c.get("account_id"):
        snap_q["account_id"] = c["account_id"]
    for x in await find_all("external_transactions", snap_q):
        exact = x.get("reference") == c["idempotency_hash"] or (x.get("amount") == c.get("amount") and x.get("quantity") == c.get("quantity"))
        matches.append({"kind": "yardman_exact" if exact else "yardman_possible", "id": x["id"], "external_id": x.get("external_id"),
                        "amount": x.get("amount"), "entered_by": x.get("entered_by"), "source": x.get("source")})
    res = c.get("dup_resolution") or {}
    if matches and res.get("resolution") == "not_duplicate" and {m["id"] for m in matches} <= set(res.get("match_ids") or []):
        st = "cleared_not_duplicate"  # a named person checked exactly these matches; any NEW match flags it again
    elif any(m["kind"] == "yardman_exact" for m in matches):
        st = "already_in_yardman"
    elif matches:
        st = "possible_duplicate"
    else:
        st = "ready"
    return {"dup_status": st, "dup_matches": matches}


async def generate_candidates(actor_id: str, service_code: str, horse_id: str, service_date: str, quantity, event_id: str,
                              source: dict, course_key: str | None = None, description: str = "") -> list[dict]:
    """Draft charge candidates from a confirmed completed event, split by effective-dated ownership."""
    out = []
    owners = await owners_on(horse_id, service_date) or [{"account_id": None, "share": "1"}]
    for o in owners:
        rule = await find_rule(service_code, service_date, o["account_id"])
        rule_id = rule["id"] if rule else "no_rule"
        basis = (rule or {}).get("basis", "per_service")
        scope_key = course_key if (course_key and basis == "per_course") else event_id
        key = f"{scope_key}|{rule_id}|{o['account_id']}"
        qty = Decimal(str(1 if basis == "per_course" else quantity or 1))
        amount = None
        status = "needs_information"
        note = "No approved rule — amount unknown, needs office review"
        if rule and rule.get("office_signed_off") and rule.get("unit_price") is not None:
            amount = money(Decimal(rule["unit_price"]) * qty * Decimal(str(o.get("share", "1"))))
            status, note = "pending", ""
        elif rule:
            note = "Rule exists but office sign-off missing — amount withheld"
        c = base_doc(actor_id, idempotency_key=key, idempotency_hash=sha256(key.encode())[:20], horse_id=horse_id,
                     account_id=o["account_id"], share=str(o.get("share", "1")), service_code=service_code, description=description or service_code,
                     service_date=service_date, quantity=str(qty), rule_id=rule_id, rule_version=(rule or {}).get("version"),
                     unit_price=(rule or {}).get("unit_price"), vat_rate=(rule or {}).get("vat_rate"), currency="EUR", amount=amount,
                     status=status, note=note, event_ids=[event_id], source=source, received_at=now_iso(), approved_at=None,
                     op_id=source.get("op_id"), ready=not source.get("op_id"),
                     posted_at=None, history=[{"at": now_iso(), "by": actor_id, "action": "generated", "note": note}])
        try:
            await db.charge_candidates.insert_one(c)
        except DuplicateKeyError:
            await db.charge_candidates.update_one({"idempotency_key": key}, {"$addToSet": {"event_ids": event_id}})
            continue
        c.update(await dup_check(c))
        await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"dup_status": c["dup_status"], "dup_matches": c["dup_matches"]}})
        import ledger
        await ledger.attach_charge(actor_id, source.get("op_id"), c)
        await audit(actor_id, "charge.generate", "charge_candidate", c["id"], {"key": key})
        out.append(clean(c))
    if out:
        await reconcile_flagged(actor_id, out, horse_id, service_code, source)
    return out


async def reconcile_flagged(actor_id: str, real: list, horse_id: str, service_code: str, source: dict):
    """A chat-flagged charge for the same work is never left live next to the real one."""
    rid = (source or {}).get("service_request_id")
    if not rid:
        return
    note = "Work recorded as done — replaced by the real charge"
    for f in await find_all("charge_candidates", {"service_request_id": rid, "status": {"$nin": ["rejected", "converted", "reversed"]}}):
        h = {"at": now_iso(), "by": actor_id, "action": "converted", "note": note}
        if f["status"] in ("exported", "transfer_pending", "posted", "reconciled", "transfer_uncertain"):
            for c in real:
                await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"status": "rejected", "rejected_reason": "Already sent to Yardman from the chat-flagged charge",
                                                                         "updated_at": now_iso()}, "$push": {"history": {**h, "action": "auto_declined", "note": "duplicate of exported flagged charge"}}})
            continue
        carry = {}
        if f["status"] == "approved":
            carry = {"status": "approved", "approved_at": f.get("approved_at"), "approved_by": f.get("approved_by"), "carried_from": f["id"]}
        for c in real:
            if c.get("account_id") != f.get("account_id"):
                continue
            ch = dict(carry)
            if f.get("amended") and f.get("amount") is not None:
                ch.update({"amount": f["amount"], "amended": True, "status": ch.get("status", "pending")})
            if f["status"] in ("queried", "deferred"):
                ch.update({"status": f["status"], "query": f.get("query")})
            if ch.get("status") == "approved" and (ch.get("amount") or c.get("amount")) is None:
                ch["status"] = "needs_information"
            if ch:
                await db.charge_candidates.update_one({"id": c["id"]}, {"$set": ch, "$push": {"history": {**h, "action": "carried_from_flag", "note": f"kept '{f['status']}' from the chat-flagged charge"}}})
        await db.charge_candidates.update_one({"id": f["id"]}, {"$set": {"status": "converted", "converted_to": [c["id"] for c in real], "updated_at": now_iso()},
                                                                "$push": {"history": h}})


async def potential_charges(actor_id: str, horse_ids: list, service_code: str, description: str, service_date: str,
                            source: dict, ref_key: str, request_ids: dict | None = None) -> list[dict]:
    """Charges flagged from chat before the work is confirmed done; never exported until approved.
    Retired 2026-12-21: Accounts-by-day (portals.accounts_day) is the single Accounts calculation, driven by confirmed activity only.
    Existing candidates are kept untouched; no new ones are made unless config legacy_billing.enabled is switched back on."""
    if not (await get_config("legacy_billing", {})).get("enabled"):
        return []
    out = []
    for hid in horse_ids or [None]:
        owners = (await owners_on(hid, service_date) if hid else []) or [{"account_id": None, "share": "1"}]
        for o in owners:
            key = f"potential|{ref_key}|{hid}|{o['account_id']}"
            rule = await find_rule(service_code, service_date, o["account_id"])
            est = None
            if rule and rule.get("office_signed_off") and rule.get("unit_price") is not None:
                est = money(Decimal(rule["unit_price"]) * Decimal(str(o.get("share", "1"))))
            note = "Flagged from chat — check it before it goes to Yardman" + ("" if est else "; amount unknown")
            c = base_doc(actor_id, idempotency_key=key, idempotency_hash=sha256(key.encode())[:20], horse_id=hid,
                         account_id=o["account_id"], share=str(o.get("share", "1")), service_code=service_code,
                         description=description or service_code, service_date=service_date, quantity="1",
                         rule_id=(rule or {}).get("id", "no_rule"), rule_version=(rule or {}).get("version"),
                         unit_price=(rule or {}).get("unit_price"), vat_rate=(rule or {}).get("vat_rate"), currency="EUR", amount=est,
                         status="potential", note=note, event_ids=[], source=source, from_chat=True, received_at=now_iso(),
                         service_request_id=(request_ids or {}).get(hid), op_id=source.get("op_id"), ready=not source.get("op_id"),
                         approved_at=None, posted_at=None, history=[{"at": now_iso(), "by": actor_id, "action": "flagged_from_chat", "note": note}])
            try:
                await db.charge_candidates.insert_one(c)
            except DuplicateKeyError:
                continue
            if hid:
                c.update(await dup_check(c))
                await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"dup_status": c["dup_status"], "dup_matches": c["dup_matches"]}})
            await audit(actor_id, "charge.flag_from_chat", "charge_candidate", c["id"], {"key": key})
            import ledger
            await ledger.attach_charge(actor_id, source.get("op_id"), c)
            out.append(clean(c))
    if out:
        for u in await find_all("users", {"role": {"$in": ["trainer", "accounts"]}, "active": True}):
            await notify(u["user_id"], "Possible charge from chat", f"{description or service_code} — check in Dailies › Accounts",
                         "/dailies", dedupe_key=f"chg|{ref_key}|{u['user_id']}", kind="accounts")
    return out


def strip_rates(member, c):
    if not has_perm(member, "rates.view"):
        for k in ("unit_price", "amount", "vat_rate"):
            c.pop(k, None)
    return c


async def decorate(member, rows):
    hs = await horses_by_id({r["horse_id"] for r in rows if r.get("horse_id")})
    accs = {a["id"]: a for a in await find_all("accounts", {})}
    for r in rows:
        r["horse_name"] = hs.get(r.get("horse_id"), {}).get("name", "Unknown horse")
        r["account_name"] = accs.get(r.get("account_id"), {}).get("name", "No owner account on record")
        strip_rates(member, r)
    return rows


def totals(rows):
    known = sum(Decimal(r["amount"]) for r in rows if r.get("amount") is not None)
    return {"count": len(rows), "known_total": money(known), "unknown_count": sum(1 for r in rows if r.get("amount") is None)}


# ---------------- API ----------------
class DecisionIn(BaseModel):
    action: str
    reason: str = ""
    amount: Optional[str] = None
    version: Optional[int] = None


class BatchItem(BaseModel):
    id: str
    version: int


class BatchIn(BaseModel):
    items: list[BatchItem]
    action: str
    reason: str = ""


class DupIn(BaseModel):
    resolution: str
    note: str
    match_ids: list[str]
    version: int


class RuleIn(BaseModel):
    code: str
    name: str
    service_type: str
    unit: str = "each"
    unit_price: Optional[str] = None
    vat_rate: Optional[str] = None
    tax_treatment: str = "standard"
    basis: str = "per_service"
    effective_from: str
    effective_to: Optional[str] = None
    account_ids: list[str] = []
    external_code: str = ""
    office_signed_off: bool = False


@router.get("/accounts/candidates")
async def list_candidates(status: str = "", cls: str = "", date: str = "", horse_id: str = "", outstanding: bool = False,
                          limit: int = 200, offset: int = 0, member: dict = Depends(require_perm("accounts.view"))):
    """Totals always cover the WHOLE selection (finance.totals_for); only the listed rows are paged."""
    q = {}
    if outstanding or cls == "outstanding":
        q["status"] = {"$in": OUTSTANDING}
    elif cls:
        if cls not in CLASSES:
            raise HTTPException(422, f"cls must be one of {', '.join(CLASSES)}")
        q["status"] = {"$in": CLASSES[cls]}
    elif status:
        q["status"] = {"$in": status.split(",")}
    if date:
        q["service_date"] = date
    if horse_id:
        q["horse_id"] = horse_id
    full = {"$and": [await finance.scope(member), q]}
    limit = max(1, min(limit, 500))
    cur = db.charge_candidates.find(full, {"_id": 0}).sort([("service_date", -1), ("id", 1)]).skip(max(0, offset)).limit(limit)
    rows = await decorate(member, await cur.to_list(limit))
    t = await finance.totals_for(member, q)
    return {"items": rows, "totals": {**t, "known_total": t["known_value"], "scope": "all dates" if not date else f"service date {date}"},
            "page": {"offset": offset, "limit": limit, "shown": len(rows), "total": t["count"], "more": offset + len(rows) < t["count"]},
            "yardman": finance.YARDMAN}


@router.get("/accounts/candidates/{cid}")
async def get_candidate(cid: str, member: dict = Depends(require_perm("accounts.view"))):
    c = await load_for(member, cid)
    (c,) = await decorate(member, [c])
    c["events"] = await find_all("events", {"id": {"$in": c.get("event_ids", [])}})
    src = c.get("source") or {}
    if src.get("message_id"):
        m = await db.messages.find_one({"id": src["message_id"]}, {"_id": 0})
        mine = m and await db.memberships.find_one({"channel_id": m["channel_id"], "user_id": member["user_id"]}, {"_id": 1})
        c["source_message"] = m if mine else ({"hidden": True, "text": "(message in a group you're not in)"} if m else None)
    if src.get("invoice_line_id"):
        c["invoice_line"] = await db.invoice_lines.find_one({"id": src["invoice_line_id"]}, {"_id": 0})
    c["rule"] = await db.charge_rules.find_one({"id": c.get("rule_id")}, {"_id": 0}) if has_perm(member, "rates.view") else None
    c["invoice_matches"] = await find_all("invoice_lines", {"matched_candidate_id": cid})
    return c


async def decide(member, cid, action, reason="", amount=None, version=None):
    rights = await get_config("decision_rights", DEFAULT_RIGHTS)
    if action not in rights.get(member["role"], []):
        raise HTTPException(403, f"{member['role']} cannot {action} charges")
    c = await load_for(member, cid)
    if version is None:
        raise HTTPException(428, "The charge's current version is required (reload and decide again)")
    if action in ("decline", "query", "defer") and not reason.strip():
        raise HTTPException(400, "A reason is required")
    ch, hist = {}, {"at": now_iso(), "by": member["user_id"], "action": action, "note": reason}
    if c["status"] in ("exported", "transfer_pending", "posted", "reconciled", "transfer_uncertain", "recorded_in_yardman_manual"):
        if action != "reverse":
            raise HTTPException(409, "Already exported or entered in Yardman — use adjustment/reversal, not overwrite")
    if action == "approve":
        if c.get("ready") is False:
            raise HTTPException(409, "This charge isn't fully linked to its activity yet — it can't be approved until processing completes")
        if c.get("dup_status") == "duplicate_after_merge":
            raise HTTPException(409, "Duplicate of another charge for the same work — review in Accounts")
        if c.get("amount") is None:
            raise HTTPException(409, "Amount unknown — amend with a confirmed amount first")
        if c.get("dup_status") in ("already_in_yardman", "possible_duplicate"):
            raise HTTPException(409, "Possible duplicate: resolve it first (Not a duplicate / Is a duplicate)")
        ch = {"status": "approved", "approved_at": now_iso(), "approved_by": member["user_id"]}
    elif action == "decline":
        ch = {"status": "rejected", "rejected_reason": reason}
    elif action == "query":
        ch = {"status": "queried", "query": reason}
    elif action == "defer":
        ch = {"status": "deferred"}
    elif action == "resolve_query":
        ch = {"status": "pending" if c.get("amount") is not None else "needs_information", "query_resolution": reason}
    elif action == "amend":
        if amount is None:
            raise HTTPException(400, "Amount required")
        hist["from"], hist["to"] = c.get("amount"), money(amount)
        ch = {"amount": money(amount), "status": "pending", "amended": True}
        if c["status"] == "approved":  # the earlier approval stays on record; the new amount needs a fresh approval
            ch["previous_approval"] = {"at": c.get("approved_at"), "by": c.get("approved_by"), "amount": c.get("amount")}
    elif action == "reverse":
        if c["status"] not in ("exported", "posted", "reconciled", "transfer_uncertain"):
            raise HTTPException(409, "Only exported/posted charges are reversed — decline or amend it instead")
        adj = base_doc(member["user_id"], **{k: c[k] for k in ("horse_id", "account_id", "service_code", "service_date", "quantity", "currency")},
                       share=c.get("share", "1"), rule_version=c.get("rule_version"),
                       idempotency_key=f"reversal|{cid}", idempotency_hash=sha256(f"reversal|{cid}".encode())[:20],
                       description=f"Reversal of {c['description']}", amount=money(-Decimal(c["amount"] or "0")), status="pending",
                       reverses_id=cid, event_ids=c.get("event_ids", []), source=c.get("source"), dup_status="ready", rule_id=c.get("rule_id"),
                       history=[hist])
        try:
            await db.charge_candidates.insert_one(adj)
        except DuplicateKeyError:
            raise HTTPException(409, "Reversal already exists")
        ch = {"status": "reversal_required", "reversal_id": adj["id"]}
    else:
        raise HTTPException(400, "Unknown action")
    q = {"id": cid, "version": version}
    doc = await db.charge_candidates.find_one_and_update(q, {"$set": {**ch, "updated_at": now_iso()}, "$inc": {"version": 1}, "$push": {"history": hist}},
                                                         projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        raise HTTPException(409, "Conflict: charge changed, reload")
    await audit(member["user_id"], f"charge.{action}", "charge_candidate", cid, {"reason": reason})
    if action == "query":
        for u in await find_all("users", {"role": "accounts", "active": {"$ne": False}}):
            await notify(u["user_id"], "Charge queried", f"{c['description']} {c['service_date']}: {reason}", "/accounts", kind="accounts")
    return doc


@router.post("/accounts/candidates/{cid}/decision")
async def api_decide(cid: str, body: DecisionIn, member: dict = Depends(require_perm("accounts.decide"))):
    return strip_rates(member, await decide(member, cid, body.action, body.reason, body.amount, body.version))


class ManualYmIn(BaseModel):
    reference: str = ""
    note: str = ""
    version: Optional[int] = None


@router.post("/accounts/candidates/{cid}/already-in-yardman")
async def mark_in_yardman(cid: str, body: ManualYmIn, member: dict = Depends(require_perm("accounts.manage"))):
    """Accounts reports this charge was already entered in Yardman by hand. Reported, NOT independently reconciled; blocks any transfer."""
    c = await load_for(member, cid)
    if body.version is None:
        raise HTTPException(428, "The charge's current version is required (reload and try again)")
    if c["status"] in ("exported", "transfer_pending", "posted", "reconciled", "transfer_uncertain", "rejected", "reversed", "converted"):
        raise HTTPException(409, f"Can't mark a {c['status']} charge")
    mark = {"by": member["user_id"], "at": now_iso(), "reference": body.reference.strip() or None, "note": body.note.strip() or None,
            "verification": "manually_reported_not_reconciled"}
    r = await db.charge_candidates.update_one({"id": cid, "version": body.version}, {"$set": {"status": "recorded_in_yardman_manual", "yardman_manual": mark, "previous_status": c["status"],
                                                                 "updated_at": now_iso()}, "$inc": {"version": 1},
                                                        "$push": {"history": {"at": now_iso(), "by": member["user_id"], "action": "marked_in_yardman_manually",
                                                                              "note": body.reference or body.note}}})
    if not r.modified_count:
        raise HTTPException(409, "Conflict: charge changed, reload")
    await audit(member["user_id"], "charge.yardman_manual", "charge_candidate", cid, mark)
    return strip_rates(member, await db.charge_candidates.find_one({"id": cid}, {"_id": 0}))



@router.post("/accounts/candidates/batch")
async def api_batch(body: BatchIn, member: dict = Depends(require_perm("accounts.decide"))):
    """Each charge is decided against the version the reviewer saw. Unchanged charges are saved; changed ones are reported back."""
    res = []
    for it in body.items:
        try:
            await decide(member, it.id, body.action, body.reason, version=it.version)
            res.append({"id": it.id, "ok": True})
        except HTTPException as e:
            res.append({"id": it.id, "ok": False, "conflict": e.status_code == 409 and "Conflict" in str(e.detail), "error": e.detail})
    return {"results": res, "saved": sum(1 for r in res if r["ok"]), "conflicts": [r["id"] for r in res if r.get("conflict")]}


@router.post("/accounts/candidates/{cid}/duplicate-resolution")
async def resolve_duplicate(cid: str, body: DupIn, member: dict = Depends(require_perm("accounts.decide"))):
    """Explicit, audited duplicate decision. The reviewer must name every flagged match they checked and give a note."""
    rights = await get_config("decision_rights", DEFAULT_RIGHTS)
    if "approve" not in rights.get(member["role"], []):
        raise HTTPException(403, f"{member['role']} cannot resolve duplicates")
    c = await load_for(member, cid)
    if c.get("dup_status") not in HELD_DUP:
        raise HTTPException(409, "This charge is not flagged as a possible duplicate")
    if body.resolution not in ("not_duplicate", "duplicate") or not body.note.strip():
        raise HTTPException(422, "Choose not_duplicate or duplicate and give a note")
    flagged = {m["id"] for m in c.get("dup_matches") or []}
    if set(body.match_ids) != flagged:
        raise HTTPException(422, {"detail": "Confirm every flagged match you checked", "flagged_match_ids": sorted(flagged)})
    if c["status"] not in OUTSTANDING + ["approved"]:
        raise HTTPException(409, f"Can't resolve a {c['status']} charge")
    rec = {"resolution": body.resolution, "note": body.note.strip(), "match_ids": sorted(flagged), "matches": c.get("dup_matches"),
           "by": member["user_id"], "at": now_iso(), "previous_dup_status": c.get("dup_status")}
    ch = {"dup_resolution": rec, "dup_status": "cleared_not_duplicate"}
    if body.resolution == "duplicate":
        ch = {"dup_resolution": rec, "dup_status": "confirmed_duplicate", "status": "rejected", "rejected_reason": f"Duplicate: {body.note.strip()}"}
    doc = await db.charge_candidates.find_one_and_update(
        {"id": cid, "version": body.version}, {"$set": {**ch, "updated_at": now_iso()}, "$inc": {"version": 1},
                                              "$push": {"history": {"at": now_iso(), "by": member["user_id"], "action": f"duplicate_{body.resolution}", "note": body.note}}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        raise HTTPException(409, "Conflict: charge changed, reload")
    await audit(member["user_id"], "charge.duplicate_resolution", "charge_candidate", cid, {k: rec[k] for k in ("resolution", "note", "match_ids")})
    return strip_rates(member, doc)


@router.post("/accounts/candidates/{cid}/recheck")
async def api_recheck(cid: str, member: dict = Depends(require_perm("accounts.manage"))):
    c = await load_for(member, cid)
    if c.get("dup_status") == "confirmed_duplicate":
        return {"dup_status": c["dup_status"], "dup_matches": c.get("dup_matches")}
    d = await dup_check(c)
    await db.charge_candidates.update_one({"id": cid}, {"$set": d})
    return d


@router.get("/accounts/rights")
async def rights(member: dict = Depends(require_perm("accounts.view"))):
    return {"rights": await get_config("decision_rights", DEFAULT_RIGHTS), "mine": (await get_config("decision_rights", DEFAULT_RIGHTS)).get(member["role"], [])}


BILLING_RULES = {"race_entry_fees": False}  # off until Accounts enables an approved rule (they may already be charged elsewhere)


@router.get("/accounts/billing-rules")
async def get_billing_rules(member: dict = Depends(require_perm("accounts.view"))):
    return {**BILLING_RULES, **await get_config("billing_rules", {})}


@router.post("/accounts/billing-rules")
async def set_billing_rules(body: dict, member: dict = Depends(require_perm("accounts.manage"))):
    cur = {**BILLING_RULES, **await get_config("billing_rules", {})}
    new = {**cur, **{k: bool(v) for k, v in body.items() if k in BILLING_RULES}}
    await set_config("billing_rules", new, member["user_id"])
    await audit(member["user_id"], "billing_rules.update", "config", "billing_rules", {"before": cur, "after": new})
    return new


@router.get("/accounts/rules")
async def list_rules(member: dict = Depends(require_perm("rates.view"))):
    return await find_all("charge_rules", {}, sort=[("code", 1), ("version", -1)])


@router.post("/accounts/rules")
async def create_rule(body: RuleIn, member: dict = Depends(require_perm("accounts.manage"))):
    prev = await db.charge_rules.find_one({"code": body.code, "status": "active", "account_ids": body.account_ids}, sort=[("version", -1)])
    ver = (prev or {}).get("version", 0) + 1
    if prev:
        await db.charge_rules.update_one({"id": prev["id"]}, {"$set": {"effective_to": body.effective_from, "superseded": True}})
    r = base_doc(member["user_id"], **body.model_dump(), status="active")
    r["version"] = ver
    r["unit_price"] = money(body.unit_price)
    await db.charge_rules.insert_one(r)
    await audit(member["user_id"], "rule.create", "charge_rule", r["id"], {"code": body.code, "version": ver})
    return clean(r)


@router.get("/accounts/owner-accounts")
async def owner_accounts(member: dict = Depends(require_perm("accounts.view"))):
    accs = await find_all("accounts", {})
    for a in accs:
        a["horses"] = await find_all("horse_owners", {"account_id": a["id"]})
    return accs


# ---------- Yardman adapter (MOCK test adapter, clearly labelled) ----------
async def yardman_state():
    return {"adapter": "MOCK TEST ADAPTER — not connected to Yardman", "verified_connection": False,
            "last_sync": await get_config("yardman_last_sync"), "snapshot_source": await get_config("yardman_snapshot_source", "none"),
            "simulate_timeout": await get_config("yardman_mock_timeout", False), "stale_hours": STALE_HOURS,
            "automatic_posting": "BLOCKED — no verified read/write access to Yardman"}


def _stale(last):
    return not last or parse_dt(last) < now_dt() - timedelta(hours=STALE_HOURS)


@router.get("/yardman/status")
async def ym_status(member: dict = Depends(require_perm("accounts.view"))):
    st = await yardman_state()
    st["stale"] = _stale(st["last_sync"])
    st["snapshot_count"] = await db.external_transactions.count_documents({})
    st["mock_transactions"] = await find_all("yardman_mock_transactions", {}, sort=[("service_date", -1)], limit=100)
    return st


@router.post("/yardman/mock/sync")
async def ym_sync(member: dict = Depends(require_perm("accounts.manage"))):
    rows = await find_all("yardman_mock_transactions", {})
    await db.external_transactions.delete_many({})
    if rows:
        await db.external_transactions.insert_many([{**r, "source": "mock_adapter"} for r in rows])
    await set_config("yardman_last_sync", now_iso(), member["user_id"])
    await set_config("yardman_snapshot_source", "mock_adapter", member["user_id"])
    for c in await find_all("charge_candidates", {"status": {"$in": OUTSTANDING + ["approved"]}}):
        await db.charge_candidates.update_one({"id": c["id"]}, {"$set": await dup_check(c)})
    return {"synced": len(rows)}


@router.post("/yardman/mock/transactions")
async def ym_add(body: dict, member: dict = Depends(require_perm("accounts.manage"))):
    t = {"id": uid(), "external_id": body.get("external_id") or f"YM-{uid()[:8]}", "horse_id": body["horse_id"],
         "account_id": body.get("account_id"), "service_code": body["service_code"], "service_date": body["service_date"],
         "quantity": str(body.get("quantity", "1")), "amount": money(body.get("amount")), "reference": body.get("reference", ""),
         "entered_by": body.get("entered_by", "manual entry (office)"), "created_at": now_iso(), "label": "MOCK"}
    await db.yardman_mock_transactions.insert_one(t)
    return clean(t)


@router.post("/yardman/mock/config")
async def ym_cfg(body: dict, member: dict = Depends(require_perm("accounts.manage"))):
    await set_config("yardman_mock_timeout", bool(body.get("simulate_timeout")), member["user_id"])
    return await yardman_state()


@router.post("/yardman/import-transactions")
async def ym_csv(file: UploadFile = File(...), member: dict = Depends(require_perm("accounts.manage"))):
    raw = await file.read()
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    errors, docs = [], []
    for i, r in enumerate(rows, 2):
        if not r.get("horse_id") or not r.get("service_code") or not r.get("service_date"):
            errors.append({"row": i, "error": "horse_id, service_code, service_date required"})
            continue
        docs.append({"id": uid(), "external_id": r.get("external_id"), "horse_id": r["horse_id"], "account_id": r.get("account_id") or None,
                     "service_code": r["service_code"], "service_date": r["service_date"], "quantity": r.get("quantity", "1"),
                     "amount": money(r.get("amount")), "reference": r.get("reference", ""), "source": "csv_export", "entered_by": r.get("entered_by", "")})
    if errors:
        return {"ok": False, "errors": errors}
    await db.external_transactions.delete_many({})
    if docs:
        await db.external_transactions.insert_many(docs)
    await set_config("yardman_last_sync", now_iso(), member["user_id"])
    await set_config("yardman_snapshot_source", f"csv:{sha256(raw)[:12]}", member["user_id"])
    return {"ok": True, "imported": len(docs)}


# ---------- export batches ----------
@router.post("/accounts/exports")
async def create_export(body: dict, member: dict = Depends(require_perm("accounts.manage"))):
    st = await yardman_state()
    if _stale(st["last_sync"]):
        raise HTTPException(409, "Yardman transaction snapshot is stale or missing — sync or import a current Yardman export before exporting")
    ids = body.get("ids") or [c["id"] for c in await find_all("charge_candidates", {"status": "approved"})]
    batch_id = body.get("batch_id") or uid()
    existing = await db.export_batches.find_one({"id": batch_id}, {"_id": 0})
    if existing:
        return existing  # retry is idempotent
    locked, blocked = [], []
    for cid in ids:
        c = await db.charge_candidates.find_one({"id": cid, "status": "approved"}, {"_id": 0})
        if not c:
            continue
        d = await dup_check(c)
        if d["dup_status"] == "already_in_yardman":
            await db.charge_candidates.update_one({"id": cid}, {"$set": {**d, "status": "needs_information", "note": "Found in Yardman at pre-export recheck"}})
            blocked.append({"id": cid, "reason": "already in Yardman"})
            continue
        got = await db.charge_candidates.find_one_and_update({"id": cid, "status": "approved", "export_batch_id": None},
                                                             {"$set": {"status": "transfer_pending", "export_batch_id": batch_id, **d}}, projection={"_id": 0})
        if got:
            locked.append(got)
    if not locked:
        raise HTTPException(409, "Nothing to export" + (f" — {len(blocked)} blocked as already in Yardman" if blocked else " — no approved charges"))
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["reference", "horse_id", "account_id", "service_code", "service_date", "quantity", "amount", "currency", "description"])
    for c in locked:
        w.writerow([c["idempotency_hash"], c["horse_id"], c.get("account_id") or "", c["service_code"], c["service_date"], c["quantity"],
                    c["amount"], c["currency"], c["description"]])
    data = out.getvalue()
    b = {"id": batch_id, "created_at": now_iso(), "created_by": member["user_id"], "item_ids": [c["id"] for c in locked],
         "blocked": blocked, "checksum": sha256(data.encode()), "csv": data, "status": "exported_pending_reconciliation",
         "total": money(sum(Decimal(c["amount"]) for c in locked)) if locked else "0.00"}
    await db.export_batches.insert_one(b)
    await db.charge_candidates.update_many({"export_batch_id": batch_id}, {"$set": {"status": "exported", "exported_at": now_iso()}})
    await audit(member["user_id"], "export.create", "export_batch", batch_id, {"count": len(locked)})
    return clean(b)


@router.get("/accounts/exports")
async def list_exports(member: dict = Depends(require_perm("accounts.manage"))):
    return await find_all("export_batches", {}, sort=[("created_at", -1)], proj={"_id": 0, "csv": 0})


@router.get("/accounts/exports/{bid}/csv")
async def export_csv(bid: str, member: dict = Depends(require_perm("accounts.manage"))):
    b = await db.export_batches.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Not found")
    await audit(member["user_id"], "export.download", "export_batch", bid)
    return Response(b["csv"], media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=yardapp-export-{bid[:8]}.csv"})


@router.post("/yardman/mock/post/{bid}")
async def ym_post(bid: str, member: dict = Depends(require_perm("accounts.manage"))):
    """MOCK adapter posting: uses unique reference as external idempotency key."""
    b = await db.export_batches.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Not found")
    if b["status"] == "transfer_uncertain":
        raise HTTPException(409, "Previous attempt timed out with uncertain result — reconcile before retrying")
    if await get_config("yardman_mock_timeout", False):
        await db.export_batches.update_one({"id": bid}, {"$set": {"status": "transfer_uncertain"}})
        await db.charge_candidates.update_many({"export_batch_id": bid}, {"$set": {"status": "transfer_uncertain"}})
        # half of the items actually landed: the uncertainty is real
        for c in (await find_all("charge_candidates", {"export_batch_id": bid}))[::2]:
            await _mock_insert(c, member)
        return {"status": "transfer_uncertain", "label": "MOCK"}
    posted = 0
    for c in await find_all("charge_candidates", {"export_batch_id": bid, "status": "exported"}):
        posted += await _mock_insert(c, member)
    await db.export_batches.update_one({"id": bid}, {"$set": {"status": "posted_pending_reconciliation"}})
    return {"posted": posted, "label": "MOCK"}


async def _mock_insert(c, member):
    if await db.yardman_mock_transactions.find_one({"reference": c["idempotency_hash"]}):
        return 0
    await db.yardman_mock_transactions.insert_one({"id": uid(), "external_id": f"YM-{uid()[:8]}", "horse_id": c["horse_id"], "account_id": c.get("account_id"),
                                                   "service_code": c["service_code"], "service_date": c["service_date"], "quantity": c["quantity"],
                                                   "amount": c["amount"], "reference": c["idempotency_hash"], "entered_by": f"YardApp mock post by {member['name']}",
                                                   "created_at": now_iso(), "label": "MOCK"})
    return 1


@router.post("/accounts/reconcile")
async def reconcile(member: dict = Depends(require_perm("accounts.manage"))):
    await ym_sync(member)
    snap = {x["reference"]: x for x in await find_all("external_transactions", {"reference": {"$ne": ""}})}
    rec, issues = 0, []
    for c in await find_all("charge_candidates", {"status": {"$in": ["exported", "transfer_uncertain"]}}):
        x = snap.get(c["idempotency_hash"])
        if x:
            await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"status": "reconciled", "external_id": x["external_id"],
                                                                            "posted_at": x.get("created_at"), "posted_by": x.get("entered_by")}})
            rec += 1
        else:
            issues.append({"id": c["id"], "issue": "Not found in Yardman snapshot"})
            if c["status"] == "transfer_uncertain":
                await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"status": "exported"}})
    for b in await find_all("export_batches", {"status": {"$in": ["transfer_uncertain", "posted_pending_reconciliation", "exported_pending_reconciliation"]}}):
        left = await db.charge_candidates.count_documents({"export_batch_id": b["id"], "status": {"$ne": "reconciled"}})
        await db.export_batches.update_one({"id": b["id"]}, {"$set": {"status": "reconciled" if left == 0 else "exported_pending_reconciliation"}})
    for i in issues:
        await db.reconciliation_issues.update_one({"candidate_id": i["id"]}, {"$set": {**i, "candidate_id": i["id"], "at": now_iso(), "open": True}}, upsert=True)
    await db.reconciliation_issues.update_many({"candidate_id": {"$nin": [i["id"] for i in issues]}}, {"$set": {"open": False}})
    return {"reconciled": rec, "issues": issues}


@router.get("/accounts/reports")
async def reports(group: str = "status", member: dict = Depends(require_perm("accounts.view"))):
    field = {"status": "$status", "horse": "$horse_id", "service": "$service_code", "date": "$service_date"}.get(group, "$status")
    sc = await finance.scope(member)
    rows = await db.charge_candidates.aggregate([{"$match": sc}, {"$group": {"_id": field, "count": {"$sum": 1},
                                                             "unknown": {"$sum": {"$cond": [{"$eq": ["$amount", None]}, 1, 0]}},
                                                             "amounts": {"$push": "$amount"}}}, {"$sort": {"_id": 1}}]).to_list(None)
    hs = await horses_by_id([r["_id"] for r in rows]) if group == "horse" else {}
    out = []
    for r in rows:
        tot = sum(Decimal(a) for a in r["amounts"] if a is not None)
        out.append({"key": hs.get(r["_id"], {}).get("name", r["_id"]), "count": r["count"], "unknown": r["unknown"],
                    "known_total": money(tot) if has_perm(member, "rates.view") else None})
    rejected = await find_all("charge_candidates", {**sc, "status": "rejected"}, limit=None, proj={"_id": 0, "id": 1, "description": 1, "rejected_reason": 1, "service_date": 1})
    return {"rows": out, "rejected": rejected}
