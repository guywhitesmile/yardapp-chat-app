# Independent acceptance recheck — 24 December 2026
Application source pinned: 8800395b2eb98cc28de5f4e859cc8b864e314bc4 (23rd-dec). Audit-only branch; no production writes, deployments, credentials, or paid AI. Test-only authentication shim, local fictional MongoDB, actual frontend built in CI.
## Results
- Existing backend regression: 175 passed. Expanded: 305 passed; one test harness failure (unset AUDIT_CAPACITY), corrected by separately running 100/200 users. All 9 supplier push routing/permission checks passed, racing notification regression passed, all four frequency variants passed.
- Browser matrix: 338/338 rendered checkpoints; prior 15 failures resolved.
- Supplier outcome UI: 28/28. Reschedule/cancel UI: 35/35. Admin/navigation: 21/21. Offline: 2/2. Racing/custom transport: 2/2. New field visibility: 24/25.
- History/multi-horse: 2/3. 1,096 individually rendered bandage records over three years accessible including oldest; two horses retained different scoop values, notes and temperature; custom amount editing fails.
- Ongoing medication: 4/5. Ongoing other medication clarify/confirm/end and each antibiotic start/stop passed.
- Capacity: 100 and 200 distinct fictional users, each sends twice with same client ID; all requests HTTP 200, exactly 100/200 messages persisted. Dailies p95 1,603ms / 3,329ms; sends 1,053ms / 2,504ms. CI not production benchmark.
## Remaining defects
1. Medication clarification cancellation: POST /api/meds/courses/{id}/cancel returns 409 "This course is not scheduled" for frequency_unclear; user must be able to withdraw an unclear instruction without inventing doses. Stop-from-chat currently searches scheduled only. Resolve on same instruction, remove future attention rows, preserve evidence and no charge.
2. Going Racing lacks the agreed optional Add note field, observed in real browser; StructuredInput.jsx excludes racing from notes and RacingTrip doesn't serialize them. Implement trip note with persistence and appropriate destination screens.
3. Custom oats amount editor: Other + 1.5 scoops stores correctly, but reopening an added horse does not restore Other selected and editable value. Existing original quantity saved, but user cannot see/edit in the proper control; restore state and validate custom field.
## Evidence
- [Browser matrix, outcomes, lifecycle, administration, offline, transport, fields](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51595597857)
- [Backend tests](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51595715014)
- [Ongoing courses](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51595896995)
- [History and multi-horse](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51596222406)
- [Concurrent staff](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51596542317)
## Limitations
Finite representative browser matrix covers primary options across 17 categories including separate transport journey, not every Cartesian input combination. Long history stress is bandage-specific, not every category. Test auth and simulated push dispatch, not physical receipt, SMS, OS background behavior or production schedules/backups/HRI live reads. No claim of production readiness or visual perfection.
