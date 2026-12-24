# YardApp — Independent end-to-end audit corrections (preview), 2026-12-24

Source: audit branch `audit/screen-to-screen-2026-12-24`, run against the current code (not replacing it).

| Finding | Root cause | Correction | Evidence |
|---|---|---|---|
| Oats / leavers / bandages / trot-ups in different horse sections | Free-text matching in three places; structured entries never received a section | One mapping (form `section`) stamped by record identity incl. the entry itself | iteration_57/58: counts = lists; Recent activity includes chat-only entries |
| Old records missing from long histories | Hidden 500-record default limit | Horse record reads lifted | horse history tests |
| Cancelled/postponed work shown as "Cancelled" without reason | Reason kept only on the plan | Outcome (cancel/postpone, reason, who) written on the shared work record | iteration_57 (3) |
| Unclear medication silently missing from Dailies | Not scheduled and not listed | "Needs clarification" card; clarify by anyone who can amend medication; doses due from clarification day | test_other_medication_* ; iteration_56–58 |
| Antibiotics / Other Medication forced a last day | Customer rule | Optional last day: ongoing until stopped or a last day is added | iteration_57 (5,6) |
| Racing chat did not alert drivers | Type mismatch `racing` vs `going_racing` | Fixed | test_going_racing_chat_notifies_drivers |
| Trip-not-confirmed reminder never fired | Horses read as dict, are a list | Fixed | regression |
| Pushes not re-checked before delivery | Missing checks | Device owner = recipient; role still held; request/trip/entry still open; chat membership, mute, message deletion; shared-phone re-registration cancels queued pushes | test_independent_supplier_push.py; test_t58_message_push_sendtime.py |
| Ordinary fields hidden behind "Add details" | Every optional field folded | Ordinary fields visible; "+ Add note"; "More options" only for work-already-done | iteration_56 (17 categories at 390px) |

Results: full audit run **480 passed / 0 failed**. Harness corrections (assertions kept): supplier-push test saves its fictional trip; three order-dependent tests scoped to their own course/messages; stale form tests updated.

Not verified here (production / physical devices): push receipt and deep links on real phones, production cron registry and backups, live supplier behaviour.
