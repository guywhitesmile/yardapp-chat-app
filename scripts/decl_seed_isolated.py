"""Isolated test data only (db test_database_reliability): HRI-style declarations for tomorrow at two meetings."""
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pymongo
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
db = pymongo.MongoClient(os.environ["MONGO_URL"])["test_database_reliability"]
day = (datetime.now(ZoneInfo("Europe/Dublin")).date() + timedelta(days=1)).isoformat()
hs = list(db.horses.find({"status": "active"}, {"_id": 0, "id": 1, "name": 1}).skip(30).limit(6))
rows = [("Leopardstown", "E", "2:20PM", hs[0]), ("Leopardstown", "F", "2:55PM", hs[1]), ("Leopardstown", "G", "3:32PM", hs[2]),
        ("Limerick", "C", "1:10PM", hs[3]), ("Limerick", "D", "1:45PM", hs[4])]
db.hri_declarations.delete_many({"key": {"$regex": "^TEST_"}})
for c, race, off, h in rows:
    db.hri_declarations.insert_one({"key": f"TEST_{day}|{c}|{h['name'].lower()}", "date": day, "racecourse": c, "race": race, "off_time": off, "race_name": f"Race {race}",
                                    "horse_name": h["name"], "horse_id": h["id"], "active": True, "fetched_at": datetime.now().isoformat()})
db.hri_declarations.insert_one({"key": f"TEST_{day}|Limerick|unknown", "date": day, "racecourse": "Limerick", "race": "F", "off_time": "2:55PM",
                                "horse_name": "Not In Yard (IRE)", "horse_id": None, "active": True})
db.hri_declarations.insert_one({"key": f"TEST_{day}|Limerick|withdrawn", "date": day, "racecourse": "Limerick", "race": "A", "horse_name": hs[5]["name"], "horse_id": hs[5]["id"], "active": False})
print(day, [(c, h["name"]) for c, _, _, h in rows], "withdrawn:", hs[5]["name"])
