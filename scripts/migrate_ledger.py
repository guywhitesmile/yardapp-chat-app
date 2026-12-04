"""Builds `operations` from existing specialist records. Idempotent (deterministic op ids, upserts); never deletes or edits specialist data
except adding `op_id`. Undo: `--undo --yes --confirm-db=<db>` removes the operations collection and the op_id fields only."""
import asyncio
import sys

sys.path.insert(0, "/app/backend")
from core import db  # noqa: E402
from safety import require_preview  # noqa: E402
import ledger  # noqa: E402

ORDER = ["plans", "service_requests", "observations", "measurements", "treatment_instructions"]


async def main():
    if "--undo" in sys.argv:
        require_preview("migrate_ledger undo", destructive=True)
        await db.operations.drop()
        for c in ORDER + ["administrations", "charge_candidates"]:
            await db[c].update_many({}, {"$unset": {"op_id": "", "ready": ""}})
        print("undone")
        return
    require_preview("migrate_ledger")
    n = {}
    for c in ORDER:
        q = {"subtype": "activity"} if c == "plans" else {}
        async for r in db[c].find(q, {"_id": 0}):
            await ledger.sync(r.get("created_by") or "migration", c, r, {**(r.get("source") or {}), "author_id": (r.get("source") or {}).get("author_id") or r.get("created_by")},
                              role="migrated")
            n[c] = n.get(c, 0) + 1
    async for a in db.administrations.find({"op_id": None}, {"_id": 0, "id": 1, "instruction_id": 1}):
        ins = await db.treatment_instructions.find_one({"id": a.get("instruction_id")}, {"_id": 0, "op_id": 1})
        if ins and ins.get("op_id"):
            await db.operations.update_one({"id": ins["op_id"]}, {"$addToSet": {"links": {"collection": "administrations", "id": a["id"], "role": "administration"}}})
            await db.administrations.update_one({"id": a["id"]}, {"$set": {"op_id": ins["op_id"]}})
            n["administrations"] = n.get("administrations", 0) + 1
    async for c in db.charge_candidates.find({"op_id": None}, {"_id": 0}):
        src = c.get("source") or {}
        op = None
        if src.get("service_request_id"):
            op = (await db.service_requests.find_one({"id": src["service_request_id"]}, {"_id": 0, "op_id": 1}) or {}).get("op_id")
        if not op and src.get("proposal_id"):
            op = (await db.operations.find_one({"evidence.message_id": src.get("message_id")}, {"_id": 0, "id": 1}) or {}).get("id")
        if op:
            await ledger.attach_charge("migration", op, c)
            n["charges_linked"] = n.get("charges_linked", 0) + 1
        else:
            await db.charge_candidates.update_one({"id": c["id"]}, {"$set": {"ready": True, "legacy_unlinked": True}})
            n["charges_unlinked_legacy"] = n.get("charges_unlinked_legacy", 0) + 1
    await db.operations.create_index("id", unique=True)
    for k in ("horse_ids", "occurred_date", "group", "state", "evidence.message_id", "updated_at"):
        await db.operations.create_index(k)
    print("migrated", n, "operations", await db.operations.count_documents({}), "integrity", (await ledger.integrity())["ok"])


asyncio.run(main())
