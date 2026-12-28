#!/bin/bash
# Final acceptance batch: every suite in its own fresh isolated yardapp_audit DB; one line per suite with its exit status.
cd /app/audit
for s in "$@"; do
  out=$(./run_fresh.sh $s 2>&1)
  rc=$(echo "$out" | grep -oE "^EXIT [0-9]+" | tail -1)
  summary=$(echo "$out" | grep -E "CHECKS|RESULT [0-9]|passed|failed" | tail -1 | cut -c1-120)
  fails=$(echo "$out" | grep -cE "^(CHECK )?FAIL")
  echo "$s | $rc | $summary | fail-lines=$fails"
  echo "$out" | grep -E "^(CHECK )?FAIL" | cut -c1-300 | head -5
done
echo BATCH_DONE
