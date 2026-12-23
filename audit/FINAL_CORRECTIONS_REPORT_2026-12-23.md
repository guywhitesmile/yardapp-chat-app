# YardApp — Final targeted corrections and release report (2026-12-23)

Preview: https://yardapp-stage--0wdaf3x7.preview.emergentagent.com · Production (older build, NOT updated with this work): https://yardapp-stage.emergent.host
GitHub: save with "Save to GitHub" to branch `23rd-dec`. The agent cannot push, so the exact final commit SHA is the one GitHub shows after that save. Base reviewed: `32d3f81`.
Status: **preview only, unpublished** (as requested). Everything below was tested in an isolated fictional database (`yardapp_audit`) or the synthetic preview data. Nothing touched real yard records, and no real staff or suppliers were notified.

## 1. Super Intelligence defects (independent tests: 9/9 pass, assertions unchanged)
| Defect | Fix |
|---|---|
| A. Yesterday's dose covered today's | A medication finding now matches only a record on its **exact** day (other work keeps ±1 day for next-morning reports) |
| B. Full clip covered trace clip | Clip type compared (full/hunter/trace/blanket/bib/chaser/irish) |
| C. X-ray back covered X-ray left fore | Site, limb and side compared for x-ray/scan/clip/nerve block/injection. Detail the record lacks = ambiguous, so the finding is kept for review |
| D. "Recorded with the form" closed without a record | Returns 409 unless the matching saved record exists. Any newly saved record re-matches that horse's open findings within ~2 s with no second tap (`record_event` → `recheck_soon`). "Not needed" requires a reason, and the person and reason are kept in history |
| E. Same-status amendment kept the old date | New dates, quantities or detail update the finding even when the status is unchanged. Previous values are kept in history |
Also fixed: the review crashed on administrations without `scheduled_date`, and farrier "Full set" was not recognised as shoeing.

## 2. AI scheduling and reliability
- Settings unchanged: own Anthropic key, `claude-sonnet-5-6`, $5/day, $50/month, 16:30 and 21:30 Dublin, all editable in Admin › AI review. Turning it on/off and Run now both ask for confirmation.
- Busy days are read in consecutive batches (up to 25 × 400 messages per review) until drained. If a budget or provider stop happens, the checkpoint stays at the last processed message, so the backlog is kept (test: 130 messages with tied timestamps, batch size 50 → 3 batches, all 130 read once).
- Each slot is monitored on its own. A completed 21:30 no longer hides a failed 16:30 (test included). The health monitor emails once on failure and once on recovery. A failed slot is retried every 20 minutes.
- If Anthropic is down or a limit is reached, only the review stops. The rest of YardApp is unaffected.
- Admin shows spend against both limits, the amount left, open findings and messages read.
- **Real-model accuracy (fictional data, `audit/intel_eval2.py`)**: 30 messages across 3 chats plus 1 confidential chat (every category, ambiguity, a "not that horse" correction, amendment, repeat, multi-horse, conflict, already-recorded work). 17/17 expected findings caught. 0 from the confidential chat. 0 duplicates. Correction handled. Already-recorded full clip suppressed. Already-recorded farrier "full set" was a false positive, now fixed (shoeing synonyms). The unidentified "big grey one" was correctly raised for review. 32 s, **$0.088**. Earlier 7-case run: 7/7, $0.06.
- Privacy: owner confirmed staff have been told. Only ordinary, non-confidential chat text, transcripts and attachment text are sent. Anthropic API default: no training on API data, limited retention (confirm the account's own data settings in the Anthropic console).

## 3. Stomach scope "Result pending" from Chats
It now marks the same open request's Vet portal row as Results pending (the same as the vet's own button). That shows in Henry's and staff Dailies and in the horse history. A later result completes the same activity with no duplicate and no charge before completion. Independent test `test_scope_result_pending_is_not_completed` passes, plus a new end-to-end test.

## 4. Dailies and portal lifecycle
- The three-dot menu beside actionable rows in Dailies (Services cards and other rows) and in all supplier portals offers: Reschedule (date + reason), Cancel request, Record not completed, Correct the completion / Undo cancel, and Results pending (vet). The one-tap tick is unchanged.
- Same activity throughout. The original day keeps the row, showing "Rescheduled to <date> · reason · person", and it can't be ticked there. The new day shows it with "Moved from…". Repeated moves keep one activity (no duplicates).
- Per horse: acting on one horse of a multi-horse instruction splits only that horse into its own record on the same activity. A portal tick now moves only the ticked horses' records.
- Conflicts: changes are conditional on the current state and version. A supplier completion is never overwritten (409 "Already reported completed by …").
- Cancelled, not done or reopened work produces no charge (portal completion withdrawn, with history). Past days stay editable.

## 5. Requires attention dropdown
- A slim white row with a red border, alert icon, count and chevron. Collapsed by default and hidden when nothing is outstanding.
- Categories: medication unconfirmed, vet/supplier results outstanding (neutral colour), farrier/clipping/other requests overdue or still open, travel not confirmed, today's chat questions, and possible AI gaps (separately labelled, not counted when the same horse and work is already listed).
- Items open the exact work (`&op=` opens its sheet).
- Strictly the selected date: nothing rolls forward, future days are never flagged, and today's work is flagged only after 16:00. A resolved item drops off.

## 6. Medication exceptions
"Not given" now requires a reason on the server too. Unconfirmed doses stay on their own day and are never carried forward (test included). Existing correct, amend, cancel, duplicate and authorisation rules are unchanged.

## 7. Notifications and reminders
- When work is requested or cancelled in Chats, or rescheduled, cancelled, not done or reopened from Dailies or portals, the supplier team (visiting vet, farrier, clipper, chiropractor, physio, driver) gets **one combined** notification per chat entry, with a deep link to their portal and date. Repeats are blocked. There is an in-app inbox fallback (portal users can now read it).
- 16:00 reminders: each person gets one message covering only their roles' open work today (plus results to add). Medication reminders go to everyone with the "confirm medication" right, as you chose; in the current role matrix that includes yard staff. Repeats are blocked, and a held reminder is re-checked just before sending (dropped if everything is resolved).
- 17:30 Henry summary: only when that day has exceptions. It opens that day's Dailies.
- Quiet hours 21:00–06:30 apply to everything except chat messages. Lock-screen text is generic ("You have a new YardApp update"). Statuses are recorded as queued / provider_accepted / failed / cancelled_resolved. **Provider acceptance is not proof that a phone received it.**
- Not built: immediate notification for "materially amended" through a re-sent chat form (only reschedule, cancel and new requests). Transport requested notifications are not built; transport is included in reminders.

## 8. Staff, cover and When I Work
Work belongs to the team or role, so anyone authorised can complete it under their own name, and managers can reschedule or reassign the date. **When I Work currently provides the employee directory only (no shift data is read)**, so reminders are not filtered by roster. This would need WIW shift access.

## 9. Accounts
Tested in isolation: normal completion, cancel, not done, correction (reopen), results pending, unconfirmed medication and "not given" produce no charge. The existing completion, transport-actual-horses, Peptizole €18 and Antepsin €6.25 and farrier-excluded tests all still pass. AI findings never create charges.

## 10. Performance (isolated server on this shared container, not production)
| Burst | channels p95 | Dailies p95 | meds p95 | send p95 | errors / lost / duplicates |
|---|---|---|---|---|---|
| 100 users (before, independent CI) | 468 | 1346 | 468 | 920 | 0 |
| 100 users (now, this container) | 686 | 2259 | 761 | 1463 | 0 |
| 200 users (before, independent CI) | 1254 | 3630 | 1279 | 2627 | 0 |
| 200 users (now, this container) | 1283 | 4607 | 1498 | 3493 | 0 |
The "now" numbers come from a slower shared machine, so they are not a like-for-like comparison. Dailies is the slow path under a burst and has **not** been optimised further. Cross-user updates: open shared screens now check a single "anything changed?" endpoint every 2 s (shared by every open screen, one indexed lookup) and reload when it moves. Expected delay is ~2–3 s, down from up to 10–12 s. This was not measured on devices. Startup, cached-open, search and other on-device targets were **not re-measured** in this round.

## 11. Offline
Fixed: reopening the app with no signal no longer sends a signed-in person to the sign-in screen. Their saved copy and queue stay under their own identity. The queue and identity rules are unchanged. **Not verified on a physical phone.** iOS may evict the saved copy after long inactivity.

## 12. Visual
No redesign. Long horse names now wrap in portal and Services rows, and the new controls follow the existing style. Phone-width (390×844) browser checks passed (iteration_54). The three-year, hundreds-of-records horse history test was **not** run in this round.

## 13. Production integrations, monitoring and backups
See the production check below. Nothing can be called verified in production until it has run there successfully.

## 14. Tests
- Isolated full run: **422 passed, 0 failed**: existing regression (phases 2–9), independent operational matrix (incl. the scope case), independent edge cases, 9/9 independent intelligence.
- After the final fixes: phase 8 + phase 9 + intelligence + shared-Wi-Fi: 28 passed.
- New tests: `test_phase8.py` (approval defaults, limits, cron secret, slot monitoring, busy-day draining, evidence) and `test_phase9.py` (reschedule twice, cancel/not done reasons and no charge, per-horse split, conflicts, permissions, scope pending, combined notification, reminders/summary dedupe, date-only attention, medication carry-forward and reason).
- Capacity: 100 and 200 distinct users, every request 200, all messages saved once.
- One old assertion was updated to the new rule: dismissing a finding now needs a reason.
- Browser (testing agent, iteration_54): outcome menu, reschedule, cancel, portal lock, attention dropdown and spend line all passed. Its findings (future-date flag, other-day questions, same-date reschedule, no-date page, labels, NaN) were fixed afterwards.
- **Not re-run in this round:** the independent Playwright suites (66 mobile, 15 supplier, 24 admin, medication/offline browser scripts) and the 15 advanced-correction script outside pytest. They need the audit UI server and are best re-run in the independent CI on the saved branch.

## 15. Remaining before a controlled pilot
1. Save to GitHub (`23rd-dec`), re-run the independent CI suites on that commit, then publish.
2. After publishing: confirm in production that the 03:15 backup (plus a restore check), 05:15 HRI, 05:30 WIW, 16:00 reminders, 16:30/21:30 AI and 17:30 summary have each actually run.
3. Physical iPhone/Android: push receipt, offline reopen, keyboard and sheets.
4. Decide whether yard staff should get medication reminders (that follows from the current role matrix).
5. Dailies performance under heavy bursts; WIW shift access if roster-aware reminders are wanted.
**Recommendation:** ready for a **controlled pilot with a small group** after steps 1–3. Not yet for all 59 staff at once.
