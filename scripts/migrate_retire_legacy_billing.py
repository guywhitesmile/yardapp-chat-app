"""Retire the legacy Accounts & Billing data (2026-12-21). The day-by-day Accounts reads only operational records
(administrations, portal ticks, transport trips, horse_owners/accounts), so nothing here is needed by the app any more.

  python scripts/migrate_retire_legacy_billing.py                 # dry run: what would be removed and what is kept
  python scripts/migrate_retire_legacy_billing.py --apply --confirm-db=<DB_NAME>   # back up, then remove only disposable rows
  python scripts/migrate_retire_legacy_billing.py --restore <backup dir> --confirm-db=<DB_NAME>  # rollback

Removed (after a JSON backup): charge candidates that never reached a financial decision (potential, pending,
needs_information, deferred, queried, rejected) and have no amount approved, plus empty legacy rule/export/mock collections.
Kept untouched: any candidate that was approved, exported, posted or reconciled (a genuine financial record), invoices and
their lines (documents), and every operational record, message, administration, horse and owner account."""
import json
import os
import sys
from datetime import datetime, timezone

from bson import json_util
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "backend", ".env"))
DISPOSABLE = ["potential", "pending", "needs_information", "deferred", "queried", "rejected"]
EMPTY_ONLY = ["charge_rules", "export_batches", "yardman_mock_transactions", "yardman_state"]
KEEP = ["invoices", "invoice_lines"]


def main():
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    args = sys.argv[1:]
    confirm = next((a.split("=", 1)[1] for a in args if a.startswith("--confirm-db=")), None)
    if "--restore" in args:
        d = args[args.index("--restore") + 1]
        if confirm != db.name:
            raise SystemExit(f"Refused: add --confirm-db={db.name}")
        for f in sorted(os.listdir(d)):
            rows = json_util.loads(open(os.path.join(d, f)).read())
            for r in rows:
                db[f[:-5]].replace_one({"_id": r["_id"]}, r, upsert=True)
            print(f"restored {len(rows)} into {f[:-5]}")
        return
    q = {"status": {"$in": DISPOSABLE}, "approved_at": None, "exported_at": None}
    report = {"database": db.name, "charge_candidates": {"total": db.charge_candidates.count_documents({}), "disposable": db.charge_candidates.count_documents(q),
                                                         "kept_financial": db.charge_candidates.count_documents({"$nor": [q]})},
              **{c: {"total": db[c].count_documents({}), "action": "drop if empty"} for c in EMPTY_ONLY},
              **{c: {"total": db[c].count_documents({}), "action": "kept (documents)"} for c in KEEP}}
    print(json.dumps(report, indent=2))
    if "--apply" not in args:
        print("Dry run only. Nothing changed.")
        return
    if confirm != db.name:
        raise SystemExit(f"Refused: add --confirm-db={db.name}")
    out = os.path.join(os.path.dirname(__file__), "..", "backups", f"legacy_billing_{db.name}_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}")
    os.makedirs(out, exist_ok=True)
    rows = list(db.charge_candidates.find(q))
    open(os.path.join(out, "charge_candidates.json"), "w").write(json_util.dumps(rows))
    for c in EMPTY_ONLY:
        open(os.path.join(out, f"{c}.json"), "w").write(json_util.dumps(list(db[c].find())))
    n = db.charge_candidates.delete_many({"_id": {"$in": [r["_id"] for r in rows]}}).deleted_count
    for c in EMPTY_ONLY:
        if c in db.list_collection_names() and db[c].count_documents({}) == 0:
            db[c].drop()
    print(f"Backed up to {out}; removed {n} disposable charge candidates; kept {report['charge_candidates']['kept_financial']} financial ones.")


if __name__ == "__main__":
    main()
