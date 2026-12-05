"""Appends one executed run to results/<test_id>/index.json (history kept for comparison between runs and app versions).
An existing entry is never rewritten."""
import json
import os
import sys

tid, label = sys.argv[1], sys.argv[2]
p = f"results/{tid}/index.json"
idx = json.load(open(p)) if os.path.exists(p) else []
if any(r.get("label") == label for r in idx):
    sys.exit(f"{label} is already indexed")
m = json.load(open(f"results/{tid}/{label}/manifest.json"))
idx.append({k: m.get(k) for k in ("request_id", "repeat_index", "test_status", "replay_status", "messages_done", "messages_failed",
                                  "app_version", "app_commit", "prompt_version", "config_sha256", "started_at", "finished_at", "submission")}
           | {"label": label, "dataset_sha256": (m.get("dataset") or {}).get("dataset_sha256"), "zip": f"{label}.zip",
              "calculated_spend_usd": (m.get("expenditure") or {}).get("total_calculated_usd"),
              "failures": [f.get("step") for f in m.get("failures") or []],
              "screenshots": os.path.isdir(f"results/{tid}/{label}/screenshots")})
json.dump(idx, open(p, "w"), indent=1)
