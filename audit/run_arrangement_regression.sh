#!/bin/bash
# Changes to arrangements: API suites + browser evidence, fresh fictional env each
cd /app/audit
export MONGO_URL=mongodb://localhost:27017 DB_NAME=yardapp_audit
fresh() { python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1); sleep 2; (cd .. && python audit/audit_env.py setup >/dev/null 2>&1) || (sleep 5; cd .. && python audit/audit_env.py setup >/dev/null 2>&1); python audit_ui.py start >/dev/null 2>&1; sleep 5; }
fresh; echo "=== pytest"; timeout 900 python -m pytest -q -p no:cacheprovider -rA test_independent_supplier_push.py test_independent_portal_matrix.py test_t69_supplier_changes_in_dailies.py test_independent_post_corrections.py 2>&1 | grep -E "^FAILED|^PASSED" | cut -c1-8 | sort | uniq -c
for s in evidence_arrangement_changes.py independent_live_views.py evidence_henry_vet_meds.py; do fresh; echo "=== $s"; timeout 400 python "$s" 2>&1 | grep -E "CHECKS|FAIL|steps" | tail -4; done
python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1); echo DONE
