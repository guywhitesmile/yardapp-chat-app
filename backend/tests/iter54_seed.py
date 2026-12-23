# iteration 54: create fictional farrier (1 horse) + clipping (2 horses) work for today via structured chat input; show dailies rows
import json, sys, uuid, os, requests, datetime
U = open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0].rstrip("/") + "/api"
CH = "d1c23e60-0f74-4558-9b9d-213337745b52"
H1, H2, H3 = "a657e7de-ad15-4cf1-845c-4b0479ff8c14", "4194cae3-b7e4-4e1d-836f-55812ce235e7", "e0d1b0b9-0df3-41aa-9fee-10146b930e04"


def post(t, entries):
    r = requests.post(f"{U}/channels/{CH}/structured", json={"client_id": "TEST_" + uuid.uuid4().hex, "type": t, "entries": entries})
    print(t, r.status_code, r.text[:300])
    return r.json()


cmd = sys.argv[1]
day = sys.argv[2] if len(sys.argv) > 2 else None
if cmd == "seed":
    out = {}
    out["farrier"] = post("farrier", [{"horse_id": H1, "values": {"activity": "Full set", "date": day}, "note": "TEST_iter54 farrier"}])
    out["clip"] = post("clipping", [{"horse_id": H2, "values": {"clip": "Full", "date": day}, "note": "TEST_iter54 clip"},
                                    {"horse_id": H3, "values": {"clip": "Full", "date": day}, "note": "TEST_iter54 clip"}])
    json.dump({k: v.get("id") for k, v in out.items()}, open("/tmp/iter54_msgs.json", "w"))
elif cmd == "show":
    d = requests.get(f"{U}/dailies2?date={day}").json()
    for g, rows in d["groups"].items():
        for r in rows:
            if g in ("services",) or "TEST" in json.dumps(r):
                print(g, r.get("row_id"), r.get("op_id"), r.get("category"), r.get("state"), r.get("horses"), r.get("title"), r.get("options"), r.get("moved_to"), r.get("moved_from"), r.get("last_outcome"))
elif cmd == "attn":
    print(json.dumps(requests.get(f"{U}/dailies/attention?date={day}").json(), indent=1)[:3000])
