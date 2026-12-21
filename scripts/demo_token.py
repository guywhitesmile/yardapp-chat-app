import os, json, urllib.request, sys
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/backend/.env")
SK = os.environ["CLERK_SECRET_KEY"]


def b(p, body):
    r = urllib.request.Request("https://api.clerk.com/v1" + p, data=json.dumps(body).encode(), method="POST",
                               headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "t"})
    return json.load(urllib.request.urlopen(r))


ids = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]].config.find_one({"key": "demo_accounts"})["value"]
uid = ids[sys.argv[1]]
if len(sys.argv) > 2 and sys.argv[2] == "ticket":
    print(b("/sign_in_tokens", {"user_id": uid, "expires_in_seconds": 1800})["token"])
else:
    s = b("/sessions", {"user_id": uid})
    print(b(f"/sessions/{s['id']}/tokens", {"expires_in_seconds": 3600})["jwt"])
