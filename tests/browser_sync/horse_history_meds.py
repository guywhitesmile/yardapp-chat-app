# Area G (meds part): an Antepsin course that ended yesterday, with administrations confirmed, on the G horse; then what the horse page says
import sys
import uuid
sys.path.insert(0, "/app/tests/browser_sync")
from sync_lib import DB, D, call, structured, today  # noqa: E402

h = DB.horses.find_one({"name": "Minella Machine"}, {"_id": 0, "id": 1, "name": 1})
T = today()
r = structured("demo_trainer", "antepsin", [{"horse_id": h["id"], "start_date": D(-2), "last_date": D(-1)}])
print("antepsin course D-2..D-1", r.status_code, r.text[:200])
ins = DB.treatment_instructions.find_one({"horse_id": h["id"], "product": {"$regex": "Antepsin", "$options": "i"}}, sort=[("created_at", -1)])
print("instruction", ins and {k: ins.get(k) for k in ("id", "product", "start_date", "end_date", "status")})
for day in (D(-2), D(-1)):
    c = call("demo_barn_a", "POST", "/api/meds/confirm", json={"client_id": f"AUDIT_{uuid.uuid4()}", "instruction_id": ins["id"], "date": day, "tubes": 1})
    print("confirm", day, c.status_code, c.text[:200])
hh = call("demo_trainer", "GET", f"/api/horses/{h['id']}").json()
for t in hh.get("treatments", []):
    print("TREATMENT", t.get("product"), t.get("status"), t.get("start_date"), t.get("end_date"), (t.get("course_log") or {}).get("status"),
          [(d["date"], d["state"], (d.get("adm") or {}).get("by_name")) for d in (t.get("course_log") or {}).get("days", [])])
