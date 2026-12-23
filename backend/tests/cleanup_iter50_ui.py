# Iteration 50: removes ONLY the records created by the iter50 UI run on the preview DB (2 TEST_i50 horses + 8 Work messages), by id.
import os, sys
from pymongo import MongoClient
from dotenv import dotenv_values
BE = dotenv_values("/app/backend/.env")
db = MongoClient(BE["MONGO_URL"])[BE["DB_NAME"]]
H = ["f74997ce-1c7a-4fec-a5b4-4208acb9f70f", "a5618f32-36a9-46b2-b0b0-ff9823367406"]
M = ["0490664d-4049-4364-b3f9-5986eb87ce12", "0eb8b541-9e09-4148-90e4-494a778b4cc4", "8c40b831-5160-422c-a496-9e56ee6fbe7f", "b721f7f4-dd80-4139-a0fd-aebe3a4816cb",
     "d7477e20-7ba5-45c8-9b4d-877c1c4c6dcf", "27e0413a-a85f-4af5-9b1a-b874a3d6d7f2", "42deb64a-afb1-49c9-afa2-18a80977a7d3", "892a38b3-f6ef-4afa-90a2-7802e4ff6239"]
dry = "--go" not in sys.argv
q = {"$or": [{"horse_id": {"$in": H}}, {"horse_ids": {"$in": H}}, {"source.message_id": {"$in": M}}, {"message_id": {"$in": M}},
             {"target_id": {"$in": H}}, {"entity_id": {"$in": H}}, {"ref.id": {"$in": H}}]}
for c in db.list_collection_names():
    n = db[c].count_documents(q)
    if c == "messages":
        n += db[c].count_documents({"id": {"$in": M}})
    if c == "horses":
        n = db[c].count_documents({"id": {"$in": H}, "name": {"$regex": "^TEST_i50"}})
    if n:
        print(c, n)
        if not dry:
            if c == "horses":
                db[c].delete_many({"id": {"$in": H}, "name": {"$regex": "^TEST_i50"}})
            else:
                db[c].delete_many(q)
                if c == "messages":
                    db[c].delete_many({"id": {"$in": M}})
