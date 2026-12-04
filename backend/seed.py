"""Synthetic, clearly fictional demo dataset. Run `python seed.py` to (re)create Clerk demo accounts and data."""
import os
import secrets
import json
import random
import asyncio
import urllib.request
from datetime import timedelta, datetime, timezone

from core import db, uid, now_dt, now_iso, TZ, today_local, YARD_ID, local_to_utc, get_config, set_config, parse_dt, record_event

DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(24)
STAFF = [
    ("trainer", "Henry (demo trainer)", "trainer", ["A", "B", "C", "D"]),
    ("accounts", "Heather (demo accounts)", "accounts", []),
    ("barn_a", "Siobhán Byrne", "barn_manager", ["A", "B"]),
    ("barn_c", "Ciarán Walsh", "barn_manager", ["C", "D"]),
    ("staff_a", "Aoife Murphy", "yard_staff", ["A"]),
    ("staff_b", "Pádraig Kelly", "yard_staff", ["B"]),
    ("staff_c", "Niamh O'Brien", "yard_staff", ["C"]),
    ("staff_d", "Gráinne Ryan", "yard_staff", ["D"]),
    ("racing", "Seán Doyle", "racing_office", []),
    ("vet", "Orla Fitzgerald (vet)", "vet", []),
    ("hs", "Declan Power", "hs_manager", []),
    ("admin_demo", "Demo Admin", "admin", []),
]
LOGIN_KEYS = {"trainer", "accounts", "barn_a", "staff_a", "racing", "vet", "hs", "admin_demo"}
GROUPS = [("Work", "work.jpg", "all"), ("Racing", "racing.jpg", "all"), ("Horses for clipping", "clipping.jpg", "all"),
          ("Ted / Chiropractor", "chiro.jpg", "all"), ("Gallops and Entries", "gallops.jpg", "all"), ("H de B Travel", "travel.jpg", "all"),
          ("Knockeen Accidents", None, "restricted")]
A = ["Minella", "Knockeen", "Comeragh", "Copper", "Tramore", "Dungarvan", "Lismore", "Suir", "Blackwater", "Gaultier", "Ardmore", "Kilmeadan",
     "Portlaw", "Mahon", "Bunmahon", "Clonea", "Helvick", "Ballyduff", "Glencairn", "Rathgormack"]
B = ["Machine", "Lad", "Echo", "Rambler", "Tide", "Spirit", "Lantern", "Harbour", "Breeze", "Chorus", "Ridge", "Valley", "Flyer", "Legend",
     "Quest", "Arrow", "Dancer", "Rocket", "Whisper", "Storm"]


def clerk(path, body=None, method="POST"):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": "Bearer " + os.environ["CLERK_SECRET_KEY"], "Content-Type": "application/json", "User-Agent": "emergent-seed"})
    return json.load(urllib.request.urlopen(req))


def ensure_clerk_users() -> dict:
    ids = {}
    for key, name, role, _ in STAFF:
        if key not in LOGIN_KEYS:
            continue
        email = f"{key.replace('_', '')}+clerk_test@example.com"
        found = clerk(f"/users?email_address={urllib.request.quote(email)}", method="GET")
        if found:
            ids[key] = found[0]["id"]
        else:
            u = clerk("/users", {"email_address": [email], "password": DEMO_PASSWORD, "skip_password_checks": True,
                                 "first_name": name.split(" (")[0].split()[0], "last_name": " ".join(name.split(" (")[0].split()[1:]) or "Demo"})
            ids[key] = u["id"]
    return ids


async def seed(reset: bool = False):
    if reset:
        keep = {"users": {"demo": {"$ne": True}}, "config": {"key": {"$nin": ["demo_accounts"]}}}
        for c in await db.list_collection_names():
            if c in ("users", "config"):
                await db[c].delete_many({"demo": True} if c == "users" else {"key": {"$nin": ["demo_accounts", "notifications", "thresholds", "decision_rights", "feature_flags"]}})
            elif c not in ("audit",):
                await db[c].delete_many({})
        _ = keep
    elif await db.channels.count_documents({}) > 0:
        return
    from core import uid as _u
    ids = await get_config("demo_accounts", {}) or {}
    rnd = random.Random(42)
    t0 = now_iso()
    barns = [{"id": b, "name": n, "manager_id": None} for b, n in [("A", "Top Yard"), ("B", "Bottom Yard"), ("C", "New Barn"), ("D", "Paddock Barn")]]
    users = {}
    for key, name, role, barn_ids in STAFF:
        user_id = ids.get(key) or f"demo_{key}"
        users[key] = {"user_id": user_id, "id": user_id, "name": name, "role": role, "barn_ids": barn_ids, "active": True, "demo": True,
                      "email": f"{key.replace('_', '')}+clerk_test@example.com" if key in LOGIN_KEYS else "", "env": "preview",
                      "incident_access": role == "hs_manager", "created_at": t0, "yard_id": YARD_ID}
        await db.users.update_one({"user_id": user_id}, {"$set": users[key]}, upsert=True)
    barns[0]["manager_id"] = barns[1]["manager_id"] = users["barn_a"]["user_id"]
    barns[2]["manager_id"] = barns[3]["manager_id"] = users["barn_c"]["user_id"]
    await db.barns.insert_many([dict(b) for b in barns])
    start = (now_dt().astimezone(TZ).date() - timedelta(days=60)).isoformat()
    for k, b in [("staff_a", "A"), ("staff_b", "B"), ("staff_c", "C"), ("staff_d", "D")]:
        await db.staff_assignments.insert_one({"id": _u(), "user_id": users[k]["user_id"], "barn_id": b, "shift": "am", "role": "lead", "start_date": start, "end_date": None})
    for k, b in [("staff_a", "A"), ("staff_c", "C"), ("staff_d", "D")]:
        await db.staff_assignments.insert_one({"id": _u(), "user_id": users[k]["user_id"], "barn_id": b, "shift": "pm", "role": "lead", "start_date": start, "end_date": None})
    # Barn B PM deliberately unallocated -> manager triage demo
    names = [f"{a} {b}" for a in A for b in B]
    rnd.shuffle(names)
    names = list(dict.fromkeys(["Minella Machine", "Minella Mist", "Knockeen Lantern", "Copper Tide"] + names))[:196]
    horses = []
    for i, n in enumerate(names):
        h = {"id": _u(), "yard_id": YARD_ID, "name": n, "stable_name": n.split()[-1] if i % 7 == 0 else "", "aliases": [],
             "external_yardman_id": f"YM{10000 + i}" if i % 3 else "", "external_id_verified": False, "sex": rnd.choice(["gelding", "mare", "filly", "colt"]),
             "date_of_birth": f"{rnd.randint(2017, 2022)}-0{rnd.randint(1, 9)}-1{rnd.randint(0, 9)}", "status": "active", "barn_id": "ABCD"[i % 4],
             "location": {"type": "yard", "label": "Knockeen (home)"}, "monitoring": ["temperature"] if i < 12 else [], "created_at": t0, "updated_at": t0, "version": 1}
        horses.append(h)
    horses[0]["aliases"] = ["Machine", "MM"]
    horses[0]["barn_id"] = "A"
    horses[1]["barn_id"] = "B"
    horses.append({**horses[5], "id": _u(), "name": "Unnamed 2023 filly (out of Comeragh Echo)", "unnamed_id": "UN-23-04", "aliases": ["the Echo filly"],
                   "stable_name": "", "external_yardman_id": "", "monitoring": []})
    await db.horses.insert_many([dict(h) for h in horses])
    H = {h["name"]: h for h in horses}
    accs = [{"id": _u(), "name": n, "external_ref": f"OWN-{i:03d}"} for i, n in enumerate(["Fictional Racing Syndicate", "Comeragh Partnership (demo)",
                                                                                           "M. Ní Fhlannagáin (demo)", "Suir Valley Bloodstock (demo)", "Dungarvan Friends (demo)"])]
    await db.accounts.insert_many([dict(a) for a in accs])
    for i, h in enumerate(horses):
        if i == 2:
            await db.horse_owners.insert_many([{"id": _u(), "horse_id": h["id"], "account_id": accs[1]["id"], "share": "0.5", "from": "2020-01-01", "to": None},
                                               {"id": _u(), "horse_id": h["id"], "account_id": accs[2]["id"], "share": "0.5", "from": "2020-01-01", "to": None}])
        else:
            await db.horse_owners.insert_one({"id": _u(), "horse_id": h["id"], "account_id": accs[i % len(accs)]["id"], "share": "1", "from": "2020-01-01", "to": None})
    rules = [("CLIP", "Full clip (synthetic rate)", "clipping", "45.00", True, "per_service"), ("FARR", "Farrier — full set (synthetic rate)", "farrier", "80.00", True, "per_service"),
             ("CHIRO", "Chiropractor session (synthetic rate)", "chiropractor", "60.00", True, "per_service"),
             ("MED-ADMIN", "Medication administration fee (awaiting office sign-off)", "administration", None, False, "per_administration")]
    for code, name, st, price, ok, basis in rules:
        await db.charge_rules.insert_one({"id": _u(), "code": code, "name": name, "service_type": st, "unit": "each", "unit_price": price, "vat_rate": "0.23",
                                          "tax_treatment": "standard", "basis": basis, "effective_from": "2026-01-01", "effective_to": None, "account_ids": [],
                                          "external_code": f"YMSVC-{code}", "office_signed_off": ok, "status": "active", "version": 1, "created_at": t0, "synthetic": True})
    chans = {}
    restricted = {users[k]["user_id"] for k in ("trainer", "barn_a", "barn_c", "hs", "admin_demo")}
    admins = [u["user_id"] for u in await db.users.find({"role": "admin", "demo": {"$ne": True}}, {"_id": 0}).to_list(20)]
    for i, (name, photo, scope) in enumerate(GROUPS):
        cid = _u()
        chans[name] = cid
        await db.channels.insert_one({"id": cid, "name": name, "type": "group", "photo": f"/img/{photo}" if photo else None, "icon": "shield" if not photo else None,
                                      "sort_order": i, "confidential": False, "restricted": scope == "restricted", "created_at": t0, "yard_id": YARD_ID})
        members = [u["user_id"] for u in users.values()] if scope == "all" else list(restricted)
        for m in set(members + admins):
            await db.memberships.insert_one({"id": _u(), "channel_id": cid, "user_id": m, "pinned": False, "archived": False, "favorite": name == "Work",
                                             "last_read_at": None})
    now = now_dt()
    msgs = [("H de B Travel", "racing", "Ferry booking confirmed — Rosslare 21:00 sailing, ref in Travel.", 26 * 60),
            ("Knockeen Accidents", "hs", "Report updated — slip near the wash box, no injuries. Details in Incidents.", 25 * 60),
            ("Gallops and Entries", "racing", "Entries for the weekend are on the list in Racing.", 190),
            ("Ted / Chiropractor", "barn_a", "Next visit confirmed — Ted is in Thursday morning.", 120),
            ("Horses for clipping", "barn_c", "Clipping list updated", 45),
            ("Racing", "racing", "Tomorrow's racing arrangements", 22), ("Work", "staff_a", "Morning lots all out, Copper Tide a bit fresh.", 30),
            ("Work", "trainer", "Minella Machine to trot at 4pm", 8)]
    for ch, who, text, mins in msgs:
        await db.messages.insert_one({"id": _u(), "channel_id": chans[ch], "author_id": users[who]["user_id"], "text": text, "kind": "text", "client_id": _u(),
                                      "reply_to": None, "attachment_ids": [], "mentions": [], "reactions": {}, "acks": [], "transcript": None,
                                      "created_at": (now - timedelta(minutes=mins)).isoformat(), "seed": True})
    # operational records via real workflows
    from tasks import create_task
    from treatments import create_instruction, activate, record_administration, AdminIn, add_measurement
    from ops import create_service_requests, complete_service_request
    from accounts import ym_sync
    tr, va = users["trainer"], users["vet"]
    loc = now.astimezone(TZ)
    trot = (loc.replace(hour=16, minute=0, second=0, microsecond=0) + (timedelta(days=1) if loc.hour >= 16 else timedelta())).astimezone(timezone.utc).isoformat()
    from core import tasks_enabled
    from ai import commit_item
    if tasks_enabled():
        await create_task(tr, {"title": "Trot up Minella Machine for Henry", "horse_ids": [H["Minella Machine"]["id"]], "due_at": trot, "priority": "high"}, {"seed": True})
        await create_task(tr, {"title": "Check Knockeen Lantern's off-fore after work", "horse_ids": [H["Knockeen Lantern"]["id"]],
                               "due_at": (now - timedelta(hours=2)).isoformat()}, {"seed": True})
        await create_task(tr, {"title": "Pick up spare girths from saddler", "horse_ids": []}, {"seed": True})
    else:
        tm = await db.messages.find_one({"text": "Minella Machine to trot at 4pm"}, {"_id": 0, "id": 1, "channel_id": 1}) or {}
        await commit_item(tr, {"type": "instruction", "title": "Trot up Minella Machine for Henry", "horses": [{"horse_id": H["Minella Machine"]["id"]}],
                               "due_local": parse_dt(trot).astimezone(TZ).strftime("%Y-%m-%dT%H:%M")},
                          {"message_id": tm.get("id"), "channel_id": tm.get("channel_id"), "seed": True})
        await commit_item(tr, {"type": "instruction", "title": "Give Knockeen Lantern two easy days and get the vet to look at his off-fore tomorrow",
                               "horses": [{"horse_id": H["Knockeen Lantern"]["id"]}]}, {"seed": True})
    y = (loc.date() - timedelta(days=1)).isoformat()
    ins = await create_instruction(va, {"horse_id": H["Minella Machine"]["id"], "product": "Phenylbutazone (synthetic)", "dose": "2", "unit": "g", "route": "oral",
                                        "frequency": "twice daily", "times_local": ["07:30", "17:30"], "start_date": y,
                                        "end_date": (loc.date() + timedelta(days=1)).isoformat(), "prescriber": "Orla Fitzgerald (vet)", "reason": "Synthetic demo course",
                                        "charge_code": "MED-ADMIN", "withdrawal_info": {"source": "not yet verified", "jurisdiction": "IRE"}}, {"seed": True})
    await activate(va, ins["id"])
    occ = await db.administrations.find({"instruction_id": ins["id"]}, {"_id": 0}).sort("due_at", 1).to_list(10)
    sa = {**users["staff_a"]}
    await record_administration(sa, occ[0]["id"], AdminIn(status="given", actual_dose="2", unit="g", route="oral", administered_at=occ[0]["due_at"]), {"seed": True})
    await record_administration(sa, occ[1]["id"], AdminIn(status="refused", reason="Wouldn't take it in feed; vet informed"), {"seed": True})
    await create_instruction(va, {"horse_id": H["Copper Tide"]["id"], "product": "Altrenogest (synthetic)", "route": "oral", "start_date": today_local(),
                                  "prescriber": "Orla Fitzgerald (vet)"}, {"seed": True})
    for h in horses[:7]:
        await add_measurement(sa if h["barn_id"] == "A" else users["barn_a"], {"horse_id": h["id"], "type": "temperature", "value": rnd.choice(["37.6", "37.9", "38.1", "38.7"]),
                                                                               "unit": "C", "occurred_at": (now - timedelta(hours=3)).isoformat()}, {"seed": True})
    reqs = await create_service_requests(users["barn_c"], {"service": "clipping", "horse_ids": [horses[i]["id"] for i in (2, 6, 10, 14)], "detail": "full clip"}, {"seed": True})
    await complete_service_request(users["barn_c"], reqs[0]["id"], "Full clip done", (now - timedelta(days=1)).isoformat())
    await complete_service_request(users["barn_c"], reqs[1]["id"], "Hunter clip", (now - timedelta(days=1)).isoformat())
    await db.yardman_mock_transactions.insert_one({"id": _u(), "external_id": "YM-T-0001", "horse_id": horses[6]["id"], "account_id": accs[6 % 5]["id"],
                                                   "service_code": "CLIP", "service_date": y, "quantity": "1", "amount": "45.00", "reference": "",
                                                   "entered_by": "Manually entered in Yardman by office (synthetic)", "label": "MOCK", "created_at": now_iso()})
    await ym_sync(users["accounts"])
    from accounts import potential_charges
    for ch, who, text, code, hname, hint in [("Ted / Chiropractor", "barn_a", "Ted did Copper Tide's back this morning, much freer behind", "CHIRO", "Copper Tide", "Chiropractor visit"),
                                             ("Work", "staff_a", "Farrier replaced Knockeen Lantern's front shoe after second lot", "FARR", "Knockeen Lantern", "Replace front shoe")]:
        mid = _u()
        await db.messages.insert_one({"id": mid, "channel_id": chans[ch], "author_id": users[who]["user_id"], "text": text, "kind": "text", "client_id": _u(),
                                      "reply_to": None, "attachment_ids": [], "mentions": [], "reactions": {}, "acks": [], "transcript": None,
                                      "created_at": (now - timedelta(minutes=50)).isoformat(), "seed": True})
        from activities import create_activity
        await create_activity(users[who], {"type": "activity_completed", "title": hint, "notes": text, "confidence": 0.9},
                              [H[hname]["id"]], {"message_id": mid, "channel_id": chans[ch], "text": text, "at": (now - timedelta(minutes=50)).isoformat(), "seed": True},
                              completed=True)
        await potential_charges(users[who]["user_id"], [H[hname]["id"]], code, hint, today_local(), {"message_id": mid, "channel_id": chans[ch], "seed": True}, f"seed|{mid}")

    races = [("Punchestown", "Synthetic Novice Hurdle", 2), ("Fairyhouse", "Synthetic Beginners Chase", 5)]
    for course, rn, d in races:
        rd = (loc.date() + timedelta(days=d)).isoformat()
        rid = _u()
        await db.races.insert_one({"id": rid, "course": course, "race_name": rn, "date": rd, "jurisdiction": "IRE", "entry_deadline": rd, "declaration_deadline": rd,
                                   "source": "synthetic", "status": "planned", "created_at": t0, "version": 1})
        await db.race_entries.insert_one({"id": _u(), "race_id": rid, "horse_id": horses[3 + d]["id"], "status": "suggested", "jockey": "", "validated_by_office": False,
                                          "checklist": {"before_departure": [{"item": "Passport packed", "done": False}, {"item": "Colours packed", "done": False}],
                                                        "at_course": [{"item": "Declared & weighed", "done": False}], "after_race": [{"item": "Post-race check", "done": False}]},
                                          "jockey_feedback": "", "eligibility": "requires human review", "created_at": t0, "version": 1})
    await db.trips.insert_one({"id": _u(), "name": "Cheltenham trip (synthetic)", "destination": "Cheltenham", "coordinator_id": users["racing"]["user_id"],
                               "vehicle": "Lorry 2", "itinerary": "Knockeen → Rosslare → Fishguard → Cheltenham", "horse_ids": [horses[4]["id"], horses[8]["id"]],
                               "staff_ids": [users["staff_a"]["user_id"], users["staff_c"]["user_id"]], "movement_kind": "temporary", "status": "planned",
                               "depart_at": (now + timedelta(days=3)).isoformat(), "return_at": (now + timedelta(days=7)).isoformat(),
                               "bookings": [{"type": "ferry", "ref": "SYN-FERRY-4471", "details": "Rosslare–Fishguard 21:00, 2 passengers, 1 lorry"}],
                               "checklist": [{"item": i, "done": False} for i in ["Passports", "Equipment", "Loading", "Arrival confirmed", "Return confirmed"]],
                               "changes": [], "created_at": t0, "updated_at": t0, "version": 1})
    await db.incidents.insert_one({"id": _u(), "occurred_at": (now - timedelta(days=1)).isoformat(), "location": "Wash box, Top Yard",
                                   "description": "Staff member slipped on wet concrete. Synthetic record.", "injured_person": "Synthetic person", "reporter_id": users["staff_a"]["user_id"],
                                   "witness_statements": [], "actions": [], "report_status": "open", "formal_report_status": "not_started", "confidential": True,
                                   "created_at": t0, "updated_at": t0, "version": 1})


async def main():
    ids = ensure_clerk_users()
    await set_config("demo_accounts", ids, "seed")
    await seed(reset=True)
    print("seeded", len(ids), "demo logins")


if __name__ == "__main__":
    from safety import require_preview
    require_preview("seed demo data", destructive=True)
    asyncio.run(main())
