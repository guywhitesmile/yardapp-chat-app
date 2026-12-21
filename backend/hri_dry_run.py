"""Read-only check: log in to HRI, fetch all horses and owners, match them, print counts. Publishes nothing.
Run from the backend folder of the target app (after secrets are set):
    python hri_dry_run.py
"""
import asyncio
import collections
import os
from hri_client import fetch_all
from hri_matching import ACTIVE, build_from_hri
CREDS = {"account_number": os.environ["HRI_ACCOUNT_NUMBER"], "pin": os.environ["HRI_PIN"],
         "password": os.environ["HRI_PASSWORD"]}
async def main():
    horses_raw, owners_raw = await fetch_all(CREDS)
    print("fetched horses:", len(horses_raw), "owners:", len(owners_raw))
    print("Status values:", collections.Counter(h.get("Status") for h in horses_raw))
    horses, images, report = build_from_hri(horses_raw, owners_raw)
    print("matching:", report)
    print("total", len(horses), "active", sum(h["racing_status"] == ACTIVE for h in horses),
          "unmatched", sum(not h["verified"] for h in horses), "distinct colour images", len(images))
asyncio.run(main())
