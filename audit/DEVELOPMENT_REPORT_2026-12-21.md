# YardApp hardening: development report (2026-12-21)

Status: **built and tested on fictional databases only. NOT published.** Waiting for your review before anything goes live.

## How it was tested
- All tests ran on separate fictional databases (`yardapp_audit`, `test_database_reliability`). Both were deleted afterwards.
- No production data, no live HRI calls, no paid AI and no real notifications were used. Clerk sign-in ran on the test instance only.
- Audit suite: `python audit/audit_env.py setup && python audit/audit_env.py start && python audit/audit_env.py test`. **49 passed**, the same on several fresh runs:
  - 20 journey tests
  - 21 tests for the audit findings
  - 9 extra tests written by the independent tester (49 tests in total; one of these files also contains an extra test)
- The older test suites ran on the reliability backend (:8002) and **55 passed**: reliability 13, portals/accounts 11, HRI declarations 12, antibiotics/leavers 7, meds/dailies 12.
- The independent checks script (`YardApp-independent-checks.py`) now shows 12 pass and 1 fail. Its other 16 checks stop with errors because its built-in fake database doesn't support operations the current code uses, such as `ReturnDocument`, `find_one(sort=)`, `upserted_id` and `$setOnInsert`. Those same scenarios are covered by the tests above, which use a real database.
  - The one fail is the single-day course check. The script expects a "Finishers" section. The app instead marks the row "single day" on the Medication card. You may prefer the section; see the decisions below.

## The 14 failures from the independent checks
| Finding | Status | Test |
|---|---|---|
| A deleted service still shows in Accounts | Fixed. Work that was already ticked is kept but marked "chat message deleted — check before charging" | test_deleted_message_keeps_the_confirmed_service_for_review |
| A cancelled Farrier request stays tickable | Fixed. It is removed from the portal and a tick returns 409 | test_cancelled_farrier_request_closes_the_original |
| A vet completion makes 2 portal rows | Fixed. The request and its completion are one activity | test_vet_completion_links_to_the_request, test_scope_request_and_result_are_one_activity |
| Crash recovery skips the missing plan | Fixed. A retry finishes the missing step | test_interrupted_structured_write_finishes_the_missing_plan |
| A withdrawn course accepts an old tick | Fixed (409) | test_withdrawn_course_rejects_a_stale_tick |
| A single-day course shows no finish | Fixed. The row says it is a single day | test_single_day_course_shows_it_finishes |
| Unclear free-text frequency is scheduled anyway | Fixed. It is no longer turned into a schedule | test_unclear_frequency_is_not_scheduled |
| A racing weight counts as travel | Fixed. The driver must tick "Went" | test_weight_alone_is_not_departure_and_staff_only_is_not_chargeable |
| A confirmed journey disappears from Accounts when its message is withdrawn | Fixed. The journey is kept, marked for review, and keeps the mileage from the day of travel | test_confirmed_journey_survives_withdrawn_message_and_mileage_is_kept |
| Staff-only travel is charged | Fixed. It is kept as evidence only | same as the racing-weight row |
| A deleted pending message is recreated | Fixed | test_deleted_pending_message_is_not_recreated |
| A stopped poultice still shows the next day | Fixed. This includes a Stop sent at the same moment as the instruction | test_stopped_poultice_not_shown_next_day |
| Two HRI IDs overwrite one horse | Fixed | test_two_hri_ids_with_one_name_never_overwrite_one_register_horse |
| Unticking leaves no history | Fixed. The horse history now shows the un-tick | test_portal_tick_updates_activity_and_untick_is_in_history |

Also covered:
- Two phones ticking at the same moment make one administration and one portal job.
- Reply previews only come from the same chat.
- Confidential chats never reach the AI.
- Signing in as a different person on the same phone clears the previous person's cached data.

## The 15 older failures, investigated one at a time
None of them was a product defect. Each test was out of date or depended on the test setup:
- **Reliability (10 tests).** The test used a hard-coded chat ID from an old setup, which caused a 404 and then knock-on failures. It now looks the chat up by name.
- **Antibiotics (3 tests).**
  - Antibiotics have no tubes (agreed 2026-12-20).
  - "Demo 3" was renamed Baytril.
  - The Leavers wording changed from "—" to "·".
- **Portals/accounts (2–4 tests, depending on the run).**
  - Accounts sections changed: Farrier removed, Racing and Transport merged, Clipping added.
  - Going Racing now needs an HRI declaration.
  - `vet_done` was renamed `portal_done`.
  - Racing weights moved into the Weights card.
  - A weight alone no longer counts as travel (audit finding).
- A one-off error 500 was caused by a Mongo "connection closed" right after the test database was reset. It did not happen again.

## Business rules applied
- Farrier work is operational only: it shows in Dailies, the Farrier portal and horse history, and is **never charged to owners**.
- Day-by-day Accounts is the single normal Accounts screen. The old "Accounts & billing" is labelled "retired — history only", is visible to the accounts role only, and no longer creates new charge candidates.
- Only Peptizole (€18 a tube) and Antepsin (€6.25 a tube) are priced. Everything else is marked "rule to be agreed" or "price to be set".
- Confidential and restricted chats, such as Knockeen Accidents, are now kept out of the AI queue, as well as out of AI reading and voice transcription.

## Smaller fixes found by the independent tester
- A badly formed date now returns 422 instead of 500 on `/meds/day`, `/meds/confirm` and `/dailies2`.
- The test client reuses connections, so tests no longer run out of local ports.

## Not done yet (needs your decision or approval)
1. Who should see the retired Accounts & billing history: the accounts role only (as now), or the trainer and admin too?
2. Staff-only trips are kept in the data but not shown on the Accounts screen. Should they be shown as evidence?
3. Can there be more than one trip to the same racecourse on the same day? Today it is one trip per course per day.
4. Chargeability and prices for vet work, clipping, transport, antibiotics, other medication and supplies, and how charges are split between owners and passed to Yardman.
5. Single-day course: keep the "single day" mark on the row, or add a Finishers section?
6. Yard staff can tick medication for horses in any barn, because they have read access to all horses. Is that right?
7. Intelligence: the once-daily reconciliation and the link to the `guywhitesmile/yardapp` engine are **not switched on**. Paid AI needs your approval and a spending cap.
8. Not yet tested: a real iPhone going offline and reopening, a read-only check against live HRI, and outage alerts from outside the server.

## Publishing
Nothing has been deployed or pushed to GitHub. The changes are saved in this workspace only. When you approve, they can be published and/or pushed to a review branch.
