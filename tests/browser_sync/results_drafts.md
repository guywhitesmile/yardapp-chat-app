| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| drafts | new instruction auto-appears while vet types | PASS | - | - | 8.9s |
| drafts | typed text intact on same row through auto-refresh | PASS | - | - | A='AUDIT typed xxxxxxxxxxxxyyy' expected='AUDIT typed xxxxxxxxxxxxyyy' B='' C='' |
| drafts | focus kept in the textarea | PASS | - | - | active=vet-op_plans_0df7fe6f-412c-4376-b7ff-856a0aeea2a8-result-input |
| drafts | drafts survive reload on same rows | PASS | - | - | A='AUDIT typed xxxxxxxxxxxxyyy' Bnotes='AUDIT B notes draft' C='' (immediately after reload A='AUDIT typed xxxxxxxxxxxxyyy') |
| drafts | draft keys scoped per user+role+day+row | PASS | - | - | ['ya_draft:audit_visiting_vet:visiting_vet:vet:2026-12-22:op_plans_0df7fe6f-412c-4376-b7ff-856a0aeea2a8', 'ya_draft:audit_visiting_vet:visiting_vet:vet:2026-12-22:op_plans_8f03d84b-f022-4d3b-b8d5-3e0da52ef13d'] |
| drafts | offline: no new data, no crash | PASS | - | - | error text while offline: '' |
| drafts | reconnect: catches up without manual refresh | PASS | - | - | 0.0s after set_offline(False) |
| drafts | reconnect: typed text intact | PASS | - | - | 'AUDIT typed xxxxxxxxxxxxyyy off' |
| drafts | draft cleared after completion | PASS | - | - | ['ya_draft:audit_visiting_vet:visiting_vet:vet:2026-12-22:op_plans_8f03d84b-f022-4d3b-b8d5-3e0da52ef13d'] |
| drafts | completed row stays done across next poll | PASS | - | - |  |