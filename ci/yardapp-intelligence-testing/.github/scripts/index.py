"""Appends one executed run to results/<test_id>/index.json (history kept for comparison between runs and app versions)."""
import json
import os
import sys

tid, label = sys.argv[1], sys.argv[2]
p = f"results/{tid}/index.json"
idx = json.load(open(p)) if os.path.exists(p) else []
m = json.load(open(f"results/{tid}/{label}/manifest.json"))
idx.append({k: m.get(k) for k in ("request_id", "repeat_index", "status", "messages_done", "messages_failed", "calculated_spend_usd",
                                  "app_version", "app_commit", "prompt_version", "config_sha256", "started_at", "finished_at")}
           | {"label": label, "dataset_sha256": m["dataset"]["dataset_sha256"], "zip": f"{label}.zip",
              "screenshots": os.path.isdir(f"results/{tid}/{label}/screenshots")})
json.dump(idx, open(p, "w"), indent=1)
