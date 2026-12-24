# Iteration 57 setup: TEST_ horses + private TEST_ channel and structured posts for open-ended meds, oats, bandages, trot-up, cancel/postpone
import os, json, uuid, requests
B = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
s = requests.Session()
out = {}
def p(path, body):
    r = s.post(B + path, json=body); return r
print("role", p("/api/preview-role", {"role": "trainer"}).status_code)
md = s.get(B + "/api/meds/day").json(); today = md["today"]; out["today"] = today
from datetime import date, timedelta
tom = (date.fromisoformat(today) + timedelta(days=1)).isoformat(); out["tomorrow"] = tom
yest = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
H = {}
for n in ["TEST_Ongo Once", "TEST_Ongo Unclear", "TEST_Doxi Open", "TEST_Pepti Dated", "TEST_Oats57", "TEST_Bandy57", "TEST_Farry57"]:
    r = p("/api/horses", {"name": n}); print(n, r.status_code); H[n] = r.json().get("id") or r.json().get("horse", {}).get("id")
out["horses"] = H
r = p("/api/channels", {"name": "TEST_Audit57 sandbox", "member_ids": []}); print("channel", r.status_code, r.text[:200])
cid = r.json().get("id") or r.json().get("channel", {}).get("id"); out["cid"] = cid
def post(t, entries):
    r = p(f"/api/channels/{cid}/structured", {"client_id": str(uuid.uuid4()), "type": t, "entries": entries})
    print(t, r.status_code, r.text[:300] if r.status_code != 200 else (r.json().get("text") or "")[:300]); return r
msgs = {}
def keep(k, r):
    if r.status_code == 200: msgs[k] = r.json()["id"]
keep("om_once", post("other_medication", [{"horse_id": H["TEST_Ongo Once"], "values": {"product": "TEST_Bute57", "start": today, "dose": "1 sachet", "frequency": "Once daily", "status": "Instructed"}}]))
keep("om_unclear", post("other_medication", [{"horse_id": H["TEST_Ongo Unclear"], "values": {"product": "TEST_Danilon57", "start": yest, "dose": "1 sachet", "frequency": "as needed", "status": "Instructed"}}]))
keep("doxi", post("antibiotics", [{"horse_id": H["TEST_Doxi Open"], "start_date": today, "product": "Doxivet"}]))
r = post("peptizole", [{"horse_id": H["TEST_Pepti Dated"], "start_date": today}]); out["pepti_nolast"] = [r.status_code, r.text[:200]]
keep("pepti", post("peptizole", [{"horse_id": H["TEST_Pepti Dated"], "start_date": yest, "last_date": tom}]))
keep("oats", post("oats_left", [{"horse_id": H["TEST_Oats57"], "amount_left": "2", "temperature": 38.4}]))
keep("bandage", post("bandages", [{"horse_id": H["TEST_Bandy57"], "values": {"type": "Poultice", "location": "N/F", "start": today}}]))
keep("trot", post("trot_up", [{"horse_id": H["TEST_Bandy57"], "values": {"mode": "Instruction", "when": "Morning", "date": today}}]))
keep("farr_req", post("farrier", [{"horse_id": H["TEST_Farry57"], "values": {"activity": "Full set", "status": "Requested", "date": tom}}]))
keep("farr_cancel", post("farrier", [{"horse_id": H["TEST_Farry57"], "note": "TEST_ farrier off sick", "values": {"activity": "Full set", "status": "Cancelled", "date": tom}}]))
keep("clip_req", post("clipping", [{"horse_id": H["TEST_Farry57"], "values": {"status": "Needs clipping", "clip": "Hunter", "date": tom}}]))
keep("clip_post", post("clipping", [{"horse_id": H["TEST_Farry57"], "note": "TEST_ too wet next week", "values": {"status": "Postponed", "clip": "Hunter", "date": tom}}]))
out["msgs"] = msgs
json.dump(out, open("/tmp/iter57.json", "w"), indent=1)
print(json.dumps(out, indent=1))
