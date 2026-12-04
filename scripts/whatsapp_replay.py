"""WhatsApp history replay for testing YardApp's silent intelligence.

Feeds an exported WhatsApp group chat (.txt, "Export chat" from WhatsApp) through the real extraction pipeline in time order,
as stand-in users, into one of the 7 YardApp groups. Optionally scores the result against a hand-labelled answer file.

  python scripts/whatsapp_replay.py --file chat.txt --channel "Work" [--labels labels.json] [--roles roles.json] [--limit 200]
  python scripts/whatsapp_replay.py --cleanup <batch_id>

Every replayed record is tagged with replay_batch so it can be removed cleanly. Never run against the live database.
labels.json: {"<line number of the message in the export>": [{"type": "planned|completed|cancel|reschedule|none|medical|charge",
                                                              "horse": "Name"}], ...}
roles.json: {"WhatsApp display name": "yard_staff|barn_manager|trainer|vet|accounts|racing_office"}
"""
import argparse
import asyncio
import json
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, "/app/backend")
from core import db, uid, TZ, now_iso  # noqa: E402

LINE = [re.compile(r"^\[(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?\] ([^:]+): (.*)$"),
        re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})\s*([AaPp][Mm])? - ([^:]+): (.*)$")]
SKIP = re.compile(r"<Media omitted>|image omitted|Messages and calls are end-to-end encrypted|This message was deleted", re.I)
COMPLETED = {"activity_completed", "service_completed", "administration", "measurement", "observation"}
PLANNED = {"instruction", "exercise_plan", "feed_change", "movement", "service_request", "treatment_instruction"}


def parse(path):
    out, cur = [], None
    for n, raw in enumerate(open(path, encoding="utf-8-sig"), 1):
        raw = raw.rstrip("\n").replace("\u200e", "")
        m = next((r.match(raw) for r in LINE if r.match(raw)), None)
        if m:
            d, mo, y, h, mi, ap, who, text = m.groups()
            y = int(y) + (2000 if len(y) == 2 else 0)
            h = int(h) % 12 + (12 if ap and ap.lower() == "pm" else 0) if ap else int(h)
            cur = {"line": n, "at": datetime(y, int(mo), int(d), h, int(mi), tzinfo=TZ), "who": who.strip(), "text": text}
            out.append(cur)
        elif cur:
            cur["text"] += "\n" + raw
    return [m for m in out if not SKIP.search(m["text"])]


async def stand_in(name, roles, batch):
    first = name.split()[0].lower()
    u = await db.users.find_one({"name": {"$regex": f"^{re.escape(first)}", "$options": "i"}, "replay_batch": None, "role": {"$ne": "admin"}}, {"_id": 0})
    if u:
        return u
    uid_ = f"replay_{re.sub(r'[^a-z0-9]', '', name.lower())}_{batch[:6]}"
    u = await db.users.find_one({"user_id": uid_}, {"_id": 0})
    if not u:
        u = {"user_id": uid_, "id": uid_, "name": f"{name} (replay)", "role": roles.get(name, "yard_staff"), "barn_ids": [], "active": True,
             "demo": True, "replay_batch": batch, "created_at": now_iso(), "yard_id": "knockeen"}
        await db.users.insert_one(dict(u))
    return u


async def replay(a):
    from ai import process_message
    batch = uid()
    ch = await db.channels.find_one({"name": a.channel}, {"_id": 0})
    if not ch:
        sys.exit(f"No YardApp group called {a.channel!r}")
    roles = json.load(open(a.roles)) if a.roles else {}
    msgs = parse(a.file)[: a.limit]
    t0, results = time.time(), []
    for m in msgs:
        u = await stand_in(m["who"], roles, batch)
        await db.memberships.update_one({"channel_id": ch["id"], "user_id": u["user_id"]},
                                        {"$setOnInsert": {"id": uid(), "channel_id": ch["id"], "user_id": u["user_id"], "replay_batch": batch}}, upsert=True)
        doc = {"id": uid(), "channel_id": ch["id"], "author_id": u["user_id"], "text": m["text"], "kind": "text", "client_id": uid(),
               "reply_to": None, "attachment_ids": [], "mentions": [], "reactions": {}, "acks": [], "transcript": None,
               "created_at": m["at"].isoformat(), "server_received_at": now_iso(), "yard_id": "knockeen", "replay_batch": batch, "replay_line": m["line"]}
        await db.messages.insert_one(dict(doc))
        await process_message(u, doc)
        p = await db.proposals.find_one({"message_id": doc["id"]}, {"_id": 0}) or {}
        await db.proposals.update_one({"message_id": doc["id"]}, {"$set": {"replay_batch": batch}})
        results.append({"line": m["line"], "who": m["who"], "text": m["text"][:140], "status": p.get("status", "skipped"),
                        "items": [{"type": i["type"], "status": i["status"], "horses": [h.get("name") or h.get("mention") for h in i["horses"]],
                                   "billable": i.get("billable"), "reason": i.get("attention_reason")} for i in p.get("items", [])]})
        print(f"[{m['line']}] {m['who']}: {m['text'][:60]!r} -> {[(i['type'], i['status']) for i in results[-1]['items']]}")
    await db.plans.update_many({"source.message_id": {"$in": [r for r in [x["id"] async for x in db.messages.find({"replay_batch": batch}, {"id": 1})]]}},
                               {"$set": {"replay_batch": batch}})
    report = score(results, json.load(open(a.labels)) if a.labels else None)
    report.update({"batch": batch, "channel": a.channel, "file": a.file, "messages": len(msgs), "seconds": round(time.time() - t0)})
    path = f"/app/test_reports/replay_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    json.dump({"report": report, "messages": results}, open(path, "w"), indent=2, default=str)
    print(json.dumps(report, indent=2))
    print("saved", path, "| clean up with: python scripts/whatsapp_replay.py --cleanup", batch)


def score(results, labels):
    items = [i for r in results for i in r["items"]]
    rep = {"extracted_items": len(items), "auto_captured": sum(i["status"] == "auto_captured" for i in items),
           "needs_clarification": sum(i["status"] == "needs_clarification" for i in items),
           "needs_verification": sum(i["status"] == "needs_verification" for i in items),
           "human_interventions": sum(i["status"] in ("needs_clarification", "needs_verification") for i in items),
           "potential_charges_flagged": sum(bool(i.get("billable")) for i in items)}
    if not labels:
        return rep
    tp = fp = fn = wrong_done = 0
    group = lambda t: "completed" if t in COMPLETED else "planned" if t in PLANNED else {"instruction_cancel": "cancel", "instruction_update": "reschedule"}.get(t, "none")
    for r in results:
        exp = [e for e in labels.get(str(r["line"]), []) if e["type"] != "none"]
        got = [(group(i["type"]), (i["horses"] or [""])[0]) for i in r["items"] if group(i["type"]) != "none"]
        exp_k = [("completed" if e["type"] in ("completed", "medical", "charge") else e["type"], e.get("horse", "")) for e in exp]
        for g in got:
            hit = next((e for e in exp_k if e[0] == g[0] and (not e[1] or (g[1] or "").lower().startswith(e[1].lower()))), None)
            if hit:
                tp += 1
                exp_k.remove(hit)
            else:
                fp += 1
                if g[0] == "completed" and not any(e["type"] in ("completed", "medical", "charge") for e in exp):
                    wrong_done += 1
        fn += len(exp_k)
    rep.update({"true_positives": tp, "false_positives": fp, "missed_activities": fn, "incorrect_completion_assumptions": wrong_done,
                "precision": round(tp / (tp + fp), 3) if tp + fp else None, "recall": round(tp / (tp + fn), 3) if tp + fn else None})
    return rep


async def cleanup(batch):
    mids = [m["id"] async for m in db.messages.find({"replay_batch": batch}, {"id": 1})]
    srs = [r["id"] async for r in db.service_requests.find({"source.message_id": {"$in": mids}}, {"id": 1})]
    q = {"$or": [{"replay_batch": batch}, {"source.message_id": {"$in": mids}}, {"completion_source.message_id": {"$in": mids}},
                 {"source.service_request_id": {"$in": srs}}, {"ref.id": {"$in": srs}}]}
    n = {c: (await db[c].delete_many(q)).deleted_count for c in ("plans", "events", "charge_candidates", "service_requests", "measurements",
                                                                  "observations", "treatment_instructions", "requests", "proposals")}
    n["messages"] = (await db.messages.delete_many({"replay_batch": batch})).deleted_count
    n["memberships"] = (await db.memberships.delete_many({"replay_batch": batch})).deleted_count
    n["users"] = (await db.users.delete_many({"replay_batch": batch})).deleted_count
    print(n)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--channel", default="Work")
    ap.add_argument("--labels")
    ap.add_argument("--roles")
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--cleanup")
    a = ap.parse_args()
    asyncio.run(cleanup(a.cleanup) if a.cleanup else replay(a))
