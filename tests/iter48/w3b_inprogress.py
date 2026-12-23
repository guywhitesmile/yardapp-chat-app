# iter48 W3b: current course with a confirmed dose shows 'Course in progress' + day-by-day log
import json, uuid, time
from lib import call, DB, WORK
H = json.load(open("/tmp/iter48_horses.json")); C = H["TEST_Iter48 Charlie"]
r = call("admin", "POST", f"/channels/{WORK}/structured", json={"client_id": f"TEST_{uuid.uuid4()}", "type": "peptizole",
         "entries": [{"horse_id": C, "horse_name": "TEST_Iter48 Charlie", "start_date": "2026-12-23", "last_date": "2026-12-25"}]})
print("post", r.status_code, r.text[:120])
time.sleep(2)
ins = DB.treatment_instructions.find_one({"horse_id": C}, {"_id": 0, "id": 1})
r = call("staff_a", "POST", "/meds/confirm", json={"client_id": f"TEST_{uuid.uuid4()}", "instruction_id": ins["id"], "date": "2026-12-23", "tubes": 1}); print("confirm", r.status_code)
r = call("staff_a", "POST", "/meds/confirm", json={"client_id": f"TEST_{uuid.uuid4()}", "instruction_id": ins["id"], "date": "2026-12-24", "tubes": 1}); print("confirm tomorrow (expect 422)", r.status_code, r.text[:100])
