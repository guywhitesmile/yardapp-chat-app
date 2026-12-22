# YardApp Chat App: consolidated development report (2026-12-21/22)

**Status:**
- Built and tested on isolated fictional databases only. **Not published.**
- Paid AI is off. No live HRI was accessed. No production data was used.
- Branch: `dev/hardening-2026-12-21` in `guywhitesmile/yardapp-chat-app`. The existing `audit-handover-2026-12-21` branch is unchanged.
- The exact commit SHA is given in the handover message, because a commit cannot contain its own hash.

## 1. Architecture and data flow
React frontend (`frontend/`), FastAPI backend under `/api` (`backend/`), MongoDB.

**Structured chat entry** (`structured.py`) creates:
- the source message
- the detail records: treatment instruction / medication course (`meds.py`), measurements, observations, service requests, Going Racing entries
- one ledger operation per real event (`ledger.py`, the same id from message to history)

From there:
- **Dailies** (`/dailies2`: `ledger.py`, `daycards.py`, `meds.py`) shows each dated entry.
- **Portals** (`portals.py`) tick that same row. Vet, Farrier and Clipping use `<kind>_jobs` keyed by date and row id. Transport uses `transport_trips` and `transport_journeys`. Each tick updates the horse history.
- **Accounts by day** (`portals.accounts_day`) reads only confirmed activity:
  - confirmed medication administrations
  - vet and clipping ticks
  - trips where the driver confirmed a horse travelled
- **Owners** come from `ownership.py`: dated shares plus an allocation status.
- **HRI** (`hri_declarations.py`, `hri_results.py`, `hri_matching.py`) supplies declarations, ran or did-not-run results, and stable HRI ids.
- **Intelligence** (`intelligence.py`) only writes suggestions; see `docs/INTELLIGENCE_INTEGRATION.md`.
- **Ask YardApp** (`ask.py`) answers from permission-filtered queries.

## 2. Confirmations
- **Single Accounts system:** the legacy Accounts & Billing code, screens, routes and charge generation were removed. See `docs/ACCOUNTS_BUSINESS_RULES.md`, which also covers migration and rollback. Tested by `test_legacy_billing_routes_and_generation_are_gone`.
- **Farrier is non-chargeable:**
  - There is no Farrier section in Accounts, the total is unchanged after a farrier tick, and the suggestion path makes no charge.
  - Tests: `test_journeys` portal journey, `test_cancelled_farrier_request_closes_the_original`, `test_reconciliation_is_off_by_default_and_only_suggests`.
- **Staff-only racing trips cannot create Accounts items:**
  - `test_staff_only_confirmations_never_reach_accounts`
  - `test_weight_alone_is_not_departure_and_staff_only_is_not_chargeable`
  - Withdrawn trips: `test_all_horses_withdrawn_before_departure_means_no_trip`
  - Did not run: `test_travelled_but_did_not_run_keeps_travel_history`
  - Separate lorries: `test_two_separate_lorries_to_one_racecourse`. The driver moves a horse to Lorry 2 or 3 before ticking; routine trips need no extra input.
- **Medication safeguards:**
  - Who can confirm: only admin, trainer, vet, barn manager and yard staff (portal and racing-office roles get 403). Only `meds.manage` roles can issue, amend, hold or cancel a course.
  - Stale confirmations: a withdrawn or cancelled course rejects them (409).
  - Duplicates: concurrent and replayed confirmations make exactly one administration (unique `med_key` and `client_id`).
  - History: corrections keep the original record and the person responsible.
  - Frequency: ambiguous wording is not scheduled.
  - Single-day course: the row says it starts and finishes that day, with one administration.
- **HRI identity and ownership:**
  - A distinct HRI id never overwrites another horse.
  - Leavers keep their history.
  - Accounts uses owners on the activity date, never current HRI owners. Shares, Yardman account and gaps are shown as an unresolved allocation.
  - Test: `test_ownership_allocation_uses_the_activity_date_and_names_gaps`.
- **AI cannot create conflicting or duplicate records:**
  - The per-message engine never auto-records.
  - Reconciliation only writes fingerprinted suggestions.
  - Record counts are asserted unchanged after a run.

## 3. The 14 independent-audit findings
"Test" names refer to `audit/test_audit_findings.py` unless stated. **Every expected outcome below was met in an isolated real MongoDB run.**

| # | Finding | Cause | Change | Test | Remaining limitation |
|---|---|---|---|---|---|
| 1 | A deleted service still shows in Accounts | Accounts did not check the source message | Kept, with a "chat message deleted — check before charging" review flag | test_deleted_message_keeps_the_confirmed_service_for_review | Henry decides charging |
| 2 | A cancelled Farrier request stays tickable | Cancellation did not close the original row | It leaves the portal; a tick returns 409 | test_cancelled_farrier_request_closes_the_original | — |
| 3 | A vet completion makes 2 rows | Request and result had separate identities | Linked to one operation | test_vet_completion_links_to_the_request, test_scope_request_and_result_are_one_activity | — |
| 4 | Crash recovery skips the missing plan | Recovery assumed all-or-nothing | Each step is idempotent and re-run | test_interrupted_structured_write_finishes_the_missing_plan | — |
| 5 | A withdrawn course accepts an old tick | No state check at confirm | Course state is checked (409) | test_withdrawn_course_rejects_a_stale_tick | — |
| 6 | Single-day course shows no finish | The phase showed only Starters | Single-day flag on the row | test_single_day_course_shows_it_finishes | Displayed as a flag, not a separate Finishers row (avoids two requirements) |
| 7 | Free-text frequency is scheduled | Loose parser | Only recognised frequencies are scheduled | test_unclear_frequency_is_not_scheduled | — |
| 8 | A racing weight counts as travel | Weight implied went | "Went" is a separate tick | test_weight_alone_is_not_departure_and_staff_only_is_not_chargeable | Henry may confirm a different rule |
| 9 | A confirmed journey disappears when its message is withdrawn | The trip was built from live messages only | Kept, with review flag and mileage from the time of travel | test_confirmed_journey_survives_withdrawn_message_and_mileage_is_kept | — |
| 10 | Staff-only travel is charged | Trips were included without horses | A horse is required (confirmed rule) | same as #8, plus test_phase2 staff-only test | — |
| 11 | A deleted pending message is recreated | Recovery ignored deletion | Recovery skips deleted or withdrawn sources | test_deleted_pending_message_is_not_recreated | — |
| 12 | A stopped poultice shows the next day | Stop needed a later timestamp | A same-moment Stop also ends it | test_stopped_poultice_not_shown_next_day | — |
| 13 | Two HRI ids overwrite one horse | Name-based matching | Matching by stable HRI id | test_two_hri_ids_with_one_name_never_overwrite_one_register_horse | Live HRI not exercised |
| 14 | An untick leaves no history | Untick was not recorded | Untick is written to the horse history | test_portal_tick_updates_activity_and_untick_is_in_history | — |

### Independent check script compatibility
`YardApp-independent-checks.py` now reports 12 passes, 1 difference (#6, a design choice) and 16 checks it cannot run.

- **Why 16 cannot run:** its in-memory fake MongoDB does not implement operations the hardened code now relies on for safety: `ReturnDocument`, `find_one(sort=)`, `upserted_id` and `$setOnInsert`.
- **Why that is acceptable:** each of those scenarios is covered by a stronger test on a real MongoDB in the table above. None was removed or skipped.

## 4. The 15 previously failing older tests
None was a product defect. Each was resolved one by one:
- **Reliability (10):** a channel id was hard-coded from an old setup; it is now looked up by name. The suite also needed the test Clerk key from `backend/.env`.
- **Antibiotics (3):**
  - Antibiotics have no tubes (agreed 2026-12-20).
  - "Demo 3" was renamed Baytril.
  - The Leavers wording now uses "·".
- **Portals and Accounts (2):**
  - The section set changed (no Farrier, merged Racing / Transport, Clipping added).
  - Going Racing needs an HRI declaration, which the test now seeds.
  - `vet_done` was renamed `portal_done`.
  - Racing weights now sit in the Weights card.
- **Medication concurrency (in this phase):** the racing-office role may no longer confirm medication, so the concurrency test now uses yard staff.

## 5. Final results (this commit)
- Audit suite, isolated real MongoDB: **65 passed, 1 skipped**. The skip is an Ask rate limit after the full run. Output: `audit/RESULTS_audit_suite.txt`.
- Older isolated suites: **55 passed**. Output: `audit/RESULTS_older_suites.txt`.
- Independent testing agent (`test_reports/iteration_42.json`):
  - 58/58, plus 7 of 8 adversarial checks.
  - Its one minor bug (a tick could carry a mismatched racecourse) and two cosmetic or edge items are fixed. Re-run: 65 passed.
- Screenshots: `audit/evidence/` (Chats, Dailies, Accounts desktop and mobile, You).

## 6. Verified by what
| Area | Backend tests (real DB) | Browser | Physical device |
|---|---|---|---|
| Structured → Dailies → portals → history → Accounts | Yes | Read-only smoke | No |
| Duplicates, concurrency, replay, interrupted writes, deleted-message recovery | Yes | No | No |
| Offline outbox and stale offline confirmation | Server-side checks yes | Earlier browser tests | **No real iPhone** |
| HRI | Fixtures only | — | **Live HRI not tested** |
| Outage monitoring | In-app monitor only | — | **External outage alerting not verified** |
| Intelligence | Simulated provider only | — | **No real model** |

## 7. Decisions needed from Henry
1. The Racing / Transport charging formula, staff rates and how costs are split.
2. Prices and chargeability for vet work, clipping, antibiotics, other medication, bandages, poultices and supplies.
3. Is a racing weight acceptable as proof that a horse travelled? (Currently no.)
4. Ownership allocation rules for past dates and Yardman account mapping where it is missing.
5. Approval of an AI provider, a spending cap and activation of the once-daily reconciliation, including image and vet-board reading.

## 8. Real-world acceptance procedure (later, on staging with consent)
1. Post a Peptizole course for a test horse. Check it in Dailies (Starters), then tick it with 2 tubes on an iPhone. Accounts should show €36.
2. Put the phone in flight mode, tick a dose, close the app, reopen it online. The dose should appear once.
3. Cancel the course on a second phone, then send the stale tick from the first. It should be rejected.
4. Post a Farrier request, tick it in the Farrier Portal. It should show in horse history, and Accounts should be unchanged.
5. Post Going Racing for 2 declared horses with staff. Tick staff only: nothing in Accounts. Move one horse to Lorry 2, tick both horses: two trips appear.
6. After the race day, run an HRI results sync (read-only). Check Ran or Did not run.
7. Restart the backend during a structured post. Check one record exists and none were lost.
8. Revoke a user and switch accounts on the same phone. Check that no cached data from the previous user is shown.
9. Post in Knockeen Accidents. Check `processing_jobs` and `intelligence_suggestions` contain nothing from that chat.
