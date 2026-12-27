"""Dailies cards: the day's chat data as one dropdown card per category (Horse Monitoring) and the day's racing trips
(Racing / Transport). Each card reads the records the chats and portals already wrote; nothing is entered twice."""
from core import find_all, horses_by_id, users_by_id

FORM_TYPES = ("weights", "bandages", "trot_up")


def _src(r: dict) -> dict:
    return {"message_id": r.get("message_id") or (r.get("source") or {}).get("message_id"), "channel_id": r.get("channel_id") or (r.get("source") or {}).get("channel_id")}


async def _entries(t: str, q: dict, ok) -> list:
    rows = await find_all("structured_entries", {"type": t, "withdrawn": {"$ne": True}, "status": "saved", **q}, sort=[("reported_at", 1)], limit=1000)
    return [r for r in rows if ok(r["horse_id"])]


async def monitoring(day: str, ok, th: float) -> tuple[dict, set]:
    """The Horse Monitoring cards for the day, and the record ids they show (so those are not listed again as rows)."""
    ms = [m for m in await find_all("measurements", {"type": {"$in": ["temperature", "weight"]}, "local_date": day}, sort=[("occurred_at", 1)], limit=3000) if ok(m["horse_id"])]
    oats = [o for o in await find_all("observations", {"category": "feeding", "occurred_date": day, "$or": [{"source.structured_type": "oats_left"},
                                                                                                     {"source.structured_type": {"$exists": False}, "text": {"$regex": "^Left their oats behind"}}]},  # older records: their own saved title
                                          sort=[("occurred_at", 1)], limit=5000)
            if ok(o["horse_id"])]
    reqs = [r for r in await _entries("weights", {"values.date": day, "values.mode": "Request weights"}, ok)]
    STOP = ("Removed", "Stopped")
    all_b = await _entries("bandages", {"values.start": {"$lte": day}}, ok)
    stops = {}  # a later Removed / Stopped entry for the same horse ends the earlier ones from its day on
    for r in all_b:
        if r["values"].get("status") in STOP:
            stops.setdefault(r["horse_id"], []).append((r["values"]["start"], r["reported_at"]))
    ended = lambda r: any(sd <= day and at >= r["reported_at"] for sd, at in stops.get(r["horse_id"], []))
    bands = [r for r in all_b if (r["values"]["start"] == day if r["values"].get("status") in STOP
                                  else (r["values"].get("last") or r["values"]["start"]) >= day and not ended(r))]
    trots = await _entries("trot_up", {"values.date": day}, ok)
    hs = await horses_by_id({x["horse_id"] for x in ms + oats})
    us = await users_by_id({m.get("recorder_id") for m in ms} | {o.get("created_by") for o in oats})
    nm = lambda hid: hs.get(hid, {}).get("name", "?")
    by = lambda uid_: (us.get(uid_) or {}).get("name")

    temps = [{"id": m["id"], "horse": {"id": m["horse_id"], "name": nm(m["horse_id"])}, "value": m["value"], "high": float(m["value"]) >= th, "at": m["occurred_at"],
              "by": by(m.get("recorder_id")), "note": m.get("notes"), **_src(m)} for m in ms if m["type"] == "temperature"]
    weighed = {m["horse_id"] for m in ms if m["type"] == "weight"}
    weights = [{"id": m["id"], "horse": {"id": m["horse_id"], "name": nm(m["horse_id"])}, "value": m["value"], "at": m["occurred_at"], "by": by(m.get("recorder_id")),
                "racing": bool((m.get("source") or {}).get("transport_trip")), "racecourse": (m.get("source") or {}).get("racecourse") or ((m.get("notes") or "").split("— ")[-1] if (m.get("source") or {}).get("transport_trip") else None),
                **_src(m)} for m in ms if m["type"] == "weight"]
    # a request for weights stays on the card until that horse has been weighed that day
    weights += [{"id": r["id"], "horse": {"id": r["horse_id"], "name": r["horse_name"]}, "requested": True, "at": r["reported_at"], "by": r.get("sender_name"),
                 "note": r["values"].get("note"), **_src(r)} for r in reqs if r["horse_id"] not in weighed]
    cards = {
        "temperatures": temps,
        "oats_left": [{"id": o["id"], "horse": {"id": o["horse_id"], "name": nm(o["horse_id"])}, "at": o["occurred_at"], "by": by(o.get("created_by")),
                       "amount": (o.get("values") or {}).get("amount_left"), "temp": (o.get("values") or {}).get("temperature_c"),
                       "note": None if (o.get("notes") or "").startswith("Reported in chat") else o.get("notes"), **_src(o)} for o in oats],
        "weights": weights,
        "bandages": [{"id": r["id"], "horse": {"id": r["horse_id"], "name": r["horse_name"]}, **{k: r["values"].get(k) for k in ("type", "location", "when", "frequency", "status", "start", "last", "note")},
                      "at": r["reported_at"], "by": r.get("sender_name"), **_src(r)} for r in bands],
        "trot_ups": [{"id": r["id"], "horse": {"id": r["horse_id"], "name": r["horse_name"]}, **{k: r["values"].get(k) for k in ("mode", "when", "time", "result", "note")},
                      "at": r["reported_at"], "by": r.get("sender_name"), **_src(r)} for r in trots],
    }
    return cards, {m["id"] for m in ms} | {o["id"] for o in oats}


async def racing(day: str) -> list:
    """The day's racing trips from Going Racing, with what the driver recorded and HRI's result for each horse."""
    import portals
    return [{"id": t["id"], "kind": t.get("kind", "racing"), "driver_km": t.get("driver_km"), "completed": t.get("completed"),
             "racecourse": t["racecourse"], "km_return": t["km_return"], "driver": t["driver"], "notes": t["notes"],
             "horses": [{"id": h["id"], "name": h["name"], "went": h.get("went"), "weight_kg": h.get("weight_kg"), "hri": h.get("hri"), "reason": h.get("reason"), "off_time": h.get("off_time"), "reserve": h.get("reserve")} for h in t["horses"]],
             "staff": [{"id": s["id"], "name": s["name"], "went": s.get("went")} for s in t["staff"]], "history": t.get("history") or [], "cancelled": t.get("cancelled"), "assigned_driver": t.get("assigned_driver"), "planned_driver": t.get("planned_driver"),
             "messages": t.get("messages") or [], "journey": t.get("journey", 1)} for t in await portals.trips(day)]
