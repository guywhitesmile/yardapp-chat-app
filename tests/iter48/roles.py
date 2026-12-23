# iter48: approve / reset demo users for cross-user preview tests. usage: python roles.py up|down|show
import sys, subprocess, requests, os
from dotenv import load_dotenv; load_dotenv("/app/backend/.env")
from pymongo import MongoClient
B = "https://yardapp-stage--0wdaf3x7.preview.emergentagent.com/api"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
ids = db.config.find_one({"key": "demo_accounts"})["value"]
PLAN = {"trainer": "trainer", "staff_a": "barn_manager", "vet": "visiting_vet"}
def jwt(k): return subprocess.check_output(["python", "/app/scripts/demo_token.py", k], cwd="/app").decode().strip()
cmd = sys.argv[1]
for k, role in PLAN.items():
    if cmd == "up":
        r = requests.get(B + "/me", headers={"Authorization": "Bearer " + jwt(k)}); print(k, "me", r.status_code)
        r = requests.patch(B + f"/users/{ids[k]}/role", json={"role": role}); print(k, "->", role, r.status_code, r.text[:150])
    elif cmd == "down":
        r = requests.patch(B + f"/users/{ids[k]}/role", json={"role": "pending"}); print(k, "-> pending", r.status_code)
    print(db.users.find_one({"user_id": ids[k]}, {"_id": 0, "user_id": 1, "role": 1, "extra_roles": 1, "barn_ids": 1, "name": 1}))
