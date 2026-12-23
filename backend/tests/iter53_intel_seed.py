# iter53: seed / cleanup TEST_ intelligence findings in the PREVIEW DB (synthetic demo data). usage: python iter52_intel_seed.py seed|clean|show
import os, sys, asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from motor.motor_asyncio import AsyncIOMotorClient

def env(name):
    if name == "DB_NAME" and os.environ.get("DB_NAME"):  # under pytest, conftest points DB_NAME at the isolated _autotest copy
        return os.environ["DB_NAME"]
    for line in open("/app/backend/.env"):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"')

db = AsyncIOMotorClient(env("MONGO_URL"))[env("DB_NAME")]
MID = "TEST_intel_msg_1"
Q = [f"TEST_fp_q{i}" for i in range(1, 6)]
FPS = ["TEST_fp_1", "TEST_fp_old", *Q]

async def main(cmd):
    today = datetime.now(ZoneInfo("Europe/Dublin")).date()
    yday = today - timedelta(days=1)
    if cmd == "show":
        print("today", today)
        print("config", await db.config.find_one({"_id": "intelligence"}) or await db.config.find_one({"key": "intelligence"}))
        print("runs", [ {k: r.get(k) for k in ("at", "status", "reason")} async for r in db.intelligence_runs.find().sort("at", -1).limit(5)])
        print("open", await db.intelligence_suggestions.count_documents({"status": "open"}))
        work = await db.channels.find_one({"name": {"$regex": "^work$", "$options": "i"}}, {"_id": 0, "id": 1, "name": 1, "confidential": 1})
        print("work", work)
        print("test suggestions", [ (s["fp"], s["status"], s["day"]) async for s in db.intelligence_suggestions.find({"fp": {"$regex": "^TEST_"}})])
        return
    if cmd == "clean":
        r1 = await db.messages.delete_many({"id": {"$in": [MID]}})
        r2 = await db.intelligence_suggestions.delete_many({"fp": {"$in": FPS}})
        print("deleted", r1.deleted_count, r2.deleted_count)
        return
    work = await db.channels.find_one({"name": {"$regex": "^work$", "$options": "i"}})
    horse = await db.horses.find_one({"status": {"$in": ["active", None]}, "archived": {"$ne": True}}) or await db.horses.find_one({})
    now = datetime.now(timezone.utc)
    await db.messages.insert_one({"id": MID, "channel_id": work["id"], "text": "TEST vet scoped her, report to follow", "author_id": "demo_trainer",
                                  "author_name": "Henry", "created_at": now.isoformat(), "client_id": "TEST_intel_client_1", "kind": "text"})
    base = {"message_ids": [MID], "channel_ids": [work["id"]], "horse_id": horse["id"], "summary": "TEST scope done, report outstanding", "category": "veterinary",
            "concern": "missing_result", "finding_status": "completed", "suggested_action": "Ask the vet for the report", "created_at": now.isoformat(), "subject": "scope"}
    await db.intelligence_suggestions.insert_one({**base, "fp": "TEST_fp_1", "status": "open", "day": today.isoformat(), "date": today.isoformat()})
    await db.intelligence_suggestions.insert_one({**base, "fp": "TEST_fp_old", "status": "open", "day": yday.isoformat(), "date": yday.isoformat(), "summary": "TEST old finding yesterday"})
    for i, fp in enumerate(Q):
        await db.intelligence_suggestions.insert_one({**base, "fp": fp, "status": "open", "day": today.isoformat(), "date": today.isoformat(), "summary": f"TEST quick tap {i+1}"})
    print("seeded", today, work["id"], horse["id"], horse.get("name"))

asyncio.run(main(sys.argv[1]))
