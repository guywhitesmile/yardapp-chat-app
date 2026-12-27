# UI seed/cleanup for "Changes to arrangements" banner (main preview DB, TEST_ horses only). Usage: python ui_seed_arrangements.py seed|clean
import json, os, sys, uuid
from datetime import date, timedelta
import requests
BASE = open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0].rstrip("/")
S = requests.Session()
STATE = "/tmp/arr_ui_state.json"


def ok(r):
    assert r.status_code == 200, f"{r.status_code} {r.text[:300]}"
    return r.json()


def call(m, p, **kw):
    return S.request(m, BASE + p, timeout=60, **kw)


def role(r):
    ok(call("POST", "/api/preview-role", json={"role": r}))


def seed():
    role("trainer")
    t = date.fromisoformat(ok(call("GET", "/api/meds/day"))["date"])
    D = lambda n: (t + timedelta(days=n)).isoformat()
    chs = ok(call("GET", "/api/channels")); chs = chs.get("channels", chs) if isinstance(chs, dict) else chs
    cid = next(c["id"] for c in chs if c["name"] == "Work")
    out = {"horses": [], "ops": {}}

    def make(form, vals, day):
        h = ok(call("POST", "/api/horses", json={"name": "TEST_ARR_" + form.upper()[:4] + "_" + uuid.uuid4().hex[:4], "barn_id": "A"}))
        out["horses"].append(h["id"])
        ok(call("POST", f"/api/channels/{cid}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": form, "entries": [{"horse_id": h["id"], "values": {"date": day, **vals}}]}))
        return h

    a = make("vet_board", {"procedure": "Bloods"}, D(-1))
    b = make("farrier", {"activity": "Full set"}, D(0))
    c = make("clipping", {"clip": "Trace"}, D(0))
    d = make("farrier", {"activity": "Trim"}, D(0))  # stays planned (control)
    role("visiting_vet")
    op = next(r for r in ok(call("GET", f"/api/portal/vet?date={D(-1)}"))["rows"] if a["id"] in r["horse_ids"])["op_id"]
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "reschedule", "new_date": D(4), "reason": "TEST owner away"})); out["ops"]["vet"] = op
    role("farrier")
    op = next(r for r in ok(call("GET", f"/api/portal/farrier?date={D(0)}"))["rows"] if b["id"] in r["horse_ids"])["op_id"]
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "cancel", "reason": "TEST lame"})); out["ops"]["farrier"] = op
    role("clipper")
    op = next(r for r in ok(call("GET", f"/api/portal/clipping?date={D(0)}"))["rows"] if c["id"] in r["horse_ids"])["op_id"]
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "reschedule", "new_date": D(2), "reason": "TEST weather"})); out["ops"]["clip"] = op
    role("trainer")
    out.update({"names": {"vet": a["name"], "farrier": b["name"], "clip": c["name"], "control": d["name"]}, "dates": {"y": D(-1), "t": D(0), "f4": D(4), "f2": D(2)}})
    json.dump(out, open(STATE, "w"))
    print(json.dumps(out, indent=1))


def clean():
    role("trainer")
    from pymongo import MongoClient
    from dotenv import load_dotenv
    load_dotenv("/app/backend/.env")
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    st = json.load(open(STATE))
    for hid in st["horses"]:
        for c in db.list_collection_names():
            db[c].delete_many({"horse_ids": hid}); db[c].delete_many({"horse_id": hid})
        db.horses.delete_one({"id": hid})
    print("cleaned", st["horses"])


{"seed": seed, "clean": clean}[sys.argv[1]]()
