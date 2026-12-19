# builds /tmp/meds_expected.json: per day, the overview pill values the UI should show (mirrors CountPill) from the isolated :8002 backend
import json
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from datetime import datetime
import requests

T = datetime.now(ZoneInfo("Europe/Dublin")).date()
KEYS = [f"{m}_{p}" for m in ("peptizole", "antepsin") for p in ("starters", "continuing", "finishers")]
out = {}
for n in range(-8, 9):
    d = (T + timedelta(days=n)).isoformat()
    j = requests.get("http://localhost:8002/api/dailies2", params={"date": d}).json()
    secs = {s["key"]: s["rows"] for s in j["meds"]["sections"]}
    pills, names = [], {}
    for k in KEYS:
        rs = secs.get(k, [])
        left = sum(r["state"] in ("due", "not_confirmed") for r in rs)
        if rs and not left and all(r["state"] not in ("due", "not_confirmed", "scheduled") for r in rs):
            pills.append("D")
        else:
            pills.append(str(left or (len(rs) if all(r["state"] == "scheduled" for r in rs) else 0)))
        names[k] = "|".join(r["horse"]["name"] for r in rs)
    out[d] = {"pills": ",".join(pills), "badge": j["counts"].get("treatments", 0), "names": names}
json.dump(out, open("/tmp/meds_expected.json", "w"))
for d, v in out.items():
    print(d, v["pills"], v["badge"])
