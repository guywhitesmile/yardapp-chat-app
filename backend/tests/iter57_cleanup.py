# Iteration 57 cleanup (main preview DB): delete my TEST_ channel's messages for everyone, archive my TEST_ horses, restore trainer role
import os, json, requests
B = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
c = json.load(open("/tmp/iter57.json"))
s = requests.Session()
s.post(B + "/api/preview-role", json={"role": "trainer"})
r = s.get(f"{B}/api/channels/{c['cid']}/messages")
print("list", r.status_code)
d = r.json()
msgs = d if isinstance(d, list) else d.get("messages") or d.get("items") or []
for m in msgs:
    if m.get("kind") == "structured" and "TEST_" in (m.get("text") or ""):
        x = s.post(f"{B}/api/messages/{m['id']}/delete", json={"scope": "everyone"})
        print("del", m["id"][:8], x.status_code, x.text[:80] if x.status_code != 200 else "")
for n, hid in c["horses"].items():
    x = s.post(f"{B}/api/horses/{hid}/status", json={"status": "archived"})
    print("archive", n, x.status_code, x.text[:80] if x.status_code != 200 else "")
md = s.get(B + "/api/meds/day").json()
left = [r["horse"]["name"] for sec in md["sections"] for r in sec["rows"] if r["horse"]["name"].startswith("TEST_")] + [x["horse"]["name"] for x in md["clarify"] if x["horse"]["name"].startswith("TEST_")]
print("TEST rows left in meds day:", left)
