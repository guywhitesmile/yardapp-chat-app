# Transport reliability corrections — pass/fail report (2026-12-25)

These are reliability fixes underneath the existing screens, not a redesign. Independent test file (copied unchanged from
`audit/transport-acceptance-2026-12-25`): `audit/test_independent_transport_adversarial.py`. All data is fictional (`yardapp_audit` only).

## Results
| Suite | Result |
|---|---|
| Independent adversarial tests (8), assertions unchanged | **8 / 8 PASS** (7 failed on commit 090e6fd) |
| New reliability tests `test_t64_transport_reliability.py` | **11 / 11 PASS** |
| Full audit regression (every test file except the manual `test_independent_capacity.py`, which needs `AUDIT_CAPACITY`) | **518 passed, 0 failed** |
| Rendered evidence `evidence_transport_workflow.py` (390px, plus one 360px view) | **22 / 22 PASS** |
| Rendered evidence `evidence_driver_portal.py` | **18 / 18 PASS** |
| Rendered evidence `evidence_accounts_redesign.py` (approved Accounts design unchanged) | **36 / 36 PASS** |

## Independent findings, one by one
| # | Independent test | Was | Now | Fix |
|---|---|---|---|---|
| 1 | `test_duplicate_parallel_same_operation` (8 parallel, same ID) | 8 history events | 1 event, all 8 get 200 | Operation ledger `transport_ops`: the ID is claimed atomically (unique index) before applying. Copies wait for the first and return the current journey. |
| 2 | `test_same_client_id_different_trip_not_silent_success` | silent success | 409 | The ID is bound to user, operation, journey and payload fingerprint. Any mismatch is refused. |
| 3 | `test_office_and_driver_same_staff_concurrent` | 2 history lines | 1 | Conditional updates: a staff, horse, reassignment, cancellation, note, destination or km change applies only if the journey is still in the state it was decided on. |
| 4 | `test_no_silent_unconfirmed_horses_at_completion` | completed | 409 | Trip completed requires every horse and person to be marked Travelled or Didn't go. The Driver Portal asks once ("Not marked yet: … Did they stay home?") and marks them on the driver's confirmation. |
| 5 | `test_clear_reason` | reason kept | cleared | Sending an empty reason clears it; history notes "reason cleared". |
| 6 | `test_cancel_after_completion_no_duplicate` | — | PASS | Cancel is conditional on not completed / not cancelled. |
| 7 | `test_legacy_lorry_endpoint_cannot_move_other_drivers_horse` | 200 (moved) | 410 Gone | `/api/portal/transport/journey` is retired. Earlier lorry placements are still read, so historical journeys are kept. |
| 8 | `test_later_instruction_does_not_move_completed_horse_to_new_trip` | rewritten | unchanged | Permanent journey identity (see below). |

## What else changed (all backend `portals.py` unless noted)
- **Permanent journey IDs:**
  - Each planned driver's journey number at a course is stored once (`transport_slots`) and never renumbered by later instructions, driver order or reassignment.
  - A horse recorded on a journey (ticked, completed or cancelled) is pinned to it.
  - Completion freezes the driver attribution.
  - Horses newly planned for a driver whose journey is already completed or cancelled start that driver's next journey.
  - Completed data changes only through an office correction, which is logged.
- **Interrupted / failed requests:** a request that fails without applying anything releases its ID, so a resend is processed. A claim left by a crashed request is taken over after 20 s and applied once.
- **Clearing wrong values** (history kept):
  - Reason, weight and km can now be cleared; note clearing already worked and is now logged as "Note cleared".
  - A cleared weight's reading is withdrawn (kept with its history, out of every view), not deleted.
  - Repeating an identical tick adds no second history line or event.
- **Secondary Driver role:**
  - `/api/portal/staff` now returns `is_driver` for a main or secondary Driver role.
  - The Going Racing driver picker and "Reassign driver" both use it (frontend). The backend already accepted secondary roles.
- **Other endpoints checked for bypasses:**
  - Office-only actions are office-only.
  - Another driver's assigned or recording journey is refused (403).
  - Custom-trip withdrawal is now conditional.
  - No other endpoint can move horses between journeys.
- **Chats:** the Going Racing message stays exactly as instructed and now carries a link, "This is the original instruction · see the journey as recorded".

## Rendered verification of corrections (evidence_transport_workflow.py, screenshots in `audit/evidence-transport-workflow/`)
After the driver completed the journey, Henry corrected a weight, a wrong staff member, the km and the driver attribution. Checked on screen:
- **Accounts:** one row only, corrected driver, km and staff, travelled horses only (non-runner included). Screens 06 and 10.
- **Chats:** the original instruction is unchanged (planned driver, original staff) and links to the recorded journey. Screen 11.
- **Henry's Dailies:** correction notice and history. Screen 05. **Racing office Dailies:** corrected values, each correction labelled. Screen 12.
- **Driver Portal:** the earlier driver sees the corrected journey read-only.
- **Horse histories:** the reason a horse didn't travel, and the corrected weight with the corrections listed. Screens 07, 08 and 13.
- **Completion:** Trip completed asks about the horse that wasn't marked, by name, and completes only after the driver confirms. Screen 14.
- **Notifications and reminders:** checked through their records and send-time relevance checks (`test_t63` s1/s3, `test_t64`):
  - the reassigned driver is alerted, and the previous driver's alert is suppressed;
  - cancellation alerts the driver;
  - reminders skip cancelled and completed journeys.

## Existing tests adjusted (behaviour changed on request, assertions not weakened)
- `test_phase2.py::test_two_separate_lorries_to_one_racecourse` and `test_t1_phase2_adversarial.py::test_journey_move_blocked_when_weight_recorded_and_bad_inputs`: the lorry-move endpoint now returns 410. The historical lorry-2 placement is still honoured.
- Tests that completed journeys with unmarked horses or staff (`test_journeys`, `test_phase4`, `test_t60`–`t63`) now mark them "didn't go" first, which is what the driver now confirms.

## Remaining limitations
- Not tested on a physical phone: push receipt, and the offline outbox (the server side, applied once, is tested). The audit server keeps notifications off, so alerts are checked in-process.
- On a journey with no assigned driver, a second driver ticking an unticked horse still moves it to their own journey. This is the "each driver ticks the horses they carried" rule chosen earlier. Assigned journeys cannot be taken over.
- Plain travelled ticks are not repeated in the journey's Changes list (they carry who and when on the horse, and in the horse's history). Reasons, clears and every correction are listed.
- Undeclared extra horses on racing journeys remain out of scope, as agreed.
