# Horse record redesign: post structured chat messages for Minella Machine (and withdraw them). Usage: python horse_record_seed.py create|delete|state
import json, os, sys, uuid, datetime, requests
BASE = [l.split("=", 1)[1].strip() for l in open("/app/frontend/.env") if l.startswith("REACT_APP_BACKEND_URL")][0].rstrip("/")
CID = "ede41fc5-f183-4ff4-a1f9-50992852b57b"
HID = "69602a27-d1a3-47ae-a7a2-44901924435d"
IDS = "/tmp/horse_record_mids.json"
s = requests.Session()


def post(t, entries):
    r = s.post(f"{BASE}/api/channels/{CID}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": t, "entries": entries}, timeout=60)
    print(t, r.status_code, r.text[:300])
    r.raise_for_status()
    return r.json()["id"]


def state():
    h = s.get(f"{BASE}/api/horses/{HID}", timeout=60).json()
    ops = s.get(f"{BASE}/api/operations?horse_id={HID}", timeout=60).json()
    live = lambda xs: [x for x in (xs or []) if not x.get("withdrawn")]
    print("name", h.get("name"), "status", h.get("status"), "barn", h.get("barn_id"), "loc", (h.get("location") or {}).get("label"))
    print("measurements", [(m.get("type"), m.get("value"), m.get("notes"), (m.get("source") or {}).get("message_id")) for m in live(h.get("measurements"))])
    print("observations", [(o.get("category"), o.get("text")) for o in live(h.get("observations"))])
    print("treatments", [(t.get("product"), t.get("status"), t.get("start_date"), t.get("end_date"), t.get("op_id")) for t in live(h.get("treatments"))])
    print("ops", len(ops), [(o.get("category"), o.get("group"), o.get("state"), o.get("title"), o.get("withdrawn")) for o in ops[:15]])


if sys.argv[1] == "create":
    today = datetime.date.today()
    mids = [post("temperatures", [{"horse_id": HID, "temperature": 38.1}]),
            post("temperatures", [{"horse_id": HID, "temperature": 38.4, "note": "TEST slightly warm after work"}]),
            post("temperatures", [{"horse_id": HID, "temperature": 37.9}]),
            post("oats_left", [{"horse_id": HID, "note": "TEST left half the evening feed"}]),
            post("antepsin", [{"horse_id": HID, "start_date": str(today + datetime.timedelta(days=2)), "last_date": str(today + datetime.timedelta(days=6))}])]
    old = json.load(open(IDS)) if os.path.exists(IDS) else []
    json.dump(old + mids, open(IDS, "w"))
    print("MIDS", mids)
elif sys.argv[1] == "delete":
    for mid in json.load(open(IDS)):
        r = s.post(f"{BASE}/api/messages/{mid}/delete", json={"scope": "everyone"}, timeout=60)
        print("delete", mid, r.status_code, r.text[:200])
else:
    state()
