"""Owner-approved (2026-12-04) removal of all fabricated demo records before historical replay testing.
Keeps: the 7 groups, config, audit trail, AI usage log, the owner's account and memberships. Requires --yes."""
import asyncio
import sys

sys.path.insert(0, "/app/backend")
from core import db  # noqa: E402

KEEP = {"channels", "config", "audit", "ai_usage", "users", "memberships", "status_checks"}


async def main():
    if "--yes" not in sys.argv:
        sys.exit("Refusing without --yes")
    owners = [u["user_id"] async for u in db.users.find({"demo": {"$ne": True}, "replay_batch": None}, {"user_id": 1})]
    out = {}
    for c in await db.list_collection_names():
        if c not in KEEP:
            out[c] = (await db[c].delete_many({})).deleted_count
    out["users"] = (await db.users.delete_many({"user_id": {"$nin": owners}})).deleted_count
    out["memberships"] = (await db.memberships.delete_many({"user_id": {"$nin": owners}})).deleted_count
    await db.channels.update_many({}, {"$unset": {"last_message": "", "last_message_at": ""}})
    print({k: v for k, v in out.items() if v})


asyncio.run(main())
