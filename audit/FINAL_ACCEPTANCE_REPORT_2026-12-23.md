# YardApp – Final Acceptance Report (2026-12-23)

Scope: the complete application in the preview environment. It used the real HRI register and the live HRI / When I Work connections (read-only), with isolated TEST_ / fictional records for anything that would change yard history. **Not published.** Paid AI is still off.

## 1. Independent audit findings – causes, fixes, regression tests
| Finding | Root cause | Fix | Regression test |
|---|---|---|---|
| Minella Machine Peptizole 11–24 Dec (1 dose) in Dailies/Vet Portal, but 12–18 Dec with no doses on the horse record | There are two horse records called "Minella Machine". The 11–24 course and its dose belong to an **archived test horse** (hidden when the real HRI horses were synced on 12 Dec). The 12–18 course belongs to the real HRI horse. Dailies and the Vet Portal still listed courses on archived horses. | Courses on archived or merged horses no longer appear in Dailies or the Vet Portal and cannot be confirmed. Departed horses show only doses already given. | test_phase6::test_course_on_a_hidden_test_horse_is_not_shown_in_dailies; iter48 acceptance |
| Withdrawn instructions still due | A **stopped** instruction (Treatments → Stop) left its Dailies course "scheduled". A withdrawn course's earlier doses also disappeared from the horse record. | Stopped or withdrawn courses are no longer due from that day, and late or queued ticks are refused. Doses already given stay in Dailies (for that day) and on the horse record under "Cancelled or withdrawn". | test_phase6 stopped / withdrawn tests |
| Secondary roles ignored in role protection | Rank checks and the "keep one admin" count only looked at the main role | Protection now uses the strongest of the main and secondary roles. The admin count includes secondary admin roles. | test_phase6::test_secondary_admin_role_is_protected_and_counted |
| Cached data after a permission reduction | Saved screens were dropped only when the main role changed | The app checks identity every 60 s and when it is reopened. Any lost permission or barn change drops all saved screens. A 401/403/404 drops that screen's saved copy. | iter48 (reload after 56 s, cached horse screen removed) |
| Intelligence skipped same-timestamp messages and mishandled edited older messages | The checkpoint was a bare timestamp, read with "strictly after", so messages sharing the cut-off time were skipped. Fetching by creation time could also move the checkpoint wrongly for edited messages. | The checkpoint is now a cursor of time plus message id, with messages ordered by their last change inside the window. Edited voice transcripts are stamped so they are re-read. | test_phase6 same-timestamp and edited-message tests; test_phase5 large window |
| (found during testing) The restore check crashed the preview database ("Too many open files") | Restoring about 80 collections into a new database opened about 80 new files on the database server | The restore check now writes every record back into one holding collection, counts per collection, then empties it | test_phase5 backup test; real run: main 82 collections passed, replay 56 passed |

## 2–6. Workflows verified (iteration_45–48, audit suite)
- **All 17 structured categories** open as bottom sheets and save correctly. Verified: horse search on the HRI register, several horses with independent values, edit/remove before posting, the draft kept after closing and after reload, offline posting delivered once, correct chat group, and no duplicates.
- **Vet:** Vet Board → Vet Portal (7–9 s) → result and completion → Henry's and staff Dailies (about 9.5 s). The horse record shows it once. Accounts lists it as evidence with the price "to be agreed". Results-required procedures and "results pending" both work. The vet sees Treatments & Medication (Starters / Continuers / Finishers), read-only.
- **Farrier / Clipping / Chiropractor / Physio:** instructions, completion and notes reach the portal, Dailies and the horse record. Farrier is never charged. Last-seen dates come only from completed or imported visits. Historical imports are idempotent, with no appointments or charges.
- **Racing & Transport:** Going Racing goes to the driver portal. Per-horse travel confirmation, mileage, custom trips and separate journeys work. Only horses confirmed as travelled count as transport evidence.
- **Medication:** Peptizole €18 per confirmed tube; Antepsin €6.25 per tube (2 tubes = €12.50 seen). Also verified: amend, cancel, overlap flagged, back-dated doses keep their day with no invented time, simultaneous ticks make one record, offline ticks, and withdrawn or stopped courses.
- **Horse records:** six sections using the Dailies names. Medication is grouped as Current / Upcoming / Previous / Cancelled or withdrawn, with each dose day by day.
- **Accounts-by-day:** temperatures, weights and farrier are not chargeable. Planned, cancelled, duplicate or imported work is not charged. Every line links to its source and horse.
- **Personnel:** approval filters, bulk approval, several roles, chat groups, role matrix (portal roles locked), revocation and escalation protection all work.
- **Performance (390 px):** chat list after reload 43–104 ms; open chat 193 ms; a sent message shows in about 2 ms; bottom sheet opens in about 2 ms; horse search is immediate.

## 7. Live integrations (read-only, 23 Dec)
- **HRI horses and owners:** the scheduled sync path ran successfully. 158 horses in care, 146 racing-active, 5 marked departed (histories kept), 10 unmatched. Owners are matched by unique exact owner name; HRI owner IDs are not reliable.
- **HRI declarations:** fetched successfully. No declared runners for 24–27 Dec at the time of the check. The racing workflow was verified with isolated test records.
- **HRI results:** last fetch succeeded (6 yard runners, 19 Dec).
- **When I Work:** the scheduled path succeeded, 59 staff, **1 linked** to an app account.
- **Backups:** the backup and restore check passed in preview for main and replay.

## Production-only or physical-device checks still required
1. Publish, then confirm the 03:15 backup, 05:15 HRI and 05:30 When I Work runs in production. The live backup failed on 20–22 Dec before this fix.
2. Phone keyboard behaviour in the bottom sheet, and push notifications, on real iPhone and Android devices.
3. Live phone-number sign-up with real SMS (preview uses test numbers).
4. Failure-alert email to the administrator address from production.
5. Optional hardening: clear `PREVIEW_AUTO_LOGIN_EMAIL` in the production secure settings.

## Business decisions needed from Henry
- Prices or rules for vet, clipping, chiropractor, physio, other services and transport.
- Owner shares, historical ownership and Yardman mappings.
- Linking the other 58 When I Work staff once they register.
- Whether the archived test "Minella Machine" (and other hidden test horses) should be merged into the real HRI horses or stay hidden.

## Readiness
Ready for **controlled operational use** once it is published and the production checks above pass. No open functional defects. Minor cosmetic items: course author shown as a username; a snapshot of a "horse not found" screen can be saved.

## Test totals
- Isolated audit suite: **126 passed**
- backend/tests iter45 + iter46 + iter48: **40 passed**
- Browser: iteration_45–48 (iteration_48 forced summary: all workflows PASS)
