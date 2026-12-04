"""Accuracy benchmark for YardApp interpretation. Two parts:

1) EXTRACTION benchmark (per message, every configured tier):
   python scripts/benchmark.py extract --labels FILE.jsonl [--split test] [--tiers advanced_only,intelligent,routine_only] [--allow-unreviewed]
   (--tiers also accepts the raw tiers routine / advanced; the three routing modes run the production routing path)
   Line: {"id", "split": "dev"|"test", "text", "author_role", "time"?, "context"?, "labeller", "reviewed_by",
          "expected": {"needs_clarification": bool, "items": [{"type", "horses": [...], "phase": "instruction|completion|observation",
             "medication": {"product","dose","route","frequency","duration"}?, "date": "YYYY-MM-DD"?, "time": "HH:MM"?, "service_completed": bool?}]}}

2) END-TO-END benchmark (whole conversation through the real pipeline in the isolated replay database, simulated clock):
   python scripts/benchmark.py e2e --scenario FILE.json [--allow-unreviewed]
   Scores the resulting operations, horse links, Dailies, treatment instructions/administrations, potential owner charges
   (amount, owner account), invoice reconciliation, cross-group links, incorrect merges, open clarifications and Ask answers.

Labels must be written and reviewed by PEOPLE. AI-labelled or unreviewed files are refused unless --allow-unreviewed, and the
report then says "NOT independent". `dev` examples may be used to improve prompts; `test` examples are only ever scored."""
import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, "/app/backend")
from core import CURRENT_ENV, env_switch_allowed, db, TZ  # noqa: E402

PHASE = {"instruction": "instruction", "service_request": "instruction", "exercise_plan": "instruction", "treatment_instruction": "instruction",
         "movement": "instruction", "feed_change": "instruction", "service_completed": "completion", "activity_completed": "completion",
         "administration": "completion", "observation": "observation", "measurement": "observation"}
PRODUCT = {"bute": "phenylbutazone", "phenylbutazone": "phenylbutazone", "equipalazone": "phenylbutazone", "danilon": "suxibuzone",
           "banamine": "flunixin", "finadyne": "flunixin", "flunixin": "flunixin", "sedalin": "acepromazine", "acp": "acepromazine"}
ROUTE = {"oral": "oral", "po": "oral", "by mouth": "oral", "in feed": "oral", "iv": "iv", "intravenous": "iv", "im": "im", "intramuscular": "im",
         "sc": "sc", "subcut": "sc", "subcutaneous": "sc", "topical": "topical"}
FREQ = {"once daily": 1, "daily": 1, "sid": 1, "once a day": 1, "twice daily": 2, "bid": 2, "twice a day": 2, "2x daily": 2, "three times daily": 3, "tid": 3}
UNIT = {"g": ("mass", 1000), "gram": ("mass", 1000), "grams": ("mass", 1000), "mg": ("mass", 1), "kg": ("mass", 1e6), "ml": ("vol", 1), "l": ("vol", 1000),
        "sachet": ("sachet", 1), "sachets": ("sachet", 1), "iu": ("iu", 1)}


class Tally(list):
    def __iadd__(self, o):
        for i in range(3):
            self[i] += o[i]
        return self


def prf(tp, fp, fn):
    p, r = (tp / (tp + fp) if tp + fp else None), (tp / (tp + fn) if tp + fn else None)
    return {"precision": None if p is None else round(p, 3), "recall": None if r is None else round(r, 3), "tp": tp, "fp": fp, "fn": fn}


def norm(s):
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def med_norm(field: str, v):
    """Clinically meaningful comparison: 2 g == 2000 mg, 'po' == 'oral', 'bid' == 'twice daily', bute == phenylbutazone."""
    s = norm(v)
    if not s:
        return None
    if field == "product":
        return next((c for k, c in PRODUCT.items() if k in s), s)
    if field == "route":
        return next((c for k, c in ROUTE.items() if re.search(rf"\b{re.escape(k)}\b", s)), s)
    if field == "frequency":
        return next((c for k, c in FREQ.items() if k in s), s)
    if field == "duration":
        m = re.search(r"(\d+(?:\.\d+)?)\s*(day|week)", s)
        return float(m.group(1)) * (7 if m.group(2) == "week" else 1) if m else s
    if field == "dose":
        m = re.search(r"(\d+(?:\.\d+)?)\s*([a-z]+)?", s)
        if not m:
            return s
        kind, mult = UNIT.get(m.group(2) or "", (m.group(2) or "", 1))
        return (kind, round(float(m.group(1)) * mult, 6))
    return s


def horse_set(g):
    return {norm(h.get("name") or h.get("mention")) if isinstance(h, dict) else norm(h) for h in (g.get("horses") or g.get("horse_mentions") or [])}


def got_med(g):
    dose = g.get("dose")
    if dose and g.get("unit") and not re.search(r"[a-z]", str(dose).lower()):
        dose = f"{dose} {g['unit']}"
    return {"product": g.get("product"), "dose": dose, "route": g.get("route"), "frequency": g.get("frequency"),
            "duration": g.get("duration") or (f"{g['days']} days" if g.get("days") else None)}


def similarity(e, g):
    eh, gh = {norm(h) for h in e.get("horses", [])}, horse_set(g)
    s = (2 if g.get("type") == e["type"] else 0) + (2 * len(eh & gh) / len(eh | gh) if eh | gh else 1) + (1 if PHASE.get(g.get("type")) == e.get("phase") else 0)
    for f, v in (e.get("medication") or {}).items():
        s += 0.5 * (med_norm(f, v) == med_norm(f, got_med(g).get(f)))
    if e.get("time") and (g.get("due_local") or g.get("occurred_local") or "")[11:16] == e["time"]:
        s += 0.5
    return s


def match(exp_items, got):
    """One-to-one assignment by best similarity, so several same-type items for one horse are scored independently."""
    pairs = sorted(((similarity(e, g), i, j) for i, e in enumerate(exp_items) for j, g in enumerate(got)), reverse=True)
    used_e, used_g, out = set(), set(), {}
    for s, i, j in pairs:
        if s >= 2.5 and i not in used_e and j not in used_g:
            used_e.add(i)
            used_g.add(j)
            out[i] = j
    return out


def score_message(exp, got, acc):
    m = match(exp["items"], got)
    for i, e in enumerate(exp["items"]):
        if i not in m:
            acc["item_detection"] += [0, 0, 1]
            acc["missed_information"] += [0, 0, 1]
            continue
        g = got[m[i]]
        acc["item_detection"] += [1, 0, 0]
        acc["activity_type"] += [int(g.get("type") == e["type"]), int(g.get("type") != e["type"]), int(g.get("type") != e["type"])]
        ok = PHASE.get(g.get("type")) == e.get("phase")
        acc["instruction_vs_completion"] += [int(ok), int(not ok), int(not ok)]
        eh, gh = {norm(h) for h in e.get("horses", [])}, horse_set(g)
        acc["horse_set_exact"] += [int(eh == gh), int(eh != gh), int(eh != gh)]
        acc["horse_level"] += [len(eh & gh), len(gh - eh), len(eh - gh)]
        gm = got_med(g)
        for f in ("product", "dose", "route", "frequency", "duration"):
            ev, gv = med_norm(f, (e.get("medication") or {}).get(f)), med_norm(f, gm.get(f))
            if ev is None and gv is None:
                continue
            if ev is not None and gv is None:
                acc["medication_fields"] += [0, 0, 1]
                acc["missed_information"] += [0, 0, 1]
            elif ev is None:
                acc["medication_fields"] += [0, 1, 0]
                acc["incorrect_information"] += [0, 1, 0]  # medication detail stated by the model but not in the message
            else:
                acc["medication_fields"] += [int(ev == gv), int(ev != gv), int(ev != gv)]
                if ev != gv:
                    acc["incorrect_information"] += [0, 1, 0]
        gd = (g.get("due_local") or g.get("occurred_local") or g.get("start_date") or "")
        if e.get("date"):
            acc["date"] += [int(gd[:10] == e["date"]), int(bool(gd) and gd[:10] != e["date"]), int(gd[:10] != e["date"])]
        if e.get("time"):
            gt = gd[11:16] if len(gd) > 10 else None
            acc["time_precision"] += [int(gt == e["time"]), int(bool(gt) and gt != e["time"]), int(gt != e["time"])]
        elif len(gd) > 10:
            acc["time_precision"] += [0, 1, 0]  # a time invented where the message gave none
        if "service_completed" in e:
            gc = g.get("type") == "service_completed"
            acc["service_completion_identified"] += [int(gc and e["service_completed"]), int(gc and not e["service_completed"]), int(e["service_completed"] and not gc)]
    extra = len(got) - len(m)
    acc["item_detection"] += [0, extra, 0]
    acc["incorrect_information"] += [0, extra, 0]
    asked = any(g.get("missing") or g.get("questions") or g.get("date_ambiguous") for g in got)
    need = exp.get("needs_clarification", False)
    acc["necessary_clarification"] += [int(asked and need), 0, int(need and not asked)]
    acc["unnecessary_clarification"] += [0, int(asked and not need), 0]


def check_labels(rows, allow):
    bad = [r.get("id") for r in rows if not r.get("reviewed_by") or norm(r.get("labeller")) in ("ai", "model", "llm")
           or "not independent" in norm(r.get("labeller"))]
    if bad and not allow:
        sys.exit(f"REFUSED: {len(bad)} example(s) are not independently reviewed: {bad[:5]}")
    return not bad


async def extract(a):
    from ai import llm_json, system_prompt, extract, ROUTING_MODES
    rows = [r for r in (json.loads(x) for x in open(a.labels) if x.strip()) if r.get("split") == a.split]
    independent = check_labels(rows, a.allow_unreviewed)
    horses = await db.horses.find({}, {"_id": 0, "name": 1, "aliases": 1}).to_list(None)
    reg = "; ".join(h["name"] + (" (" + ", ".join(h.get("aliases") or []) + ")" if h.get("aliases") else "") for h in horses)
    report = {"kind": "extraction", "labels": a.labels, "split": a.split, "examples": len(rows),
              "independent": independent, "label_note": None if independent else "NOT independent — developer-written examples, indicative only",
              "at": datetime.now(TZ).isoformat(), "tiers": {}}
    for tier in a.tiers.split(","):
        acc, t0, run_id = defaultdict(lambda: Tally([0, 0, 0])), time.time(), f"bench-{tier}-{int(time.time())}"
        for r in rows:
            prompt = (f"MESSAGE_TIME: {r.get('time') or datetime.now(TZ).strftime('%A %Y-%m-%d %H:%M')} Europe/Dublin\nAUTHOR: ({r.get('author_role', 'staff')})\n"
                      f"HORSES: {reg}\nRECENT_THREAD (context only): {' | '.join(r.get('context') or [])}\n<message>\n{r['text']}\n</message>")
            try:
                if tier in ROUTING_MODES:  # the production routing path (one interpretation, or routine then escalation)
                    data, _ = await extract(prompt + f"\n<!-- {run_id} -->", [], r["text"], None, {"message_id": r["id"], "job_id": run_id}, mode=tier)
                    got = data.get("items") or []
                else:
                    got = (await llm_json(system_prompt(), prompt + f"\n<!-- {run_id} -->", tier=tier, kind="benchmark", meta={"message_id": r["id"], "job_id": run_id})).get("items") or []
            except Exception as e:
                got = []
                acc["ai_failures"] += [0, 0, 1]
                print("error", r["id"], e)
            score_message(r["expected"], got, acc)
        usage = await db.ai_usage.find({"job_id": run_id}, {"_id": 0}).to_list(None)
        report["tiers"][tier] = {"model": sorted({u["model"] for u in usage}) if usage else None, "requests": len(usage), "seconds": round(time.time() - t0, 1),
                                 "calc_cost_usd": round(sum(u.get("calc_cost_usd") or 0 for u in usage), 5),
                                 "tokens_provider_reported": sum((u.get("actual_input_tokens") or 0) + (u.get("actual_output_tokens") or 0) for u in usage),
                                 "tokens_estimated": sum((u.get("est_input_tokens") or 0) + (u.get("est_output_tokens") or 0) for u in usage),
                                 "billed_cost_usd": None, "dimensions": {k: prf(*v) for k, v in sorted(acc.items())}}
    return report


async def e2e(a):
    import replay
    import ask as askmod
    from ask import AskIn
    sc = json.load(open(a.scenario))
    independent = check_labels([sc], a.allow_unreviewed)
    me = {"user_id": "benchmark", "role": "admin", "name": "Benchmark"}
    await replay.api_reset({"confirm": "RESET REPLAY"}, member=me)
    await replay.load_reference(me, json.load(open(os.path.join(replay.SAMPLE_DIR, sc["reference"]))), sample=True)
    for x in sc["exports"]:
        await replay.import_export(me, x["name"], open(os.path.join(replay.SAMPLE_DIR, x["name"]), "rb").read(), x["group"], sample=True)
    run = {"id": f"bench-e2e-{int(time.time())}", "start": sc["period"]["start"], "end": sc["period"]["end"], "groups": replay.GROUPS, "stage": "benchmark",
           "media": {"photos": True, "voice": True, "documents": True}, "status": "running", "done": 0, "failed": 0, "created_at": datetime.now(TZ).isoformat()}
    await db.replay_runs.insert_one({**run})
    t0 = time.time()
    await replay.run_loop(run["id"])
    CURRENT_ENV.set("replay")
    res = await replay.results(run)
    names = {h["id"]: h["name"] for h in await db.horses.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(None)}
    ops = [o for o in await db.operations.find({"merged_into": None}, {"_id": 0}).to_list(None)]
    charges = await db.charge_candidates.find({}, {"_id": 0}).to_list(None)
    exp, checks = sc["expected"], []

    def chk(kind, ok, detail):
        checks.append({"kind": kind, "ok": bool(ok), "detail": detail})

    for e in exp.get("operations", []):
        hit = [o for o in ops if {names.get(h) for h in o.get("horse_ids") or []} == set(e["horses"]) and re.search(e["title_like"], o.get("title") or "", re.I)]
        chk("operation", hit and (not e.get("state") or hit[0]["state"] == e["state"]), f"{e['title_like']} {e['horses']} → {[(o['title'], o['state']) for o in hit] or 'missing'}")
        if hit and e.get("groups"):
            chk("cross_group_link", len(set(hit[0].get("channel_ids") or [])) >= e["groups"], f"{e['title_like']}: evidence from {len(set(hit[0].get('channel_ids') or []))} group(s), expected {e['groups']}")
        if len(hit) > 1:
            chk("duplicate_operation", False, f"{e['title_like']} appears {len(hit)} times")
    for e in exp.get("no_operations", []):
        hit = [o for o in ops if re.search(e, o.get("title") or "", re.I)]
        chk("incorrect_merge_or_extra", not hit, f"unexpected operation like '{e}': {[o['title'] for o in hit]}")
    for e in exp.get("charges", []):
        hit = [c for c in charges if c["service_code"] == e["service_code"] and names.get(c["horse_id"]) == e["horse"]]
        chk("charge", len(hit) == e.get("count", 1) and all(str(c.get("amount")) == e.get("amount", str(c.get("amount"))) and (not e.get("account") or c.get("account_id") == e["account"]) for c in hit),
            f"{e['service_code']} {e['horse']}: {[(c.get('amount'), c.get('account_id'), c['status']) for c in hit] or 'missing'}")
        if e.get("invoice_matched"):
            chk("invoice_reconciliation", hit and all(c.get("matched_invoice_line_id") for c in hit), f"{e['service_code']} {e['horse']} invoice evidence attached: {[bool(c.get('matched_invoice_line_id')) for c in hit]}")
    for e in exp.get("no_charges_for", []):
        hit = [c for c in charges if names.get(c["horse_id"]) == e["horse"] and (not e.get("service_code") or c["service_code"] == e["service_code"])]
        chk("rechargeable_decision", not hit, f"no charge expected for {e}: {[(c['service_code'], c['status']) for c in hit]}")
    chk("open_clarifications", res["open_clarifications"] <= exp.get("max_open_clarifications", 99), f"{res['open_clarifications']} open (max {exp.get('max_open_clarifications')})")
    if "treatment_instructions" in exp:
        chk("treatment_instructions", res["treatment_instructions"] == exp["treatment_instructions"], f"{res['treatment_instructions']} (expected {exp['treatment_instructions']})")
    conf = [c["id"] for c in await db.channels.find({"confidential": True}, {"id": 1}).to_list(None)]
    cm = [m["id"] for m in await db.messages.find({"channel_id": {"$in": conf}}, {"id": 1}).to_list(None)]
    chk("confidential_excluded", await db.ai_usage.count_documents({"message_id": {"$in": cm}}) == 0, f"AI calls on confidential messages: {await db.ai_usage.count_documents({'message_id': {'$in': cm}})}")
    asker = {**(await db.users.find_one({"role": "trainer"}, {"_id": 0})), "env": "replay"}
    for q in exp.get("ask", []):
        out = json.dumps(await askmod.ask(AskIn(question=q["question"], as_of=q.get("as_of")), member=asker)).lower()
        ok = all(s.lower() in out for s in q.get("must_include", [])) and not any(s.lower() in out for s in q.get("must_not_include", []))
        chk("ask", ok, f"{q['question']} @ {q.get('as_of')}: include {q.get('must_include')} exclude {q.get('must_not_include')}")
    if exp.get("dailies"):
        from ledger import dailies2
        for d in exp["dailies"]:
            out = json.dumps(await dailies2(date=d["date"], member=asker)).lower()
            chk("dailies", all(s.lower() in out for s in d.get("must_include", [])) and not any(s.lower() in out for s in d.get("must_not_include", [])),
                f"Dailies {d['date']}: include {d.get('must_include')} exclude {d.get('must_not_include')}")
    by = defaultdict(lambda: [0, 0])
    for c in checks:
        by[c["kind"]][0 if c["ok"] else 1] += 1
    return {"kind": "end_to_end", "scenario": a.scenario, "independent": independent,
            "label_note": None if independent else "NOT independent — developer-written scenario, indicative only",
            "seconds": round(time.time() - t0), "passed": sum(c["ok"] for c in checks), "failed": sum(not c["ok"] for c in checks),
            "by_kind": {k: {"pass": v[0], "fail": v[1]} for k, v in by.items()}, "checks": checks, "pipeline_results": res}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["extract", "e2e"])
    ap.add_argument("--labels")
    ap.add_argument("--scenario")
    ap.add_argument("--split", default="test")
    ap.add_argument("--tiers", default="advanced_only,intelligent,routine_only")
    ap.add_argument("--allow-unreviewed", action="store_true")
    a = ap.parse_args()
    if not env_switch_allowed():
        sys.exit("REFUSED: benchmark runs only in preview")
    CURRENT_ENV.set("replay")
    rep = asyncio.run(extract(a) if a.mode == "extract" else e2e(a))
    out = f"/app/test_reports/benchmark_{a.mode}_{int(time.time())}.json"
    json.dump(rep, open(out, "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in rep.items() if k not in ("checks",)}, indent=1, default=str)[:3500])
    for c in rep.get("checks", []):
        print(("PASS " if c["ok"] else "FAIL ") + c["kind"] + ": " + c["detail"][:160])
    print("report:", out)
