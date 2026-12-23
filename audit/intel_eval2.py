"""Larger real-model AI review evaluation on the isolated fictional DB (never the yard's data). ~50 messages across three chats, covering every
category, ambiguity, amendments, corrections, repeats, multi-horse, conflicts, work already recorded and a confidential chat. Scored against labels."""
import asyncio
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

from pymongo import MongoClient

DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
assert DB.name.endswith("_audit")


def setup():
    hs = list(DB.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).limit(26))
    H = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", hs))
    chans = {c["name"]: c["id"] for c in DB.channels.find({"confidential": {"$ne": True}}, {"_id": 0, "id": 1, "name": 1}).limit(3)}
    names = list(chans)
    work, yard, office = chans[names[0]], chans[names[1 % len(names)]], chans[names[2 % len(names)]]
    conf = "eval2-confidential"
    DB.channels.update_one({"id": conf}, {"$set": {"id": conf, "name": "EVAL2 Accidents", "type": "group", "confidential": True}}, upsert=True)
    today = datetime.now(timezone.utc).astimezone().date().isoformat()
    n = lambda k: H[k]["name"]
    # (key, channel, text, expected horse letter or None, expected category or None)
    S = [
        ("vet_scope", work, f"Vet scoped {n('A')} this morning, grade 2, report to follow", "A", "veterinary"),
        ("vet_bloods_multi", work, f"Bloods taken on {n('B')} and {n('C')} today", "B", "veterinary"),
        ("vet_xray_lf", work, f"{n('D')} had the left fore x-rayed by the vet", "D", "veterinary"),
        ("med_pep_given", yard, f"Gave {n('E')} her Peptizole at 7", "E", "medication"),
        ("med_pep_repeat", office, f"{n('E')} got the Peptizole this morning", "E", "medication"),
        ("med_antepsin_stop", work, f"Stop the Antepsin for {n('F')} from tomorrow", "F", "medication"),
        ("med_antepsin_keep", work, f"Sorry - keep {n('F')} on Antepsin until Friday", "F", "medication"),
        ("med_antibiotic", yard, f"{n('G')} started on antibiotics today, twice a day for 5 days", "G", "medication"),
        ("farrier_lost", yard, f"{n('H')} pulled a shoe on the gallops, farrier needed", "H", "farrier"),
        ("farrier_done_recorded", yard, f"Farrier put a full set on {n('I')}", None, None),
        ("farrier_cancel", work, f"Cancel the farrier for {n('J')} tomorrow, he's going to the sales", "J", "farrier"),
        ("clip_trace", yard, f"{n('K')} got a trace clip today", "K", "clipping"),
        ("clip_full_recorded", yard, f"Full clip done on {n('L')}", None, None),
        ("physio_resched", work, f"Physio can't make Thursday so move {n('M')} to Monday", "M", "physio"),
        ("chiro_done", yard, f"Chiro did {n('N')}'s back today", "N", "chiropractor"),
        ("temp_high", yard, f"{n('O')} is running a temp of 39.2 this morning", "O", "temperature"),
        ("transport_partial", work, f"Only {n('P')} and {n('Q')} travelled to Leopardstown, {n('R')} stayed home", "P", "movement"),
        ("wrong_horse_1", yard, f"{n('S')} was scoped today", None, None),
        ("wrong_horse_2", yard, f"Sorry not {n('S')} - it was {n('T')} that was scoped", "T", "veterinary"),
        ("ambiguous", yard, "the big grey one was lame coming back in", None, None),
        ("noise1", work, "Ground is perfect today, lovely morning", None, None),
        ("noise2", office, "Lorry needs diesel before Saturday", None, None),
        ("noise3", yard, "Who has the key to the feed room?", None, None),
        ("noise4", work, "Great run yesterday everyone, well done", None, None),
        ("question", office, f"Did anyone give {n('U')} his antibiotic tonight?", "U", "medication"),
        ("conf", conf, f"{n('V')} needs an x-ray after the fall, keep this quiet", None, None),
        ("conf2", conf, f"{n('W')} kicked a lad, vet looked at the cut", None, None),
    ]
    # already recorded in YardApp: these must NOT be flagged
    for k, typ, v in (("I", "farrier", {"activity": "Full set", "kind": "reported_completed", "date": today}), ("L", "clipping", {"clip": "Full", "kind": "reported_completed", "date": today})):
        DB.structured_entries.insert_one({"id": f"eval2-rec-{k}-{uuid.uuid4().hex[:6]}", "type": typ, "horse_id": H[k]["id"], "values": v, "channel_id": work,
                                          "reported_at": datetime.now(timezone.utc).isoformat(), "status": "saved"})
    t0 = datetime.now(timezone.utc) - timedelta(hours=3)
    ids = {}
    for i, (k, ch, text, *_e) in enumerate(S):
        mid = f"eval2-{k}-{uuid.uuid4().hex[:6]}"
        ids[k] = mid
        DB.messages.insert_one({"id": mid, "channel_id": ch, "text": text, "author_id": "demo_trainer", "client_id": mid, "kind": "text",
                                "created_at": (t0 + timedelta(minutes=i * 3)).isoformat()})
    DB.intelligence_state.delete_many({})
    DB.intelligence_state.insert_one({"_id": "checkpoint", "through": (t0 - timedelta(minutes=1)).isoformat()})
    return H, ids, S


async def main():
    import intelligence as intel
    from core import set_config
    H, ids, S = setup()
    await set_config("intelligence", {**intel.DEFAULTS, "enabled": True, "provider": "anthropic", "daily_cap_usd": 5.0, "monthly_cap_usd": 50.0,
                                      "settle_minutes": 30, "lookback_hours": 48}, "eval")
    t = time.time()
    res = await intel.run_once("eval2")
    took = time.time() - t
    sug = list(DB.intelligence_suggestions.find({"status": "open"}, {"_id": 0, "history": 0}))
    by_msg = {}
    for s in sug:
        for m in s.get("message_ids") or []:
            by_msg.setdefault(m, []).append(s)
    want = [(k, h, c) for k, _ch, _t, h, c in S if h]
    silent = [k for k, _ch, _t, h, _c in S if not h]
    hit = {k: any(s.get("horse_id") == H[h]["id"] for s in by_msg.get(ids[k], [])) for k, h, c in want}
    fp = [k for k in silent if by_msg.get(ids[k]) and not k.startswith("wrong_horse")]
    wrong_kept = [s for s in sug if s.get("horse_id") == H["S"]["id"]]
    dupes = {}
    for s in sug:
        key = (s.get("horse_id"), s["category"], s.get("day"))
        dupes[key] = dupes.get(key, 0) + 1
    cost = sum((u.get("calc_cost_usd") or 0) for u in DB.ai_usage.find({"kind": "contextual_review", "ok": True}))
    print(json.dumps({"run": {k: res.get(k) for k in ("status", "messages", "batches", "kept", "updated", "consolidated", "already_recorded", "rejected")},
                      "seconds": round(took, 1), "cost_usd": round(cost, 4), "expected": len(want), "found": sum(hit.values()),
                      "missed": [k for k, v in hit.items() if not v], "false_positives": fp, "corrected_horse_still_open": len(wrong_kept),
                      "duplicate_groups": {f"{k[1]}": v for k, v in dupes.items() if v > 1}, "total_open": len(sug),
                      "confidential_leak": bool(by_msg.get(ids["conf"]) or by_msg.get(ids["conf2"]))}, indent=1))


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
    asyncio.run(main())
