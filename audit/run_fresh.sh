#!/bin/bash
# Run one audit script in a fresh isolated yardapp_audit environment (local MongoDB only). Usage: ./run_fresh.sh script.py
cd /app/audit
[ -e /pw-browsers/chromium_headless_shell-1255 ] || ln -sfn /pw-browsers/chromium_headless_shell-1259 /pw-browsers/chromium_headless_shell-1255 2>/dev/null  # test browser version alias
export MONGO_URL=mongodb://localhost:27017 DB_NAME=yardapp_audit
python audit_ui.py stop >/dev/null 2>&1; (cd .. && python audit/audit_env.py teardown >/dev/null 2>&1); sleep 2
(cd .. && python audit/audit_env.py setup >/dev/null 2>&1) || (sleep 5; cd .. && python audit/audit_env.py setup >/dev/null 2>&1)
python audit_ui.py start >/dev/null 2>&1; sleep 5
for i in 1 2 3; do curl -s -o /dev/null -H "X-Audit-User: demo_trainer" http://localhost:8030/api/horses; sleep 1; done  # first DB use after setup can drop a pooled connection
timeout 900 python "$@"; rc=$?
echo "EXIT $rc"
exit $rc
