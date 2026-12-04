# API endpoints (generated from source, 132 routes)

All routes are mounted under `/api`. `tasks.py` routes additionally return 404 while FEATURE_TASK_MANAGEMENT is off.
'Auth' = FastAPI dependency found on the route (in-function permission checks are not listed here and must be read in code).

| File | Method | Path | Handler | Auth dependency |
|---|---|---|---|---|
| accounts.py | GET | /api/accounts/candidates | list_candidates | require_perm("accounts.view") |
| accounts.py | GET | /api/accounts/candidates/{cid} | get_candidate | require_perm("accounts.view") |
| accounts.py | POST | /api/accounts/candidates/{cid}/decision | api_decide | require_perm("accounts.decide") |
| accounts.py | POST | /api/accounts/candidates/batch | api_batch | require_perm("accounts.decide") |
| accounts.py | POST | /api/accounts/candidates/{cid}/recheck | api_recheck | require_perm("accounts.manage") |
| accounts.py | GET | /api/accounts/rights | rights | require_perm("accounts.view") |
| accounts.py | GET | /api/accounts/rules | list_rules | require_perm("rates.view") |
| accounts.py | POST | /api/accounts/rules | create_rule | require_perm("accounts.manage") |
| accounts.py | GET | /api/accounts/owner-accounts | owner_accounts | require_perm("accounts.view") |
| accounts.py | GET | /api/yardman/status | ym_status | require_perm("accounts.view") |
| accounts.py | POST | /api/yardman/mock/sync | ym_sync | require_perm("accounts.manage") |
| accounts.py | POST | /api/yardman/mock/transactions | ym_add | require_perm("accounts.manage") |
| accounts.py | POST | /api/yardman/mock/config | ym_cfg | require_perm("accounts.manage") |
| accounts.py | POST | /api/yardman/import-transactions | ym_csv | require_perm("accounts.manage") |
| accounts.py | POST | /api/accounts/exports | create_export | require_perm("accounts.manage") |
| accounts.py | GET | /api/accounts/exports | list_exports | require_perm("accounts.manage") |
| accounts.py | GET | /api/accounts/exports/{bid}/csv | export_csv | require_perm("accounts.manage") |
| accounts.py | POST | /api/yardman/mock/post/{bid} | ym_post | require_perm("accounts.manage") |
| accounts.py | POST | /api/accounts/reconcile | reconcile | require_perm("accounts.manage") |
| accounts.py | GET | /api/accounts/reports | reports | require_perm("accounts.view") |
| activities.py | POST | /api/activities/{aid}/verify | verify | active_member |
| activities.py | GET | /api/attention | attention | active_member |
| admin.py | GET | /api/me | me | current_member |
| admin.py | POST | /api/preview-role | preview_role | current_member |
| admin.py | GET | /api/users | list_users | require_perm("users.manage") |
| admin.py | PATCH | /api/users/{user_id}/role | set_role | require_perm("users.manage") |
| admin.py | PATCH | /api/users/{user_id} | update_user | require_perm("users.manage") |
| admin.py | POST | /api/channels/{cid}/members | channel_members | require_perm("users.manage") |
| admin.py | GET | /api/admin/channels | all_channels | require_perm("users.manage") |
| admin.py | GET | /api/admin/health | health | require_perm("system.admin") |
| admin.py | GET | /api/admin/config | get_cfg | require_perm("system.admin") |
| admin.py | PUT | /api/admin/config/{key} | put_cfg | require_perm("system.admin") |
| admin.py | GET | /api/admin/audit | audit_log | require_perm("system.admin") |
| admin.py | POST | /api/admin/demo-reset | demo_reset | require_perm("system.admin") |
| ai.py | POST | /api/attention/{pid}/{idx}/reply | attention_reply | active_member |
| ai.py | GET | /api/proposals | list_proposals | active_member |
| ai.py | GET | /api/proposals/{pid} | get_proposal | active_member |
| ai.py | POST | /api/proposals/{pid}/confirm | confirm | active_member |
| ai.py | POST | /api/proposals/{pid}/retry | retry | active_member |
| ask.py | GET | /api/search | search | active_member |
| ask.py | POST | /api/ask | ask | active_member |
| chat.py | GET | /api/channels | channels | active_member |
| chat.py | POST | /api/channels | create_channel | active_member |
| chat.py | GET | /api/channels/{cid} | channel_info | active_member |
| chat.py | POST | /api/channels/{cid}/flags | flags | active_member |
| chat.py | POST | /api/channels/{cid}/read | mark_read | active_member |
| chat.py | GET | /api/channels/{cid}/messages | messages | active_member |
| chat.py | POST | /api/channels/{cid}/messages | api_post | active_member |
| chat.py | POST | /api/messages/{mid}/react | react | active_member |
| chat.py | POST | /api/messages/{mid}/ack | ack | active_member |
| chat.py | PATCH | /api/messages/{mid}/transcript | edit_transcript | active_member |
| chat.py | POST | /api/attachments | upload | active_member |
| chat.py | POST | /api/channels/{cid}/voice | voice | active_member |
| chat.py | POST | /api/transcribe | transcribe | active_member |
| chat.py | GET | /api/attachments/{aid}/url | signed_url | active_member |
| chat.py | GET | /api/files/{aid} | serve | none / custom |
| clerk_auth.py | GET | /api/preview-login | preview_login | none / custom |
| clerk_auth.py | GET | /api/clerk/config | clerk_config | none / custom |
| dailies.py | GET | /api/dailies | dailies | active_member |
| dailies.py | POST | /api/dailies/review | review | active_member |
| dailies.py | PUT | /api/dailies/prefs | prefs | active_member |
| horses.py | GET | /api/horses | list_horses | active_member |
| horses.py | GET | /api/horses/{hid} | horse_detail | active_member |
| horses.py | POST | /api/horses | create_horse | require_perm("horses.manage") |
| horses.py | PATCH | /api/horses/{hid} | update_horse | require_perm("horses.manage") |
| horses.py | POST | /api/horses/{hid}/status | horse_status | require_perm("horses.manage") |
| horses.py | POST | /api/horses/merge-requests | merge_request | require_perm("horses.manage") |
| horses.py | GET | /api/horses/merge-requests/list | merge_list | require_perm("horses.manage", "horses.merge_approve") |
| horses.py | POST | /api/horses/merge-requests/{rid}/approve | merge_approve | require_perm("horses.merge_approve") |
| horses.py | POST | /api/imports/roster/dry-run | roster_dry | require_perm("import.roster") |
| horses.py | POST | /api/imports/roster/{bid}/commit | roster_commit | require_perm("import.roster") |
| horses.py | GET | /api/imports | imports | require_perm("import.roster") |
| invoices.py | POST | /api/invoices/upload | upload | require_perm("accounts.manage") |
| invoices.py | POST | /api/invoices/from-attachment | from_attachment | require_perm("accounts.manage") |
| invoices.py | POST | /api/invoices/inbound | inbound | none / custom |
| invoices.py | GET | /api/invoices | list_inv | require_perm("accounts.view") |
| invoices.py | GET | /api/invoices/{iid} | get_inv | require_perm("accounts.view") |
| invoices.py | GET | /api/invoices/{iid}/file | inv_file | require_perm("accounts.view") |
| invoices.py | POST | /api/invoices/{iid}/lines/{lid} | line_action | require_perm("accounts.manage") |
| invoices.py | POST | /api/invoices/{iid}/status | inv_status | require_perm("accounts.manage") |
| notify.py | GET | /api/push/public-key | push_key | none / custom |
| notify.py | POST | /api/push/subscribe | subscribe | active_member |
| notify.py | POST | /api/push/unsubscribe | unsubscribe | active_member |
| notify.py | GET | /api/push/devices | devices | active_member |
| notify.py | POST | /api/push/test | push_test | active_member |
| notify.py | GET | /api/notifications | inbox | active_member |
| notify.py | POST | /api/notifications/{nid}/opened | opened | active_member |
| notify.py | POST | /api/notifications/read-all | read_all | active_member |
| ops.py | POST | /api/services/requests | api_req | active_member |
| ops.py | GET | /api/services/requests | list_req | active_member |
| ops.py | POST | /api/services/requests/{rid}/{action} | req_action | require_perm("services.manage", "treat.record") |
| ops.py | POST | /api/services/appointments | create_appt | require_perm("services.manage") |
| ops.py | GET | /api/services/appointments | list_appt | active_member |
| ops.py | GET | /api/racing/races | races | require_perm("racing.read", "racing.manage") |
| ops.py | POST | /api/racing/races | add_race | require_perm("racing.manage") |
| ops.py | POST | /api/racing/entries | add_entry | require_perm("racing.manage") |
| ops.py | POST | /api/racing/entries/{eid}/{action} | entry_action | require_perm("racing.manage") |
| ops.py | GET | /api/trips | trips | active_member |
| ops.py | POST | /api/trips | add_trip | require_perm("travel.manage") |
| ops.py | POST | /api/trips/{tid}/{action} | trip_action | require_perm("travel.manage") |
| ops.py | POST | /api/incidents | report_incident | require_perm("incidents.report") |
| ops.py | GET | /api/incidents | list_incidents | active_member |
| ops.py | GET | /api/incidents/{iid} | get_incident | active_member |
| ops.py | POST | /api/incidents/{iid}/{action} | incident_action | active_member |
| ops.py | GET | /api/barns | barns | active_member |
| ops.py | GET | /api/staff | staff | active_member |
| ops.py | GET | /api/staff/assignments | assignments | active_member |
| ops.py | POST | /api/staff/assignments | add_assignment | require_perm("staff.manage") |
| server.py | GET | /api/health | health | none / custom |
| tasks.py | POST | /api/tasks | api_create | active_member |
| tasks.py | GET | /api/tasks | api_list | active_member |
| tasks.py | GET | /api/tasks/workload | workload | active_member |
| tasks.py | GET | /api/tasks/{task_id} | api_get | active_member |
| tasks.py | POST | /api/tasks/{task_id}/transition | api_transition | active_member |
| tasks.py | PATCH | /api/tasks/{task_id} | api_patch | active_member |
| tasks.py | GET | /api/task-series | series_list | active_member |
| tasks.py | POST | /api/task-series/{sid}/exception | series_exception | active_member |
| treatments.py | GET | /api/treatments | list_treatments | active_member |
| treatments.py | POST | /api/treatments | api_create | require_perm("treat.authorise", "treat.record") |
| treatments.py | PATCH | /api/treatments/{ins_id} | api_amend | require_perm("treat.authorise") |
| treatments.py | POST | /api/treatments/{ins_id}/activate | api_activate | active_member |
| treatments.py | POST | /api/treatments/{ins_id}/stop | api_stop | active_member |
| treatments.py | GET | /api/administrations | list_adm | active_member |
| treatments.py | POST | /api/administrations/{occ_id}/record | api_record | active_member |
| treatments.py | POST | /api/administrations/batch | api_batch | active_member |
| treatments.py | POST | /api/measurements | api_measure | require_perm("monitor.record") |
| treatments.py | POST | /api/measurements/batch | api_measure_batch | require_perm("monitor.record") |
| treatments.py | GET | /api/measurements | api_measures | active_member |
| treatments.py | GET | /api/measurements/missing | api_missing | active_member |
| treatments.py | POST | /api/records/{kind} | create_record | active_member |
| treatments.py | GET | /api/records/{kind} | list_records | active_member |
| treatments.py | PATCH | /api/records/{kind}/{rid} | update_record | active_member |
