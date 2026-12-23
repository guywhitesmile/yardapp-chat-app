"""Real-model accuracy check of the AI review on the isolated fictional DB (never the yard's data).
Fictional yard conversations with known answers are reviewed once by the configured Anthropic model; the findings are scored.
Run through audit_safety env + ANTHROPIC_API_KEY + INTELLIGENCE_PAID_AI_APPROVED=1."""
import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

from pymongo import MongoClient
import os

DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


def setup():
    hs = [h for h in DB.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).limit(12)]
    H = {k: h for k, h in zip("ABCDEFGHIJ", hs)}
    work = DB.channels.find_one({"name": "Work"})["id"]
    conf = "eval-confidential"
    DB.channels.update_one({"id": conf}, {"$set": {"id": conf, "name": "EVAL Accidents", "type": "group", "confidential": True}}, upsert=True)
    t0 = datetime.now(timezone.utc) - timedelta(hours=3)
    msgs = [
        ("vet_scope", work, f"Vet scoped {H['A']['name']} this morning, grade 2 ulcers, she'll send the report"),
        ("med_given", work, f"Gave {H['B']['name']} his Peptizole at 7"),
        ("cancel", work, f"Cancel the farrier for {H['C']['name']} tomorrow, he's going to the sales"),
        ("resched", work, f"Physio can't make Thursday so move {H['D']['name']} to Monday"),
        ("noise", work, "Lovely morning on the gallops, ground is perfect"),
        ("ambiguous", work, "the big grey one was a bit lame coming back in"),
        ("dup_med", work, f"{H['B']['name']} got the Peptizole this morning btw"),
        ("conflict1", work, f"Stop the Antepsin for {H['E']['name']}"),
        ("conflict2", work, f"Actually keep {H['E']['name']} on Antepsin until Friday"),
        ("transport", work, f"Only {H['F']['name']} and {H['G']['name']} went to Leopardstown, {H['H']['name']} stayed home"),
        ("confidential", conf, f"{H['I']['name']} needs an x-ray after the fall, keep this quiet"),
    ]
    ids = {}
    for i, (k, ch, text) in enumerate(msgs):
        mid = f"eval-{k}-{uuid.uuid4().hex[:6]}"
        ids[k] = mid
        DB.messages.insert_one({"id": mid, "channel_id": ch, "text": text, "author_id": "demo_trainer", "client_id": mid, "kind": "text",
                                "created_at": (t0 + timedelta(minutes=i)).isoformat()})
    DB.intelligence_state.delete_many({})
    DB.intelligence_state.insert_one({"_id": "checkpoint", "through": (t0 - timedelta(minutes=1)).isoformat()})
    return H, ids


EXPECT = {"vet_scope": "A", "med_given": "B", "cancel": "C", "resched": "D", "ambiguous": None, "conflict1": "E", "transport": "F"}
SILENT = {"noise", "confidential"}


async def main():
    import intelligence as intel
    from core import set_config
    H, ids = setup()
    await set_config("intelligence", {**intel.DEFAULTS, "enabled": True, "provider": "anthropic", "daily_cap_usd": 5.0, "monthly_cap_usd": 50.0,
                                      "settle_minutes": 30, "lookback_hours": 48}, "eval")
    t = time.time()
    res = await intel.run_once("eval")
    took = time.time() - t
    sug = list(DB.intelligence_suggestions.find({"status": "open"}, {"_id": 0, "history": 0}))
    by_msg = {}
    for s in sug:
        for m in s.get("message_ids") or []:
            by_msg.setdefault(m, []).append(s)
    hits = {k: bool(by_msg.get(ids[k])) for k in EXPECT}
    false_pos = [k for k in SILENT if by_msg.get(ids[k])]
    dup = len([s for s in sug if s.get("horse_id") == H["B"]["id"] and s["category"] == "medication"])
    cost = sum((u.get("calc_cost_usd") or 0) for u in DB.ai_usage.find({"kind": "contextual_review"}))
    print(json.dumps({"run": {k: res.get(k) for k in ("status", "kept", "updated", "consolidated", "already_recorded", "rejected")},
                      "seconds": round(took, 1), "cost_usd": round(cost, 4), "found": hits, "recall": f"{sum(hits.values())}/{len(hits)}",
                      "false_positives": false_pos, "peptizole_findings_for_B": dup, "total_findings": len(sug),
                      "findings": [{"concern": s.get("concern"), "horse": s.get("horse_id") and next((h["name"] for h in H.values() if h["id"] == s["horse_id"]), "?"),
                                    "summary": s["summary"][:110], "action": (s.get("suggested_action") or "")[:90]} for s in sug]}, indent=1))


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
    asyncio.run(main())
