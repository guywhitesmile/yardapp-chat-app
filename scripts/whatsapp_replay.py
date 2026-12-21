"""Historical WhatsApp replay through the real YardApp intelligence (preview test copy only; notifications off).

1) Replay one day across groups (chronological across all files):
   python scripts/whatsapp_replay.py --files "/app/replay/exports/*.txt" --day 2026-11-20 [--roles roles.json] [--map groups.json]
   File -> group: groups.json {"filename.txt": "Work"} or a filename containing the group name ("WhatsApp Chat with Work.txt").
   Writes /app/test_reports/replay_<day>_<batch>.json, a review sheet replay_<day>_<batch>_review.csv and a report .md.
2) Reviewers fill in the 'expected' columns of the review CSV independently, then score:
   python scripts/whatsapp_replay.py --score /app/test_reports/replay_<day>_<batch>.json --reviewed reviewed.csv
3) Remove a batch: python scripts/whatsapp_replay.py --cleanup <batch>
Expected columns (one row per message; several expected items separated by '|'):
  expected_types   observation|problem|planned|reschedule|cancel|completed|financial|none
  expected_horses  horse names in the same order ('-' for none)
  expected_link    for reschedule/cancel/completed: the msg_key of the original message ('' if new)
  expected_charge  yes/no      clarification_needed  yes/no
"""
import argparse
import asyncio
import csv
import glob
import json
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, "/app/backend")
os.environ["NOTIFICATIONS_OFF"] = "on"
from core import db, uid, TZ, now_iso, base_doc  # noqa: E402

LINE = [re.compile(r"^\[(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?\] ([^:]+): (.*)$"),
        re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})\s*([AaPp][Mm])? - ([^:]+): (.*)$")]
MEDIA = re.compile(r"<Media omitted>|image omitted|video omitted|audio omitted|<attached:|document omitted|sticker omitted", re.I)
SYSTEMLINE = re.compile(r"end-to-end encrypted|This message was deleted|created group|added|left$|changed the subject|joined using", re.I)
GROUP = {"observation": "observation", "measurement": "observation", "instruction": "planned", "exercise_plan": "planned", "feed_change": "planned",
         "movement": "planned", "service_request": "planned", "treatment_instruction": "planned", "instruction_update": "reschedule",
         "instruction_cancel": "cancel", "activity_completed": "completed", "service_completed": "completed", "administration": "completed"}
GROUPS = ["Work", "Racing", "Horses for clipping", "Ted / Chiropractor", "Gallops and Entries", "H de B Travel", "Knockeen Accidents"]


def parse(path):
    out, cur, media = [], None, 0
    for n, raw in enumerate(open(path, encoding="utf-8-sig"), 1):
        raw = raw.rstrip("\n").replace("\u200e", "")
        m = next((r.match(raw) for r in LINE if r.match(raw)), None)
        if m:
            d, mo, y, h, mi, ap, who, text = m.groups()
            y = int(y) + (2000 if len(y) == 2 else 0)
            hh = (int(h) % 12 + (12 if ap.lower() == "pm" else 0)) if ap else int(h)
            cur = {"line": n, "at": datetime(y, int(mo), int(d), hh, int(mi), tzinfo=TZ), "who": who.strip(), "text": text}
            out.append(cur)
        elif cur:
            cur["text"] += "\n" + raw
    keep = []
    for m in out:
        if MEDIA.search(m["text"]):
            media += 1
        elif not SYSTEMLINE.search(m["text"]) or len(m["text"]) > 60:
            keep.append(m)
    return keep, media


def group_for(path, mapping):
    base = os.path.basename(path)
    if base in mapping:
        return mapping[base]
    return next((g for g in sorted(GROUPS, key=len, reverse=True) if g.lower().replace(" ", "") in base.lower().replace(" ", "").replace("_", "")), None)


async def discover_horses(msgs, batch):
    """Build the register from the chats themselves (owner instruction): names marked for review, never invented details."""
    from ai import llm_json
    text = "\n".join(f"{m['who']}: {m['text'][:300]}" for m in msgs)[:60000]
    sysmsg = ("You read Irish racehorse yard WhatsApp messages. List every distinct HORSE name mentioned (not people, places, races or "
              "companies). Merge obvious nicknames/typos of the same horse into aliases. Return JSON {\"horses\": [{\"name\": str, "
              "\"aliases\": [str], \"evidence\": short quote}]}. If unsure whether a word is a horse, leave it out.")
    data = await llm_json(sysmsg, text, kind="replay_discovery")
    made = []
    for h in data.get("horses") or []:
        name = (h.get("name") or "").strip()
        if not name or await db.horses.find_one({"name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}}):
            continue
        doc = base_doc("replay", name=name, aliases=[a for a in h.get("aliases") or [] if a and a.lower() != name.lower()], status="active",
                       location={"type": "yard", "label": "Knockeen (home)"}, barn_id=None, unnamed_id=None, external_yardman_id=None,
                       external_id_verified=False, register_source="replay_discovered", needs_review=True, discovery_evidence=h.get("evidence"),
                       replay_batch=batch)
        await db.horses.insert_one(dict(doc))
        made.append(name)
    return made


async def stand_in(name, roles, batch):
    u = await db.users.find_one({"whatsapp_name": name}, {"_id": 0})
    if u:
        return u
    role = roles.get(name) or "yard_staff"  # roles only from the approved roster file, never inferred from names
    u = {"user_id": f"wa_{re.sub(r'[^a-z0-9]', '', name.lower())[:24]}_{uid()[:6]}", "name": name, "whatsapp_name": name, "role": role,
         "barn_ids": [], "active": True, "demo": False, "stand_in": True, "replay_batch": batch, "created_at": now_iso(), "yard_id": "knockeen"}
    u["id"] = u["user_id"]
    await db.users.insert_one(dict(u))
    return u


async def replay(a):
    from ai import process_message
    batch = uid()
    mapping = json.load(open(a.map)) if a.map else {}
    roles = json.load(open(a.roles)) if a.roles else {}
    chans = {c["name"]: c for c in await db.channels.find({}, {"_id": 0}).to_list(50)}
    allmsgs, media, unmapped = [], 0, []
    for f in sorted(glob.glob(a.files)):
        g = group_for(f, mapping)
        if not g or g not in chans:
            unmapped.append(os.path.basename(f))
            continue
        ms, md = parse(f)
        media += md
        allmsgs += [{**m, "group": g, "key": f"{g}:{m['line']}"} for m in ms if m["at"].strftime("%Y-%m-%d") == a.day]
    allmsgs.sort(key=lambda m: m["at"])
    if not allmsgs:
        sys.exit(f"No messages on {a.day}. Unmapped files: {unmapped}")
    print(f"{len(allmsgs)} messages on {a.day} across {len({m['group'] for m in allmsgs})} groups; media skipped {media}; unmapped {unmapped}")
    horses = await discover_horses(allmsgs, batch)
    print("horses discovered:", horses)
    t0, results, ids = time.time(), [], {}
    for m in allmsgs:
        u = await stand_in(m["who"], roles, batch)
        ch = chans[m["group"]]
        await db.memberships.update_one({"channel_id": ch["id"], "user_id": u["user_id"]},
                                        {"$setOnInsert": {"id": uid(), "channel_id": ch["id"], "user_id": u["user_id"], "replay_batch": batch}}, upsert=True)
        doc = {"id": uid(), "channel_id": ch["id"], "author_id": u["user_id"], "text": m["text"], "kind": "text", "client_id": uid(), "reply_to": None,
               "attachment_ids": [], "mentions": [], "reactions": {}, "acks": [], "transcript": None, "created_at": m["at"].isoformat(),
               "server_received_at": now_iso(), "yard_id": "knockeen", "replay_batch": batch, "replay_key": m["key"]}
        await db.messages.insert_one(dict(doc))
        ids[doc["id"]] = m["key"]
        await process_message(u, doc)
        await db.proposals.update_one({"message_id": doc["id"]}, {"$set": {"replay_batch": batch}})
        p = await db.proposals.find_one({"message_id": doc["id"]}, {"_id": 0}) or {}
        results.append({"key": m["key"], "group": m["group"], "time": m["at"].strftime("%H:%M"), "who": m["who"], "text": m["text"],
                        "message_id": doc["id"], "items": [await describe(i, ids) for i in p.get("items", [])],
                        "charges": [c["description"] for c in await db.charge_candidates.find({"source.message_id": doc["id"]}, {"_id": 0, "description": 1}).to_list(20)]})
        print(f"{m['key']} {m['who']}: {m['text'][:50]!r} -> {[(i['type'], i['handling']) for i in results[-1]['items']]}")
    await db.plans.update_many({"source.message_id": {"$in": list(ids)}}, {"$set": {"replay_batch": batch}})
    out = {"batch": batch, "day": a.day, "messages": len(allmsgs), "media_skipped": media, "unmapped_files": unmapped,
           "horses_discovered": horses, "seconds": round(time.time() - t0), "results": results, "duplicates": await duplicates(list(ids))}
    base = f"/app/test_reports/replay_{a.day}_{batch[:8]}"
    json.dump(out, open(base + ".json", "w"), indent=2, default=str)
    with open(base + "_review.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["msg_key", "group", "time", "author", "message", "app_interpretation", "expected_types", "expected_horses", "expected_link",
                    "expected_charge", "clarification_needed", "reviewer_notes"])
        for r in results:
            w.writerow([r["key"], r["group"], r["time"], r["who"], r["text"],
                        " | ".join(f"{i['group']}:{i['type']} [{', '.join(i['horses']) or '-'}] {i['handling']}" for i in r["items"]) or "nothing recorded",
                        "", "", "", "", "", ""])
    open(base + ".md", "w").write(markdown(out))
    print(f"saved {base}.json / _review.csv / .md  | cleanup: python scripts/whatsapp_replay.py --cleanup {batch}")


async def describe(i, ids):
    link = None
    if i.get("task_ref"):
        pl = await db.plans.find_one({"id": i["task_ref"]}, {"_id": 0, "source": 1})
        link = ids.get(((pl or {}).get("source") or {}).get("message_id"))
    ref = i.get("ref") or {}
    return {"type": i["type"], "group": GROUP.get(i["type"], "other"), "category": i.get("category"), "handling": i["status"],
            "horses": [h.get("name") or f"?{h.get('mention')}" for h in i["horses"]], "horse_status": [h.get("status") for h in i["horses"]],
            "why": i.get("why"), "reason": i.get("attention_reason"), "billable": bool(i.get("billable")), "financial_evidence": bool(i.get("financial_evidence")),
            "linked_to": link, "confidence": i.get("confidence"), "record": ref}


async def duplicates(mids):
    acts = await db.plans.find({"source.message_id": {"$in": mids}, "subtype": "activity"}, {"_id": 0}).to_list(2000)
    seen, dup = {}, []
    for x in acts:
        k = (tuple(sorted(x.get("horse_ids") or [])), x.get("category"), x.get("planned_date") or (x.get("completed_at") or "")[:10], x["status"])
        if k in seen and k[0]:
            dup.append({"activity": x["text"], "also": seen[k]})
        seen.setdefault(k, x["text"])
    return dup


def markdown(o):
    L = [f"# Replay {o['day']} (batch {o['batch'][:8]})", f"{o['messages']} messages, {len(o['horses_discovered'])} horses discovered "
         f"(marked for review), {o['media_skipped']} media items skipped (photos/voice not in text exports).", ""]
    for r in o["results"]:
        L.append(f"**{r['time']} {r['group']} — {r['who']}:** {r['text'][:300]}")
        for i in r["items"] or [{"type": "nothing recorded", "handling": "", "horses": [], "why": "no operational content found"}]:
            L.append(f"- {i.get('group', '')}/{i['type']} · {i['handling']} · horses: {', '.join(i['horses']) or '-'}"
                     + (f" · linked to {i['linked_to']}" if i.get("linked_to") else "") + (f" · possible charge" if i.get("billable") else "")
                     + f"\n  - why: {i.get('why') or '-'}" + (f"\n  - needs attention: {i['reason']}" if i.get("reason") else ""))
        L.append("")
    if o["duplicates"]:
        L += ["## Possible duplicate activities"] + [f"- {d['activity']} (same as: {d['also']})" for d in o["duplicates"]]
    return "\n".join(L)


def score(a):
    o = json.load(open(a.score))
    rev = {r["msg_key"]: r for r in csv.DictReader(open(a.reviewed))}
    S = {k: [] for k in ("correct", "incorrect_interpretation", "missed", "incorrect_completion", "unnecessary_clarification",
                         "missed_or_incorrect_charge", "incorrect_horse", "incorrect_link")}
    tot_exp = 0
    for r in o["results"]:
        e = rev.get(r["key"])
        if not e or not (e.get("expected_types") or "").strip():
            continue
        exp_t = [t.strip() for t in e["expected_types"].split("|") if t.strip() and t.strip() != "none"]
        exp_h = [h.strip() for h in (e.get("expected_horses") or "").split("|")]
        tot_exp += len(exp_t)
        got = [i for i in r["items"] if i["group"] in ("observation", "planned", "reschedule", "cancel", "completed") or i.get("financial_evidence")]
        pool = list(range(len(exp_t)))
        for i in got:
            g = "financial" if i.get("financial_evidence") and "financial" in exp_t else i["group"]
            j = next((j for j in pool if exp_t[j] in (g, "problem" if g == "observation" else g)), None)
            if j is None:
                S["incorrect_interpretation"].append((r["key"], i["type"], r["text"][:80]))
                if g == "completed":
                    S["incorrect_completion"].append((r["key"], r["text"][:80]))
                continue
            pool.remove(j)
            eh = exp_h[j] if j < len(exp_h) else "-"
            if eh not in ("", "-") and not any(eh.lower() in h.lower() for h in i["horses"] if h):
                S["incorrect_horse"].append((r["key"], eh, i["horses"]))
            elif g in ("reschedule", "cancel", "completed") and (e.get("expected_link") or "").strip() != (i.get("linked_to") or ""):
                S["incorrect_link"].append((r["key"], e.get("expected_link"), i.get("linked_to")))
            else:
                S["correct"].append(r["key"])
        S["missed"] += [(r["key"], exp_t[j], r["text"][:80]) for j in pool]
        if (e.get("clarification_needed") or "").lower().startswith("n") and any(i["handling"] == "needs_clarification" for i in r["items"]):
            S["unnecessary_clarification"].append((r["key"], r["text"][:80]))
        want = (e.get("expected_charge") or "").lower().startswith("y")
        if want != any(i.get("billable") or (i["type"] == "service_completed") for i in r["items"]):
            S["missed_or_incorrect_charge"].append((r["key"], "expected charge" if want else "unexpected charge", r["text"][:80]))
    rep = {k: len(v) for k, v in S.items()}
    rep["expected_items"] = tot_exp
    rep["accuracy_vs_review"] = round(len(S["correct"]) / tot_exp, 3) if tot_exp else None
    rep["duplicates"] = len(o.get("duplicates") or [])
    rep["human_interventions"] = sum(i["handling"] in ("needs_clarification", "needs_verification") for r in o["results"] for i in r["items"])
    path = a.score.replace(".json", "_score.json")
    json.dump({"summary": rep, "details": S}, open(path, "w"), indent=2)
    print(json.dumps(rep, indent=2), "\nsaved", path)


async def cleanup(batch):
    mids = [m["id"] async for m in db.messages.find({"replay_batch": batch}, {"id": 1})]
    srs = [r["id"] async for r in db.service_requests.find({"source.message_id": {"$in": mids}}, {"id": 1})]
    q = {"$or": [{"replay_batch": batch}, {"source.message_id": {"$in": mids}}, {"completion_source.message_id": {"$in": mids}},
                 {"source.service_request_id": {"$in": srs}}, {"ref.id": {"$in": srs}}]}
    n = {c: (await db[c].delete_many(q)).deleted_count for c in ("plans", "events", "charge_candidates", "service_requests", "measurements",
                                                                  "observations", "treatment_instructions", "requests", "proposals", "horses")}
    for c in ("messages", "memberships", "users"):
        n[c] = (await db[c].delete_many({"replay_batch": batch})).deleted_count
    n["operations"] = (await db.operations.delete_many({"evidence.message_id": {"$in": mids}})).deleted_count
    print(n)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--files")
    ap.add_argument("--day")
    ap.add_argument("--map")
    ap.add_argument("--roles")
    ap.add_argument("--score")
    ap.add_argument("--reviewed")
    ap.add_argument("--cleanup")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--confirm-db")
    ap.add_argument("--target", choices=["replay", "main"], default="replay",
                    help="replay = isolated <DB_NAME>_replay database (default); main = the demonstration database")
    a = ap.parse_args()
    if a.files or a.cleanup:
        sys.exit("Replays now run from You → Historical replay (API /api/admin/replay): approved reference pack, chronological "
                 "multi-group replay with a simulated clock, no horse auto-discovery. This script only scores reviewed CSVs (--score).")
    from core import CURRENT_ENV, env_switch_allowed
    if a.target == "replay":
        if not env_switch_allowed():
            sys.exit("REFUSED: isolated replay databases are preview-only")
        CURRENT_ENV.set("replay")

        def _ref():
            from pymongo import MongoClient
            from core import ENVS
            cl = MongoClient(os.environ["MONGO_URL"])
            src, dst = cl[ENVS["main"]], cl[ENVS["replay"]]
            if dst.channels.count_documents({}) == 0:
                for c in ("config", "channels", "memberships", "users", "horses", "barns", "accounts", "horse_owners", "charge_rules", "staff_assignments"):
                    docs = list(src[c].find({}))
                    if docs:
                        dst[c].insert_many(docs, bypass_document_validation=True)
                print("replay database prepared with reference data only (no operational records)")
        _ref()
    from safety import require_preview
    if not a.score:
        require_preview("whatsapp_replay", destructive=bool(a.cleanup))
    if a.files and not a.cleanup and not a.score:
        real = [f for f in glob.glob(a.files) if not os.path.abspath(f).startswith("/app/scripts/replay_samples/")]
        async def _cp():
            return await db.config.find_one({"key": "security_checkpoint", "value.passed": True})
        if real and not asyncio.run(_cp()):
            sys.exit("REFUSED: real (non-sample) exports need the security checkpoint to be signed off first: " + ", ".join(real))
    if a.score:
        score(a)
    else:
        asyncio.run(cleanup(a.cleanup) if a.cleanup else replay(a))
