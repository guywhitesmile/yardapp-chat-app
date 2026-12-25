# Transport amendment and confirmation workflow — scenario report (2026-12-25)

Principle: **the office plans the journey, the driver records and confirms what actually happened, and Accounts shows only confirmed travel.**
Every change applies to the same journey record (its unique trip ID). The original Going Racing chat message is never edited.

All data is fictional (`yardapp_audit` database only). API tests: `audit/test_t60_two_drivers.py`, `test_t61_assigned_driver.py`,
`test_t62_trip_staff_edit.py`, `test_t63_transport_workflow.py`. Rendered evidence at 390px with one 360px view: `audit/evidence_transport_workflow.py` → `audit/evidence-transport-workflow/`
(14/14). Earlier evidence: `audit/evidence_driver_portal.py` (Going Racing race times, driver/staff fields, two drivers at one course).

## Decisions taken with the user
- Racing journeys now have **Trip completed**, the same as custom trips. Accounts shows a racing journey only once it is completed. Racing journeys dated before 2026-12-25 still count from the horse ticks, as before (`RACING_CONFIRM_FROM`).
- Reassigning, cancelling, rescheduling and correcting a completed journey: **Henry (trainer), admins and the racing office**.
- Drivers cannot change a journey after confirming it. Only the office corrects it, and every correction is logged.
- Extra horses that were not declared but travelled on a racing journey: **not in scope for now**. Racing horses come from Going Racing and the HRI declarations, which are never modified.

## What exists now
| Area | Behaviour |
|---|---|
| Planned vs actual | Original instruction = the Going Racing message (unchanged). Current plan = the journey record (assigned driver, staff added or removed, custom horses added or removed, destination). Actual = ticks, weights, reasons, km, note, completion. The planned staff list and planned custom horses stay on the record. |
| History | Every change goes into `history` on the journey: who, when, what, and whether it was a correction. It is shown as "Changes · n" in the Driver Portal and Dailies. Horse histories show the reason a horse didn't travel, cancellations, and changes that affect the horse. |
| Driver Portal | Tick horses (Didn't go + optional reason), weights, staff ×/+ Add staff (search, no duplicates), actual km, + Add note, change destination (custom), add/remove horses (custom), Trip completed. Controls are only shown to the journey's driver. |
| Office | Henry's Dailies → **Manage journey** opens the same editor plus Reassign driver, Cancel journey (reason required), Reinstate, Move date (custom trips). On a completed journey this becomes **Correct journey**: changes are recorded as corrections and the original confirmation stays. |
| Offline | A change made without signal waits in the phone's existing outbox and is sent when signal returns. The server applies the same change only once (`client_id`). A refused change stays visible on the journey until dismissed. |

## Scenarios
| # | Scenario | Result | Where verified |
|---|---|---|---|
| 1 | Assigned driver changes, two staff replaced, one horse stays home (reason), one travels then becomes a non-runner, actual km differ from standard, note added, trip completed | PASS | t63 s1 (API); evidence steps 1–6 (screens: Dailies, both drivers' portals, Accounts sheet, horse histories) |
| 2 | Office corrects a completed journey: wrong weight, missing horse, wrong staff, km, driver attribution. One Accounts row, updated in place, original confirmation kept, corrections flagged | PASS | t63 s2; evidence step 4 (Henry's correction notice + history) |
| 3 | Cancellation while the driver has started recording: reason required, driver can no longer tick or complete, no Accounts row, no reminder, driver alerted, horse history notes it; reinstate keeps the earlier ticks | PASS | t63 s3; evidence step 7 (driver sees the cancellation) |
| 4 | Custom trip: destination corrected, horse added/removed (no duplicates), original plan kept, rescheduled by the office (same ID, new date, driver alerted), cannot be completed before its date; racing journeys cannot be rescheduled | PASS | t63 s4 |
| 5 | Several journeys on one day: two drivers at the same course, one driver making two custom trips to the same destination, another driver to the same destination, racing and custom together. Never merged, completed independently | PASS | t63 s5, t60 |
| 6 | Driver reassignment while the old driver has the journey open: their next tick or completion is refused and the screen refreshes to the current journey. Their earlier alert is no longer pushed; the new driver is alerted | PASS | t63 s1; evidence step 2 |
| 7 | Two people confirming at the same moment (driver twice, other driver, office): one confirmation, one completion event, one Accounts row | PASS | t63 s6 |
| 8 | Henry and the driver editing at the same moment (staff, km, reason, note at once): nothing lost | PASS | t63 s6 |
| 9 | The same change resent 3 times (reconnection): applied once, one horse-history event | PASS | t63 s6 |
| 10 | Driver loses the Driver role: portal and recording refused | PASS | t63 s6 |
| 11 | Unauthorised actions: another driver editing someone's journey, a driver reassigning or rescheduling, a non-driver chosen as driver | PASS (refused) | t63 s4, s6 |
| 12 | Staff changes on racing and custom journeys before completion; no edits after; only staff ticked as travelled reach Accounts | PASS | t62; evidence step 5 |
| 13 | Going Racing assigned driver and staff, reassignment by a new instruction, alerts only to the assigned driver, confirmed travel only | PASS | t61 |

## Honest limits
- Push delivery to a physical phone was not tested. The audit server keeps notifications off, so the alert checks run the same journey action in-process and confirm the alert record and its send-time relevance check.
- Offline: the server side (applied once) is tested. The phone outbox reuses the existing chat/medication mechanism, but going offline in the browser was not simulated in this run.
- The `test_independent_capacity.py` load test needs `AUDIT_CAPACITY` set by hand and is not part of this run.
