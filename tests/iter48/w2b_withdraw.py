# iter48 W2b: withdrawn (message deleted) + cancelled courses: not due, can't be confirmed, given dose stays in history
import json, uuid
from lib import call, DB
H = json.load(open("/tmp/iter48_horses.json")); A, Bv = H["TEST_Iter48 Alpha"], H["TEST_Iter48 Bravo"]
ia = DB.treatment_instructions.find_one({"horse_id": A}, {"_id": 0}); ib = DB.treatment_instructions.find_one({"horse_id": Bv}, {"_id": 0})
mid = ia["source"]["message_id"]; print("msg", mid, "same message for B?", ib["source"]["message_id"] == mid)
r = call("admin", "POST", f"/messages/{mid}/delete", json={"scope": "everyone"}); print("delete msg", r.status_code, r.text[:200])
#r = call("admin", "POST", f"/meds/courses/{ib['id']}/cancel", json={"reason": "TEST_ stopped by vet"}); print("cancel B", r.status_code, r.text[:150])
for dt in ("2026-12-23", "2026-12-24"):
    d = call("admin", "GET", "/meds/day", params={"date": dt}).json(); s = json.dumps(d)
    print(dt, "A listed:", A in s, "B listed:", Bv in s)
    for sec in d["sections"]:
        for row in sec.get("rows", []):
            if row["horse"]["id"] in (A, Bv): print("   row", row["horse"]["name"], row.get("phase"), "can_confirm", row.get("can_confirm"), "given", row.get("given"), row.get("status"))
for ins, nm in ((ia, "A"), (ib, "B")):
    r = call("staff_a", "POST", "/meds/confirm", json={"client_id": f"TEST_{uuid.uuid4()}", "instruction_id": ins["id"], "date": "2026-12-23", "tubes": 1}); print("confirm today", nm, r.status_code, r.text[:140])
for hid, nm in ((A, "A"), (Bv, "B")):
    h = call("admin", "GET", f"/horses/{hid}").json()
    print(nm, "treatments", [(t["product"], t.get("status"), t.get("withdrawn"), t["course"]["status"]) for t in h["treatments"]], "adms", [(a["product"], a.get("tubes"), a.get("status")) for a in h["administrations"]])
print("adm count", DB.administrations.count_documents({"horse_id": {"$in": [A, Bv]}}))
