# Iteration 58 setup (preview DB, fictional TEST_ data in the private 'TEST_Audit57 sandbox' channel): open-ended meds, clarify-after-start,
# multi-dose log, chat-only Recent activity (bandages / trot-up), empty horse. Writes /tmp/iter58.json.
import os, json, uuid, requests
from datetime import date, timedelta
B = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
s = requests.Session()
s.post(B + "/api/preview-role", json={"role": "trainer"})
today = s.get(B + "/api/meds/day").json()["today"]
d = lambda n: (date.fromisoformat(today) + timedelta(days=n)).isoformat()
out = {"today": today, "yest": d(-1), "d2": d(-2), "tomorrow": d(1)}
cid = json.load(open("/tmp/iter57.json"))["cid"]
out["cid"] = cid
H = {}
for n in ["TEST_Once58", "TEST_Clar58", "TEST_Unclr58", "TEST_Abx58", "TEST_Pepti58", "TEST_Bandy58", "TEST_Empty58", "TEST_OmOpen58"]:
    r = s.post(B + "/api/horses", json={"name": n}); H[n] = r.json().get("id") or r.json().get("horse", {}).get("id"); print(n, r.status_code)
out["horses"] = H
def post(t, entries):
    r = s.post(B + f"/api/channels/{cid}/structured", json={"client_id": str(uuid.uuid4()), "type": t, "entries": entries})
    print(t, r.status_code, r.text[:200] if r.status_code != 200 else ""); return r
M = {}
def keep(k, r):
    if r.status_code == 200: M[k] = r.json()["id"]
keep("once", post("other_medication", [{"horse_id": H["TEST_Once58"], "values": {"product": "TEST_Bute58", "start": today, "dose": "1 sachet", "frequency": "Once daily", "status": "Instructed"}}]))
keep("clar", post("other_medication", [{"horse_id": H["TEST_Clar58"], "values": {"product": "TEST_Danilon58", "start": d(-2), "dose": "1 sachet", "frequency": "as needed", "status": "Instructed"}}]))
keep("unclr", post("other_medication", [{"horse_id": H["TEST_Unclr58"], "values": {"product": "TEST_Equipalazone58", "start": today, "dose": "1 sachet", "frequency": "as needed", "status": "Instructed"}}]))
keep("abx", post("antibiotics", [{"horse_id": H["TEST_Abx58"], "start_date": today, "product": "Wondercef"}]))
keep("omopen", post("other_medication", [{"horse_id": H["TEST_OmOpen58"], "values": {"product": "TEST_Gastro58", "start": today, "dose": "1 scoop", "frequency": "Once daily", "status": "Instructed"}}]))
keep("pepti", post("peptizole", [{"horse_id": H["TEST_Pepti58"], "start_date": d(-1), "last_date": d(1)}]))
keep("bandage", post("bandages", [{"horse_id": H["TEST_Bandy58"], "values": {"type": "Poultice", "location": "N/F", "start": today}}]))
keep("trot", post("trot_up", [{"horse_id": H["TEST_Bandy58"], "values": {"mode": "Instruction", "when": "Morning", "date": today}}]))
out["msgs"] = M
json.dump(out, open("/tmp/iter58.json", "w"), indent=1)
print(json.dumps(out, indent=1))
