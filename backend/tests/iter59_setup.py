# Iteration 59 setup (preview DB, fictional TEST_ data in private 'TEST_Audit57 sandbox' channel): two Other Medication 'as needed'
# instructions (one to withdraw from Dailies, one to stop from chat), one to Schedule (regression), two horses for Leavers. Writes /tmp/iter59.json.
import os, json, uuid, requests
B = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
s = requests.Session()
s.post(B + "/api/preview-role", json={"role": "trainer"})
today = s.get(B + "/api/meds/day").json()["today"]
cid = json.load(open("/tmp/iter58.json"))["cid"]
out = {"today": today, "cid": cid}
H = {}
for n in ["TEST_Wd59", "TEST_Stop59", "TEST_Sched59", "TEST_OatsA59", "TEST_OatsB59"]:
    r = s.post(B + "/api/horses", json={"name": n}); H[n] = r.json().get("id") or r.json().get("horse", {}).get("id"); print(n, r.status_code)
out["horses"] = H
M = {}
for k, h, p in [("wd", "TEST_Wd59", "TEST_Danilon59"), ("stop", "TEST_Stop59", "TEST_Equi59"), ("sched", "TEST_Sched59", "TEST_Bute59")]:
    r = s.post(B + f"/api/channels/{cid}/structured", json={"client_id": str(uuid.uuid4()), "type": "other_medication",
        "entries": [{"horse_id": H[h], "values": {"product": p, "start": today, "dose": "1 sachet", "frequency": "as needed", "status": "Instructed"}}]})
    print(k, r.status_code, r.text[:200]); M[k] = r.json().get("id")
out["msgs"] = M
json.dump(out, open("/tmp/iter59.json", "w"), indent=1)
print(json.dumps(out, indent=1))
