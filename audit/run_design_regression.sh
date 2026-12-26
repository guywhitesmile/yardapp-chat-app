#!/bin/bash
# Rendered regression for the portal design pass: each script on a freshly rebuilt fictional audit database.
cd /app/audit
export MONGO_URL=mongodb://localhost:27017 DB_NAME=yardapp_audit
for s in evidence_driver_portal.py evidence_transport_workflow.py evidence_accounts_redesign.py vet_live_update_browser.py independent_meds_current.py evidence_race_times.py independent_transport_offline_local.py; do
  [ -f "$s" ] || continue
  python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1); sleep 3
  (cd .. && python audit/audit_env.py setup >/dev/null 2>&1) || (sleep 5; cd .. && python audit/audit_env.py setup >/dev/null 2>&1)
  python audit_ui.py start >/dev/null 2>&1
  echo "=== $s"; timeout 280 python "$s" 2>&1 | grep -E "CHECKS|FAIL|PASS.*steps|steps:|Error" | tail -6
done
python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1)
echo DONE
