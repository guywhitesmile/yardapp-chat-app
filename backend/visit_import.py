"""Historical Chiropractor / Physio visit import (CSV or Excel): upload -> preview with column mapping -> horse matching (ambiguous names
need confirming) -> idempotent commit. Imported visits populate horse history and the last-seen date only: no appointments, no portal
rows, no Accounts items. Every record keeps its original date and provenance (file, sheet, row, who imported it)."""
import csv
import hashlib
import io
import re
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from core import db, now_iso, uid, find_all, require_perm, record_event, _norm

router = APIRouter(prefix="/api")
PROFESSIONS = {"chiropractor": "chiropractor", "chiro": "chiropractor", "chiropractic": "chiropractor", "physio": "physio",
               "physiotherapy": "physio", "physiotherapist": "physio"}
FIELDS = ("horse", "date", "profession", "findings", "professional", "notes")
MAX_ROWS = 5000


def parse_file(name: str, raw: bytes) -> tuple[list, list, str]:
    if name.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = [[c if c is not None else "" for c in r] for r in ws.iter_rows(values_only=True)]
        sheet = ws.title
    else:
        text = raw.decode("utf-8-sig", "replace")
        rows = list(csv.reader(io.StringIO(text)))
        sheet = None
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise HTTPException(422, "The file is empty")
    head = [str(c).strip() or f"Column {i + 1}" for i, c in enumerate(rows[0])]
    body = [{head[i]: (v.isoformat() if isinstance(v, (datetime, date)) else str(v).strip()) for i, v in enumerate(r[:len(head)])} for r in rows[1:MAX_ROWS + 1]]
    return head, body, sheet


def parse_date(v: str) -> str | None:
    v = (v or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(T.*)?", v):
        return v[:10]
    for f in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(v, f).date().isoformat()
        except ValueError:
            pass
    if re.fullmatch(r"\d{5}(\.0)?", v):  # an Excel serial date
        return (date(1899, 12, 30) + timedelta(days=int(float(v)))).isoformat()
    return None


async def _roster():
    hs = await find_all("horses", {}, proj={"_id": 0, "id": 1, "name": 1, "stable_name": 1, "aliases": 1, "hri_id": 1, "status": 1}, limit=10000)
    idx = {}
    for h in hs:
        for lab in [h["name"], h.get("stable_name"), h.get("hri_id"), *(h.get("aliases") or [])]:
            if lab:
                idx.setdefault(_norm(str(lab)), {})[h["id"]] = h
    return idx


def _key(prof: str, hid: str, day: str, findings: str) -> str:
    return hashlib.sha256(f"{prof}|{hid}|{day}|{_norm(findings or '')}".encode()).hexdigest()[:32]


@router.post("/imports/visits/preview")
async def preview(file: UploadFile = File(...), member: dict = Depends(require_perm("import.visits"))):
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(413, "File too large")
    head, rows, sheet = parse_file(file.filename or "", raw)
    b = {"id": uid(), "filename": file.filename, "sheet": sheet, "sha256": hashlib.sha256(raw).hexdigest(), "headers": head, "rows": rows,
         "created_by": member["user_id"], "created_by_name": member.get("name"), "created_at": now_iso(), "status": "preview"}
    await db.visit_import_batches.insert_one(b)
    guess = {f: next((h for h in head if f in _norm(h) or (f == "horse" and "name" in _norm(h)) or (f == "findings" and ("finding" in _norm(h) or "treatment" in _norm(h)))), None) for f in FIELDS}
    return {"id": b["id"], "headers": head, "sample": rows[:20], "rows": len(rows), "suggested_mapping": guess}


class MatchIn(BaseModel):
    mapping: dict
    profession: str | None = None  # used when the file has no profession column
    confirmations: dict = {}  # row number -> horse id, for ambiguous or unmatched names


async def _match(bid: str, body: MatchIn) -> tuple[dict, list]:
    b = await db.visit_import_batches.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Import not found")
    m = body.mapping
    if not m.get("horse") or not m.get("date") or not (m.get("profession") or body.profession in ("chiropractor", "physio")):
        raise HTTPException(422, "Map the horse and date columns, and the profession column or a profession for the whole file")
    idx = await _roster()
    out = []
    for i, r in enumerate(b["rows"], start=2):  # row numbers as in the spreadsheet (row 1 = headings)
        name, day = r.get(m["horse"], ""), parse_date(r.get(m["date"], ""))
        prof = PROFESSIONS.get(_norm(r.get(m["profession"], ""))) if m.get("profession") else body.profession
        cands = idx.get(_norm(name), {})
        conf = body.confirmations.get(str(i))
        hid = conf if conf else (next(iter(cands)) if len(cands) == 1 else None)
        if conf and not await db.horses.find_one({"id": conf}, {"_id": 1}):
            hid = None
        status = "ok" if hid and day and prof else ("invalid_date" if not day else "unknown_profession" if not prof else "ambiguous" if len(cands) > 1 else "unmatched")
        out.append({"row": i, "horse_text": name, "horse_id": hid, "candidates": [{"id": h["id"], "name": h["name"], "status": h.get("status")} for h in cands.values()] if len(cands) > 1 else [],
                    "date": day, "profession": prof, "findings": r.get(m.get("findings") or "", "")[:2000], "professional": r.get(m.get("professional") or "", "")[:120],
                    "notes": r.get(m.get("notes") or "", "")[:2000], "status": status})
    return b, out


@router.post("/imports/visits/{bid}/match")
async def match(bid: str, body: MatchIn, member: dict = Depends(require_perm("import.visits"))):
    _, rows = await _match(bid, body)
    for r in rows:
        r["duplicate"] = bool(r["status"] == "ok" and await db.professional_history.find_one({"key": _key(r["profession"], r["horse_id"], r["date"], r["findings"])}, {"_id": 1}))
    return {"rows": rows, "ready": sum(1 for r in rows if r["status"] == "ok" and not r["duplicate"]), "needs_attention": sum(1 for r in rows if r["status"] != "ok")}


@router.post("/imports/visits/{bid}/commit")
async def commit(bid: str, body: MatchIn, member: dict = Depends(require_perm("import.visits"))):
    """Only rows that resolve to one horse, a valid date and a profession are imported; the rest are reported back, never guessed."""
    b, rows = await _match(bid, body)
    created = dup = 0
    for r in rows:
        if r["status"] != "ok":
            continue
        key = _key(r["profession"], r["horse_id"], r["date"], r["findings"])
        doc = {"id": uid(), "key": key, "profession": r["profession"], "horse_id": r["horse_id"], "date": r["date"], "findings": r["findings"] or None,
               "professional": r["professional"] or None, "notes": r["notes"] or None, "kind": "historical_import",
               "provenance": {"batch_id": bid, "file": b["filename"], "sha256": b["sha256"], "sheet": b.get("sheet"), "row": r["row"], "horse_text": r["horse_text"],
                              "imported_by": member.get("name"), "imported_at": now_iso()}}
        res = await db.professional_history.update_one({"key": key}, {"$setOnInsert": doc}, upsert=True)  # importing the same visit again changes nothing
        if not res.upserted_id:
            dup += 1
            continue
        created += 1
        word = "Chiropractor" if r["profession"] == "chiropractor" else "Physio"
        await record_event(member["user_id"], f"{r['profession']}.historical", [r["horse_id"]], f"{r['date']}T12:00:00+00:00",
                           f"{word} visit (imported history){': ' + r['findings'] if r['findings'] else ''}" + (f" — {r['professional']}" if r["professional"] else ""),
                           ref={"collection": "professional_history", "id": doc["id"]}, status="imported", idem_key=f"visit_import|{key}",
                           data={"provenance": doc["provenance"]})
    await db.visit_import_batches.update_one({"id": bid}, {"$set": {"status": "committed", "committed_at": now_iso(), "created": created, "duplicates": dup}})
    return {"created": created, "duplicates": dup, "skipped": [r for r in rows if r["status"] != "ok"]}


@router.get("/imports/visits")
async def batches(member: dict = Depends(require_perm("import.visits"))):
    return await find_all("visit_import_batches", {}, proj={"_id": 0, "rows": 0}, sort=[("created_at", -1)], limit=50)
