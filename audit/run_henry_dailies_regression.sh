#!/bin/bash
# Henry's Veterinary / Treatments Dailies redesign: fresh fictional env per script
cd /app/audit
export MONGO_URL=mongodb://localhost:27017 DB_NAME=yardapp_audit
for s in evidence_henry_vet_meds.py vet_meds_hierarchy_browser.py independent_meds_current.py independent_screen_to_screen.py evidence_supplier_changes.py; do
  python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1); sleep 2
  (cd .. && python audit/audit_env.py setup >/dev/null 2>&1) || (sleep 5; cd .. && python audit/audit_env.py setup >/dev/null 2>&1)
  python audit_ui.py start >/dev/null 2>&1
  echo "=== $s"; timeout 600 python "$s" 2>&1 | grep -E "CHECKS|FAIL|Error|steps|passed|/ [0-9]+" | tail -6
done
python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1)
echo DONE
