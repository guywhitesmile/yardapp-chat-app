"""Structured chat messages: horse data entered once in the chat, posted as a compact list, and saved as records
directly (never sent through AI interpretation, so no duplicate records)."""
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator

from core import db, uid, now_iso, find_all, active_member, allowed_horse_ids, clean, log, local_date, record_event, today_local

router = APIRouter(prefix="/api")

TYPES = {
    "peptizole": {"label": "Peptizole", "fields": "dates"},
    "antepsin": {"label": "Antepsin", "fields": "dates"},
    "oats_left": {"label": "Left their oats behind", "fields": "oats"},
    "temperatures": {"label": "Temperatures", "fields": "temperature"},
    "antibiotics": {"label": "Antibiotics", "fields": "dates"},
    "leavers": {"label": "Leavers", "fields": "leavers"},
    "going_racing": {"label": "Going Racing", "fields": "racing"},
}
LEFT = ["1/2", "1", "2", "3"]  # scoops of feed left
# The one definition of where each chat category lives (Dailies group key → horse record section). Every screen reads this.
SECTION = {"peptizole": "medication", "antepsin": "medication", "antibiotics": "medication", "other_medication": "medication",
           "vet_board": "veterinary", "stomach_scope": "veterinary",
           "temperatures": "health", "weights": "health", "oats_left": "health", "leavers": "health", "bandages": "health", "trot_up": "health",
           "clipping": "care", "farrier": "care", "chiropractor": "care", "physio": "care", "going_racing": "racing"}


async def annotate(hid: str, records: list[dict]) -> None:
    """Stamp each record with its chat category and section, found by identity (record id or message:item), never by its wording."""
    ents = await find_all("structured_entries", {"horse_id": hid}, proj={"_id": 0, "id": 1, "type": 1, "record": 1}, limit=50000)
    by_key = {e["id"]: e["type"] for e in ents}
    by_rec = {(e.get("record") or {}).get("id"): e["type"] for e in ents if (e.get("record") or {}).get("id")}
    for r in records:
        s = r.get("source") or {}
        t = (r.get("structured_type") or by_rec.get(r.get("id")) or next((by_rec[x["id"]] for x in r.get("links") or [] if x.get("id") in by_rec), None)
             or by_key.get(f"{s.get('message_id')}:{s.get('item_idx')}") or by_key.get(r.get("id")))  # a structured entry itself (bandages, trot-ups)
        if t in SECTION:
            r["structured_type"], r["section"] = t, SECTION[t]


def scoops(a: str) -> str:
    return f"{a} scoop{'s' if a in ('2', '3') else ''}"

from structured_forms import FORMS, kind_of, visible, summary  # noqa: E402
TYPES.update({k: {"label": v["label"], "fields": "form"} for k, v in FORMS.items()})
DEFAULT_TOP = ["peptizole", "antepsin", "oats_left", "temperatures"]


class EntryIn(BaseModel):
    horse_id: str
    start_date: Optional[str] = None
    last_date: Optional[str] = None
    temperature: Optional[float] = None
    note: Optional[str] = None
    values: Optional[dict] = None
    race_date: Optional[str] = None  # Peptizole worked back from a race: off 4 days before
    days: Optional[int] = None
    antepsin_start: Optional[str] = None  # the corresponding Antepsin course for the same horse, in the same message
    antepsin_last: Optional[str] = None
    product: Optional[str] = None  # Antibiotics: which one
    amount_left: Optional[str] = None  # Leavers: scoops left
    racecourse: Optional[str] = None  # Going Racing
    staff_ids: Optional[list[str]] = None
    driver_id: Optional[str] = None  # Going Racing: the planned driver (optional, an active Driver-role employee)

    @field_validator("note")
    @classmethod
    def _n(cls, v):
        v = " ".join((v or "").split())
        if len(v) > 200:
            raise ValueError("note is longer than 200 characters")
        return v or None

    @field_validator("start_date", "last_date")
    @classmethod
    def _d(cls, v):
        if v:
            date.fromisoformat(v)
        return v


class StructuredIn(BaseModel):
    client_id: str
    type: str
    entries: list[EntryIn]
    client_created_at: Optional[str] = None


def _dm(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}"


def _line(t: str, name: str, e: dict) -> str:
    f = TYPES[t]["fields"]
    if f == "form":
        s = f"{name} — {summary(t, e['values'])}"
        return f"{s} — {e['note']}" if e.get("note") else s
    if f == "oats":  # amount optional ("unknown" is allowed), as scoops or a short custom amount
        v = e.get("values") or {}
        bits = [f"left {scoops(v['amount_left']) if v['amount_left'] in LEFT else v['amount_left']}" if v.get("amount_left") else "amount not known"]
        if v.get("temperature_c") is not None:
            bits.append(f"{v['temperature_c']:g}°")
        s = f"{name} — {' · '.join(bits)}"
        return f"{s} — {e['note']}" if e.get("note") else s
    if f == "leavers":
        v = e["values"]
        s = f"{name} — left {scoops(v['amount_left'])}" + (f" · {v['temperature_c']:g}°" if v.get("temperature_c") is not None else "")
        return f"{s} — {e['note']}" if e.get("note") else s
    if f == "racing":
        s = f"{name} — {e['values']['racecourse']} {_dm(e['values']['race_date'])}" + (f" — driver {e['values']['driver']['name']}" if e['values'].get('driver') else "")
        return f"{s} — {e['note']}" if e.get("note") else s
    to = lambda d: f"to {_dm(d)}" if d else "onwards, until stopped"  # noqa: E731
    s = f"{name} — {_dm(e['start_date'])} {to(e['last_date'])}" if f == "dates" else f"{name} — {e['temperature']:g}°" if f == "temperature" else name
    if e.get("product"):
        s = f"{name} — {e['product']} {_dm(e['start_date'])} {to(e['last_date'])}"
    if f == "dates" and e.get("antepsin_start"):
        s += f" · Antepsin {_dm(e['antepsin_start'])} to {_dm(e['antepsin_last'])}"
    if f == "dates" and e.get("race_date"):
        s += f" · race {_dm(e['race_date'])}"
    return f"{s} — {e['note']}" if e.get("note") else s


def _form_values(t: str, name: str, raw: dict) -> dict:
    """Keep only the fields shown for the chosen answers; required ones must be filled. Only a field's stated default (the
    normal instruction status) is ever filled in for the user."""
    vals = {}
    for f in FORMS[t]["fields"]:
        if not visible(f, vals):
            continue
        v = raw.get(f["k"])
        v = " ".join(str(v).split()) if isinstance(v, str) else v
        if v in (None, "") and f.get("default"):  # posting an instruction is the request itself (e.g. Vet Board -> Requested); changed only under Add details
            v = f["default"]
        if v in (None, "") and f.get("hidden") and f["kind"] == "date" and f.get("req"):  # a date not asked for is the day it is posted
            v = today_local()
        if v in (None, ""):
            if f.get("req"):
                raise HTTPException(422, f"{name}: {(f['label'] or 'choose an option').lower()} is required")
            continue
        if f["kind"] == "chips" and v not in f["options"] + f.get("legacy", []):
            raise HTTPException(422, f"{name}: choose a {f['label'].lower() or 'option'} from the list")
        if f["kind"] == "date":
            try:
                date.fromisoformat(v)
            except (TypeError, ValueError):
                raise HTTPException(422, f"{name}: {f['label'].lower()} is not a date")
            if f.get("after") and vals.get(f["after"]) and v < vals[f["after"]]:
                raise HTTPException(422, f"{name}: last day is before the start date")
        if f["kind"] == "number":
            try:
                v = round(float(str(v).replace(",", ".")), 1)
            except ValueError:
                raise HTTPException(422, f"{name}: {f['label'].lower()} must be a number")
            if not f["min"] <= v <= f["max"]:
                raise HTTPException(422, f"{name}: {f['label'].lower()} must be {f['min']}–{f['max']}")
        if f["kind"] in ("text", "product") and (not isinstance(v, str) or len(v) > 120):
            raise HTTPException(422, f"{name}: {f['label'].lower()} must be text of up to 120 characters")
        vals[f["k"]] = v
    chips = {f["k"] for f in FORMS[t]["fields"] if f["kind"] == "chips"}
    vals["kind"] = kind_of({k: v for k, v in vals.items() if k in chips})  # only the chosen options decide it, never free text
    return vals


async def _already(coll: str, src: dict, **extra) -> dict | None:
    """A repeated save (retry after a crash) finds the record it already wrote instead of writing a second one."""
    return await db[coll].find_one({"source.message_id": src["message_id"], "source.item_idx": src["item_idx"], **extra}, {"_id": 0, "id": 1})


async def _record_form(member, t: str, entry: dict, i: int, src: dict) -> dict:
    v, at, hid = entry["values"], src["at"], entry["horse_id"]
    day = v.get("date") or v.get("start") or local_date(at)
    when = at if day == local_date(at) else f"{day}T12:00:00+00:00"
    line = f"{FORMS[t]['label']}: {summary(t, v)}" + (f" — {entry['note']}" if entry.get("note") else "")
    if t == "weights" and v.get("kg") is not None:
        from treatments import add_measurement
        r = await add_measurement(member, {"horse_id": hid, "type": "weight", "value": str(v["kg"]), "unit": "kg", "occurred_at": when, "occurred_precision": "time" if when == at else "date",
                                           "occurred_date": day, "client_id": f"structured|{src['message_id']}|{i}", "notes": entry.get("note")}, src)
        return {"collection": "measurements", "id": r["id"]}
    if t == "other_medication":
        from treatments import create_instruction
        ins = await _already("treatment_instructions", src) or await create_instruction(member, {"horse_id": hid, "product": v["product"], "start_date": v["start"], "end_date": v.get("last"), "dose": v.get("dose"),
                                                "frequency": v.get("frequency"), "reported_status": v["status"], "notes": entry.get("note"),
                                                "reason": f"Reported in chat as '{v['status']}' (structured message); not a record of administration"}, src)
        import meds
        if v["status"] in ("Instructed", "Started", "Given"):  # a tick list in Dailies (open until stopped if no last day); an unclear frequency shows as needing clarification
            await meds.attach(member, ins["id"], "other")
        elif v["status"] in ("Stopped", "On hold", "Finished"):  # stops the horse's running course of the same product (future days only)
            import meds
            await meds.stop_from_chat(member, hid, v["product"], v["status"], v.get("start") or local_date(at), src)
        return {"collection": "treatment_instructions", "id": ins["id"]}
    # everything else is kept as the structured entry itself, shown in its horse record section (no tasks, no charges)
    # (each record is checked on its own, so a retry after an interruption writes whatever is still missing)
    if not await _already("events", src, type=f"structured.{t}"):
        await record_event(member["user_id"], f"structured.{t}", [hid], when, line, ref={"collection": "structured_entries", "type": t}, source=src,
                           status={"instruction": "planned", "reported_completed": "completed"}.get(v["kind"], "observed"))
    cat = "vet" if FORMS[t].get("section") == "veterinary" else {"farrier": "farriery", "clipping": "clipping", "chiropractor": "chiropractor", "physio": "physio"}.get(t)
    if not cat or await _already("plans", src) or await db.plans.find_one({"history.source.message_id": src["message_id"], "history.source.item_idx": src["item_idx"]}, {"_id": 1}):
        return {"collection": "structured_entries"}
    import ledger
    done, stop = _closes(t, v)
    if t == "stomach_scope" and v.get("mode") == "Record result" and v.get("result") == "Result pending":
        # performed, result to follow: the SAME open request shows Results pending everywhere (portal, Dailies, horse); nothing completes or is charged
        found = await _open_matches(t, hid, v, day, False)
        if len(found) == 1:
            import portals
            await portals.pending_from_chat("vet", found[0]["id"], member, entry.get("note"), src)
            return {"collection": "plans", "id": found[0]["id"], "linked": True, "pending": True}
        return {"collection": "structured_entries"}
    if done or stop:  # a completion, result, cancellation or postponement belongs to the open request for this same work, not a new activity
        found = await _open_matches(t, hid, v, day, done)
        open_ = found[0] if len(found) == 1 else None
        if len(found) > 1:  # two open requests appeared after the check: nothing is changed, the report stays as the chat entry
            await record_event(member["user_id"], "structured.ambiguous", [hid], when, line, source=src, status="observed")
            return {"collection": "structured_entries"}
        if open_:
            new = "reported_completed" if done else "cancelled"
            res = summary(t, v) if t == "stomach_scope" else (v.get("details") or None) if t == "vet_board" and done else None
            h = {"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "from": "planned", "to": new, "status_text": v.get("status") or v.get("mode"),
                 "result": res, "source": {k: src.get(k) for k in ("message_id", "channel_id", "item_idx")}, "note": entry.get("note")}
            upd = {"status": new, "updated_at": now_iso(), **({"result": res} if res else {}), **({"completed_date": day} if done else {"cancel_reason": v.get("status")})}
            await db.plans.update_one({"id": open_["id"]}, {"$set": upd, "$push": {"history": h}, "$inc": {"version": 1}})
            oid = await ledger.sync(member["user_id"], "plans", {**open_, **upd}, src)
            if not done:  # the horse record shows why: cancelled or postponed, the reason given, by whom
                st_txt = v.get("status") or "Cancelled"
                await db.operations.update_one({"id": oid}, {"$push": {"outcomes": {"action": "postpone" if "postpon" in st_txt.lower() else "cancel", "reason": entry.get("note") or st_txt,
                                                                               "by_name": member.get("name"), "at": now_iso(), "horse_ids": [hid], "source": h["source"]}}})
            return {"collection": "plans", "id": open_["id"], "linked": True}
        if stop or (t == "stomach_scope" and v.get("mode") == "Record result"):
            return {"collection": "structured_entries"}  # nothing open to cancel / a finding (or pending result) with no request: kept as the entry itself
    if v["kind"] in ("instruction", "reported_completed"):  # shows in Dailies and the Vet / Farrier / Clipper portal for its day
        done = v["kind"] == "reported_completed"
        what = " · ".join(str(x) for k, x in v.items() if k not in ("date", "status", "kind", "note", "mode") and isinstance(x, (str, int, float)) and str(x).strip() and x != "Not specified")
        if t == "clipping":
            what = " · ".join([f"{v['clip']} clip" if v.get("clip") else "Clipping"] + ([f"Sedation: {v['sedation']}"] if v.get("sedation") not in (None, "", "Not specified") else []))
        doc = {"id": uid(), "kind": "plans", "subtype": "instruction", "category": cat, "form": t, "horse_ids": [hid], "horse_id": hid, "text": what or FORMS[t]["label"], "notes": entry.get("note"),
               "status": "reported_completed" if done else "planned", "planned_for": day, "planned_date": day, "occurred_date": day, "occurred_precision": "date",
               "occurred_at": when, "created_at": now_iso(), "updated_at": now_iso(), "created_by": member["user_id"], "version": 1, "source": src,
               # work reported done in Chats shows as done in the portal (never a tickable open job)
               "history": [{"at": now_iso(), "by": member["user_id"], "by_name": member.get("name"), "from": None, "to": "reported_completed", "status_text": v.get("status"),
                            "source": {k: src.get(k) for k in ("message_id", "channel_id", "item_idx")}, "note": entry.get("note")}] if done else [],
               "ident": {k: v.get(k) for k in IDENT.get(t, ()) if not _blank(v.get(k))} if t in IDENT else None,
               **({"completed_date": day} if done else {})}
        await db.plans.insert_one(doc)
        await ledger.sync(member["user_id"], "plans", doc, src)
    return {"collection": "structured_entries"}


def _race_plan(t: str, name: str, e) -> dict:
    """Race date and corresponding Antepsin (Peptizole only), re-checked here so a wrong date can never be saved:
    Peptizole stops 4 days before the race and runs `days` days up to then; Antepsin starts 3 days after Peptizole and ends the day before the race."""
    out = {}
    if t != "peptizole":
        if e.race_date or e.antepsin_start or e.antepsin_last:
            raise HTTPException(422, "Race dates and a linked Antepsin course only apply to Peptizole")
        return out
    try:
        s, l = date.fromisoformat(e.start_date), date.fromisoformat(e.last_date)
        race = date.fromisoformat(e.race_date) if e.race_date else None
        a_s = date.fromisoformat(e.antepsin_start) if e.antepsin_start else None
        a_l = date.fromisoformat(e.antepsin_last) if e.antepsin_last else None
    except ValueError:
        raise HTTPException(422, f"{name}: a date is not valid")
    if race:
        if not e.days or not 1 <= e.days <= 16:
            raise HTTPException(422, f"{name}: choose 1–16 days of Peptizole")
        if l != race - timedelta(days=4) or s != l - timedelta(days=e.days - 1):
            raise HTTPException(422, f"{name}: Peptizole dates don't match the race date — pick the race date again")
        out.update(race_date=race.isoformat(), days=e.days)
    if bool(a_s) != bool(a_l):
        raise HTTPException(422, f"{name}: Antepsin needs a start and a last date")
    if a_s:
        end = race - timedelta(days=1) if race else l + timedelta(days=3)
        if a_s != s + timedelta(days=3) or a_l != end:
            raise HTTPException(422, f"{name}: Antepsin dates don't match the Peptizole course — add it again")
        out.update(antepsin_start=a_s.isoformat(), antepsin_last=a_l.isoformat())
    return out


# which answers name the piece of work, so a completion / cancellation only ever closes that same work
IDENT = {"vet_board": ("procedure", "xray_of"), "farrier": ("activity", "feet"), "clipping": ("clip",)}
INACTIVE = ("departed", "left", "archived")
_blank = lambda x: x in (None, "", "Not specified")  # noqa: E731


def _same_work(t: str, plan: dict, v: dict) -> bool:
    first = (plan.get("text") or "").split(" · ")[0].strip()
    if t == "stomach_scope":
        return plan.get("form") == "stomach_scope" or first.lower() == "stomach scope"
    keys = IDENT.get(t, ())
    if not keys:
        return plan.get("form") in (t, None)
    pv = plan.get("ident")
    if pv is None:  # a request from before work identities were stored: its procedure / service is the first part of its text
        pv = {keys[0]: first.removesuffix(" clip") if t == "clipping" else first}
    return all(_blank(pv.get(k)) or _blank(v.get(k)) or str(pv[k]).lower() == str(v[k]).lower() for k in keys)


def _closes(t: str, v: dict) -> tuple[bool, bool]:
    """(completes, stops) for an entry. A stomach scope 'Result pending' completes nothing: the request stays open."""
    done = v["kind"] == "reported_completed" or (t == "stomach_scope" and v.get("mode") == "Record result" and v.get("result") != "Result pending")
    return done, v.get("status") in ("Cancelled", "Postponed")


async def _open_matches(t: str, hid: str, v: dict, day: str, done: bool) -> list[dict]:
    cat = "vet" if FORMS[t].get("section") == "veterinary" else {"farrier": "farriery", "clipping": "clipping", "chiropractor": "chiropractor", "physio": "physio"}.get(t)
    if not cat:
        return []
    from datetime import timedelta
    q = {"horse_id": hid, "category": cat, "form": {"$in": [t, None]}, "status": "planned", "withdrawn": {"$ne": True},
         "planned_date": {"$lte": day} if done else {"$gte": (date.fromisoformat(day) - timedelta(days=30)).isoformat()}}
    return [p for p in await db.plans.find(q, {"_id": 0}).sort("planned_date", -1).to_list(50) if _same_work(t, p, v)]


async def _guard_work(t: str, h: dict, v: dict):
    """The same rules as the portals, whichever way the work is reported."""
    done, stop = _closes(t, v)
    if t == "vet_board" and done and not (v.get("details") or "").strip():
        import portals
        if portals._needs_result("vet", {"text": v.get("procedure"), "form": t}, await portals.results_rules()):
            raise HTTPException(422, f"{h['name']}: {v['procedure']} needs its findings before it can be recorded as completed — type them in Details, or post it as Requested for the vet")
    if done or stop:
        day = v.get("date") or local_date(now_iso())
        n = len(await _open_matches(t, h["id"], v, day, done))
        if n > 1:  # never guess which one is meant
            what = v.get("procedure") or v.get("activity") or v.get("clip") or FORMS[t]["label"]
            raise HTTPException(409, f"{h['name']} has {n} open {what} requests — complete or cancel the right one in the portal (or Dailies) instead")


async def _validate(member, body: StructuredIn) -> list[dict]:
    if body.type not in TYPES:
        raise HTTPException(400, "Unknown input type")
    if not body.entries or len(body.entries) > 60:
        raise HTTPException(422, "Add between 1 and 60 horses")
    f = TYPES[body.type]["fields"]
    ids = [e.horse_id for e in body.entries]
    horses = {h["id"]: h for h in await find_all("horses", {"id": {"$in": ids}}, proj={"_id": 0, "id": 1, "name": 1, "status": 1, "merged_into": 1})}
    allowed = await allowed_horse_ids(member)
    out = []
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "A horse is in the list twice; remove the repeat")
    for e in body.entries:
        h = horses.get(e.horse_id)
        if not h or (allowed is not None and h["id"] not in allowed):
            raise HTTPException(422, "Select each horse from the list")  # a typed name never becomes a new horse
        if h.get("status") in INACTIVE or h.get("merged_into"):  # its history stays; nothing new is instructed or recorded for it here
            raise HTTPException(422, f"{h['name']} is no longer in the yard register ({'merged' if h.get('merged_into') else h['status']}) — choose a horse in the yard")
        if f == "dates":
            if not e.start_date or (not e.last_date and body.type != "antibiotics"):  # antibiotics may run until the vet stops them
                raise HTTPException(422, f"{h['name']}: start and last dates are required")
            if e.last_date and e.last_date < e.start_date:
                raise HTTPException(422, f"{h['name']}: last date is before start date")
            extra = _race_plan(body.type, h["name"], e)
            vals = {"start_date": e.start_date, "last_date": e.last_date, **extra}
            if body.type == "antibiotics":
                import meds
                if e.product not in meds.ANTIBIOTICS.values():
                    raise HTTPException(422, f"{h['name']}: choose the antibiotic")
                vals["product"] = e.product
            if e.note:
                vals["note"] = e.note
            out.append({"horse_id": h["id"], "horse_name": h["name"], "values": vals, "note": e.note, "start_date": e.start_date, "last_date": e.last_date,
                        **({"product": e.product} if body.type == "antibiotics" else {}),
                        **{k: extra[k] for k in ("race_date", "antepsin_start", "antepsin_last") if k in extra}})
            continue
        if f == "oats":
            amt = " ".join((e.amount_left or "").split())[:20] or None
            if e.temperature is not None and not 30 <= e.temperature <= 45:
                raise HTTPException(422, f"{h['name']}: enter a temperature in °C (30–45)")
            vals = {**({"amount_left": amt} if amt else {}), **({"temperature_c": round(e.temperature, 1)} if e.temperature is not None else {}), **({"note": e.note} if e.note else {})}
            out.append({"horse_id": h["id"], "horse_name": h["name"], "values": vals, "note": e.note})
            continue
        if f == "leavers":
            if e.amount_left not in LEFT:
                raise HTTPException(422, f"{h['name']}: choose the amount left")
            if e.temperature is not None and not 30 <= e.temperature <= 45:
                raise HTTPException(422, f"{h['name']}: enter a temperature in °C (30–45)")
            vals = {"amount_left": e.amount_left, **({"temperature_c": round(e.temperature, 1)} if e.temperature is not None else {}), **({"note": e.note} if e.note else {})}
            out.append({"horse_id": h["id"], "horse_name": h["name"], "values": vals, "note": e.note})
            continue
        if f == "racing":
            import portals
            try:
                date.fromisoformat(e.race_date or "")
            except ValueError:
                raise HTTPException(422, f"{h['name']}: choose the race date")
            if e.racecourse not in await portals.course_names():
                raise HTTPException(422, f"{h['name']}: choose the racecourse from the list")
            decl = await db.hri_declarations.find_one({"date": e.race_date, "racecourse": e.racecourse, "horse_id": h["id"], "active": True}, {"_id": 0, "race": 1, "off_time": 1, "race_name": 1, "reserve": 1})
            if not decl:  # only horses HRI shows as declared for that day and course
                raise HTTPException(422, f"{h['name']} is not declared at {e.racecourse} on that day in HRI")
            staff = await portals.staff_named(e.staff_ids or [])
            drv = await portals.driver_named(e.driver_id) if e.driver_id else None
            vals = {"race_date": e.race_date, "racecourse": e.racecourse, "staff": staff, **({"driver": drv} if drv else {}), **({"note": e.note} if e.note else {}),
                    **({"race": decl.get("race"), "off_time": decl.get("off_time")} if decl.get("race") or decl.get("off_time") else {}), **({"reserve": decl["reserve"]} if decl.get("reserve") else {})}
            out.append({"horse_id": h["id"], "horse_name": h["name"], "values": vals, "note": e.note})
            continue
        if f == "temperature" and (e.temperature is None or not 30 <= e.temperature <= 45):
            raise HTTPException(422, f"{h['name']}: enter a temperature in °C (30–45)")
        if f == "form":
            vals = _form_values(body.type, h["name"], e.values or {})
            await _guard_work(body.type, h, vals)
            if e.note:
                vals["note"] = e.note
            out.append({"horse_id": h["id"], "horse_name": h["name"], "values": vals, "note": e.note})
            continue
        vals = {"start_date": e.start_date, "last_date": e.last_date} if f == "dates" else {"temperature_c": round(e.temperature, 1)} if f == "temperature" else {}
        if e.note:
            vals["note"] = e.note
        out.append({"horse_id": h["id"], "horse_name": h["name"], "values": vals, "note": e.note,
                    **({"start_date": e.start_date, "last_date": e.last_date} if f == "dates" else {"temperature": round(e.temperature, 1)} if f == "temperature" else {})})
    if f == "racing" and len({(o["values"]["race_date"], o["values"]["racecourse"]) for o in out}) > 1:
        raise HTTPException(422, "One racecourse and date per message — send another for a second meeting")
    return out


async def _going_racing(member, entry: dict, src: dict) -> dict:
    v = entry["values"]
    if not await _already("events", src, type="structured.going_racing"):
        await record_event(member["user_id"], "structured.going_racing", [entry["horse_id"]], f"{v['race_date']}T12:00:00+00:00",
                           f"Going racing: {v['racecourse']} {_dm(v['race_date'])}" + (f" — {entry['note']}" if entry.get("note") else ""),
                           ref={"collection": "structured_entries", "type": "going_racing"}, source=src, status="planned")
    return {"collection": "structured_entries"}


async def _observe(member, entry: dict, src: dict, text: str, notes: str, values: dict | None = None) -> dict:
    """A feeding observation in the horse record (Left their oats behind, Leavers)."""
    import ledger
    ex = await _already("observations", src)
    if ex:
        return {"collection": "observations", "id": ex["id"]}
    at = src["at"]
    doc = {"id": uid(), "kind": "observations", "subtype": "observation", "horse_id": entry["horse_id"], "horse_ids": [entry["horse_id"]],
           "text": text, "notes": notes, "category": "feeding", "status": "open", "occurred_at": at, "values": values or {},
           "created_at": now_iso(), "occurred_precision": "reported", "occurred_date": local_date(at), "created_by": member["user_id"],
           "version": 1, "source": src}
    await db.observations.insert_one(doc)
    await record_event(member["user_id"], "observations.created", [entry["horse_id"]], at, doc["text"],
                       ref={"collection": "observations", "id": doc["id"]}, source=src, status="observed")
    await ledger.sync(member["user_id"], "observations", doc, src)
    return {"collection": "observations", "id": doc["id"]}


async def _record(member, t: str, entry: dict, i: int, source: dict) -> dict:
    """Write the entry straight into the existing records the intelligence layer already reads."""
    label = TYPES[t]["label"]
    at = source["at"]
    src = {**source, "item_idx": i, "structured_type": t}
    if TYPES[t]["fields"] == "form":
        return await _record_form(member, t, entry, i, src)
    if t == "going_racing":
        return await _going_racing(member, entry, src)
    if t == "temperatures":
        from treatments import add_measurement
        r = await add_measurement(member, {"horse_id": entry["horse_id"], "type": "temperature", "value": str(entry["temperature"]), "unit": "C",
                                           "occurred_at": at, "occurred_precision": "time", "occurred_date": local_date(at),
                                           "client_id": f"structured|{source['message_id']}|{i}", "notes": entry.get("note")}, src)
        return {"collection": "measurements", "id": r["id"]}
    if t in ("oats_left", "leavers"):
        v = entry.get("values") or {}
        amt = v.get("amount_left")
        amount = (scoops(amt) if amt in LEFT else amt) if amt else None
        head = "Left their oats behind" if t == "oats_left" else "Leaver"
        txt = " · ".join([head] + ([f"left {amount}"] if amount else []) + ([f"{v['temperature_c']:g}°"] if v.get("temperature_c") is not None else []))
        if v.get("temperature_c") is not None:  # the temperature also goes in the horse's readings
            from treatments import add_measurement
            await add_measurement(member, {"horse_id": entry["horse_id"], "type": "temperature", "value": str(v["temperature_c"]), "unit": "C",
                                           "occurred_at": at, "occurred_precision": "time", "occurred_date": local_date(at),
                                           "client_id": f"structured|{source['message_id']}|{i}", "notes": txt}, src)
        return await _observe(member, entry, src, txt + (f" — {entry['note']}" if entry.get("note") else ""), entry.get("note") or f"Reported in chat ({TYPES[t]['label']})", v)
    # medication: a reported instruction/treatment period (draft), never an administration
    from treatments import create_instruction
    import meds
    if t == "antibiotics":
        label = entry["product"]
        t = next(k for k, v in meds.ANTIBIOTICS.items() if v == label)
    ins = await _already("treatment_instructions", src) or await create_instruction(member, {"horse_id": entry["horse_id"], "product": label, "start_date": entry["start_date"], "end_date": entry["last_date"],
                                            "reason": "Reported treatment period (structured chat message); not a record of administration"
                                                      + (f". Note: {entry['note']}" if entry.get("note") else ""), "notes": entry.get("note")}, src)
    await meds.attach(member, ins["id"], t)  # from a trainer, vet or barn manager it becomes a daily checklist in Dailies
    if entry.get("antepsin_start"):  # the corresponding Antepsin course: its own instruction (and Dailies course), same message, same horse
        src2 = {**source, "item_idx": 1000 + i}
        a = await _already("treatment_instructions", src2) or await create_instruction(member, {"horse_id": entry["horse_id"], "product": "Antepsin", "start_date": entry["antepsin_start"],
                                                "end_date": entry["antepsin_last"], "reason": "Reported treatment period (structured chat message, with Peptizole); not a record of administration"}, src2)
        await meds.attach(member, a["id"], "antepsin")
    return {"collection": "treatment_instructions", "id": ins["id"]}


@router.get("/structured/types")
async def structured_types(member: dict = Depends(active_member)):
    """All categories with their fields, plus this person's four most used (defaults until they have history)."""
    rows = await db.structured_entries.aggregate([{"$match": {"sender_id": member["user_id"], "withdrawn": {"$ne": True}}}, {"$group": {"_id": {"t": "$type", "m": "$message_id"}}},
                                                  {"$group": {"_id": "$_id.t", "n": {"$sum": 1}}}]).to_list(100)
    usage = {r["_id"]: r["n"] for r in rows if r["_id"] in TYPES}
    order = {k: i for i, k in enumerate(DEFAULT_TOP)}
    top = sorted(usage, key=lambda k: (-usage[k], order.get(k, 99), k))[:4] if sum(usage.values()) >= 5 else []
    top += [k for k in DEFAULT_TOP if k not in top][: 4 - len(top)]
    products = sorted({p for p in await db.treatment_instructions.distinct("product", {"withdrawn": {"$ne": True}}) if isinstance(p, str) and p and p.lower() not in ("peptizole", "antepsin")})[:200]
    return {"top": top, "usage": usage, "forms": FORMS, "products": products, "sections": SECTION}


@router.post("/channels/{cid}/structured")
async def post_structured(cid: str, body: StructuredIn, member: dict = Depends(active_member)):
    from chat import post_message, MsgIn, membership
    await membership(member, cid)
    entries = await _validate(member, body)
    text = _text(body.type, entries)
    # the entries travel inside the message itself, so a crash before the horse records are written is finished later, never lost
    msg = await post_message(member, cid, MsgIn(text=text, client_id=body.client_id, kind="structured", analyse=False, client_created_at=body.client_created_at),
                             extra={"structured_pending": {"type": body.type, "entries": entries}})
    if msg.get("structured") or not msg.get("structured_pending"):
        return msg
    return await complete_structured(member, msg)


def _text(t: str, entries: list[dict]) -> str:
    text = "\n".join([TYPES[t]["label"]] + [_line(t, e["horse_name"], e) for e in entries])
    if t == "going_racing" and entries[0]["values"]["staff"]:
        text += "\nStaff: " + ", ".join(s["name"] for s in entries[0]["values"]["staff"])
    return text


async def complete_structured(member, msg: dict) -> dict:
    """Writes the horse records for a structured message exactly once (safe to call again after a crash or a retry)."""
    from datetime import timedelta
    from core import now_dt
    stale = (now_dt() - timedelta(seconds=60)).isoformat()
    got = await db.messages.update_one({"id": msg["id"], "structured_pending": {"$exists": True}, "deleted": {"$ne": True},
                                        "$or": [{"st_claim": {"$exists": False}}, {"st_claim": {"$lt": stale}}]},
                                       {"$set": {"st_claim": now_iso()}})
    if not got.modified_count:
        return msg  # already finished, being finished right now by another request, or deleted before it was finished (never recreated)
    p = msg["structured_pending"]
    label = TYPES[p["type"]]["label"]
    # horse records carry the time it was entered on the phone, even if it reached the server later
    source = {"message_id": msg["id"], "channel_id": msg["channel_id"], "author_id": msg["author_id"], "author_name": msg.get("author_name"),
              "at": msg.get("entered_at") or msg["created_at"], "submitted_at": msg["created_at"], "text": msg["text"], "structured": True}
    rows = await _save(member, p["type"], p["entries"], source, {"message_id": msg["id"], "channel_id": msg["channel_id"]})
    st = {"type": p["type"], "label": label, "entries": [{k: r[k] for k in ("id", "horse_id", "horse_name", "values", "status")} for r in rows]}
    await db.messages.update_one({"id": msg["id"]}, {"$set": {"structured": st}, "$unset": {"structured_pending": "", "st_claim": ""}})
    import notify_ops
    await notify_ops.work_requested(msg["id"], member)
    return {**{k: v for k, v in msg.items() if k not in ("structured_pending", "st_claim")}, "structured": st}


async def _save(member, t: str, entries: list[dict], source: dict, link: dict, start: int = 0) -> list[dict]:
    label = TYPES[t]["label"]
    rows = []
    for i, e in enumerate(entries, start):
        ex = await db.structured_entries.find_one({"id": f"{source['message_id']}:{i}"}, {"_id": 0})
        if ex:  # written before an interruption: kept, never written twice
            rows.append(ex)
            continue
        row = {"id": f"{source['message_id']}:{i}", **link, "sender_id": source.get("author_id") or member["user_id"],
               "sender_name": source.get("author_name") or member.get("name"),
               "reported_at": source["at"], "submitted_at": source.get("submitted_at") or source["at"], "type": t, "type_label": label, "horse_id": e["horse_id"], "horse_name": e["horse_name"],
               "values": e["values"], "record": None, "status": "saved"}
        try:
            row["record"] = await _record(member, t, e, i, source)
        except HTTPException as ex:
            row["status"], row["error"] = "record_failed", str(ex.detail)
            log.error("structured entry %s not recorded: %s", row["id"], ex.detail)
        await db.structured_entries.insert_one(row)
        rows.append(clean(row))
    return rows


@router.post("/horse-dailies-demo")
async def post_dailies_demo(body: StructuredIn, member: dict = Depends(active_member)):
    """Horse Dailies (Demo) page: the same entries as a chat structured message, saved without a chat; the app then shares them to WhatsApp."""
    from pymongo.errors import DuplicateKeyError
    entries = await _validate(member, body)
    try:
        await db.demo_submissions.insert_one({"_id": body.client_id, "user_id": member["user_id"], "created_at": now_iso(), "result": None})
    except DuplicateKeyError:  # retry of the same submit: never record twice
        prev = await db.demo_submissions.find_one({"_id": body.client_id})
        return {**(prev.get("result") or {}), "duplicate": True}
    at = now_iso()
    sid = f"dailies-demo:{body.client_id}"
    source = {"message_id": sid, "channel_id": None, "author_id": member["user_id"], "at": at, "structured": True, "via": "horse_dailies_demo",
              "text": "\n".join([TYPES[body.type]["label"]] + [_line(body.type, e["horse_name"], e) for e in entries])}
    rows = await _save(member, body.type, entries, source, {"message_id": sid, "channel_id": None, "demo_client_id": body.client_id, "via": "horse_dailies_demo"})
    res = {"type": body.type, "label": TYPES[body.type]["label"], "reported_at": at,
           "entries": [{k: r[k] for k in ("id", "horse_id", "horse_name", "values", "status")} for r in rows]}
    await db.demo_submissions.update_one({"_id": body.client_id}, {"$set": {"result": res}})
    return res


@router.post("/horse-dailies-demo/{client_id}/undo")
async def undo_dailies_demo(client_id: str, member: dict = Depends(active_member)):
    from messages_ext import withdraw_records
    sub = await db.demo_submissions.find_one({"_id": client_id})
    if not sub:
        raise HTTPException(404, "Not found")
    if sub["user_id"] != member["user_id"] and member.get("role") != "admin":
        raise HTTPException(403, "Only the person who submitted it, or an admin, can undo this")
    return {"withdrawn": await withdraw_records(f"dailies-demo:{client_id}", member["user_id"], "Undone on Horse Dailies (Demo)")}


@router.get("/messages/{mid}/structured")
async def get_structured(mid: str, member: dict = Depends(active_member)):
    from chat import membership
    m = await db.messages.find_one({"id": mid}, {"_id": 0, "channel_id": 1})
    if not m:
        raise HTTPException(404, "Not found")
    await membership(member, m["channel_id"])
    return await find_all("structured_entries", {"message_id": mid})
