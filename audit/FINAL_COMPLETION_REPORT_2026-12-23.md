# YardApp — Final completion report after the independent post-corrections audit (2026-12-23)

Base audited: `730f5ec4`. Preview: https://yardapp-stage--0wdaf3x7.preview.emergentagent.com. **Not published** (awaiting your approval).
Save with "Save to GitHub" → branch `23rd-dec`. The agent cannot push, so the final commit is the one GitHub shows after that save.
All tests used the isolated fictional database `yardapp_audit` or the synthetic preview data. No real yard records were changed, and no real staff or suppliers were notified. AI accuracy figures come from a real Claude call on fictional data; the independent AI tests use a stub.

## 1. The six independent defects
| # | Defect | Resolution | Independent test |
|---|---|---|---|
| 1 | X-ray finding hidden behind Bloods | Requires Attention now suppresses an AI finding only when the **same procedure** (procedure words, site, side) is already listed for that horse that day | `test_attention_does_not_hide_unrecorded_xray_behind_bloods`: pass |
| 2 | Second date lost in a multi-date chat | The duplicate key now includes the date (and the course for racing); retries still deduplicate | `test_supplier_notification_for_two_dates_is_not_silently_discarded`: pass |
| 3 | Farrier reminded because vet work is open | A held reminder is rebuilt for **that recipient** just before sending (their roles, their open work, that date). It is never sent to removed, inactive or pending users, and it links to the recipient's own portal and date | `test_held_reminder_does_not_send_to_farrier_after_farrier_work_resolved`: pass, plus phase 10 removed-user test |
| 4 | Summary said nothing outstanding when results were pending | Henry's summary and checks list "N vet results awaited (work done)" separately. Suppliers are asked to *enter results*, never to repeat the work | `test_pending_only_results_in_henrys_summary`: pass |
| 5 | Cancel after reschedule hid the reason | The latest final outcome (Cancelled / Not done · reason · person) is shown first on the affected day, with the earlier move underneath. History is kept and nothing is duplicated | `independent_outcomes_browser.py`: **3/3** (was 2/3) |
| 6 | History paging stuck after 200 same-day records | Stable `date|id` cursor (the horse page uses it). Older date-only requests return the whole boundary day. Every record is reached once, with no repeats and no endless paging | `test_history_page_boundary_more_than_200_same_day`, `test_three_year_history_paginates…`: pass |

## 2. Notifications (in-app inbox always; push where a device is registered; quiet hours 21:00–06:30)
- **New work:** vet, farrier, clipping, chiropractor and physio teams get one combined message per chat entry and date.
- **Transport:** racing travel entered in Chats → drivers, one alert per course and date. A new custom trip → the other drivers, once.
- **Changes:** a later chat entry that amends existing work → "changed". Reschedule, cancel, not done and reopen from Dailies or a portal → the team.
- **16:00 reminders:** one per person, only for their own roles' open work (or results to enter). Medication reminders go to the medication-confirm right.
- **When I Work:** the account **does publish shifts**: 82 shifts read for 24 Dec, read-only. They're now stored at each 05:30 sync. Linked staff with no shift that day are skipped. **Unlinked staff are never assumed off duty, and only 1 of 59 staff is linked today**, so linking accounts is what makes rostering effective.
- **17:30 Henry summary:** only when there are exceptions.
- **Delivery evidence:** the database records queued / provider accepted / failed / cancelled-resolved. **No real-phone receipt was tested.** Provider acceptance is not proof of delivery.

## 3. Horse history
- Long lists (more than 30 records or more than one year) are grouped under **year headings with record counts**, with month labels in busy years. Each year folds and unfolds.
- The design, category names and order are unchanged.
- Requested, completed, cancelled and rescheduled pills, results, notes, original-message links, dates and people are kept.
- Three-year fixture (365 records) reached through the real mobile UI: pass.

## 4. Scheduling: the production cause found and fixed
**The platform runs at most 5 schedules per app** (only the first five in the file). There were 9, so the AI reviews (and the new 16:00/17:30 jobs) were ignored in production.
Now there are exactly 5:
- the four proven HRI and When I Work schedules, unchanged;
- one **yard clock** every 15 minutes, which runs each Dublin-time job once per day: backup 03:15, reminders 16:00, AI 16:30, summary 17:30, AI 21:30. A missed tick still runs the job within 2 hours, and never later.

Proven in the preview: a wrong secret gets 401, the job due at the time ran once, and a second tick ran nothing. The health monitor alerts if the clock stops for more than 45 minutes or a job fails, and AI slots are still monitored individually.
**Production backups:** the last three scheduled production backups (21–23 Dec) **failed** under the old method. The current live build has the fix, but no production success has been seen yet.

## 5. Tests (latest code, isolated)
- Existing and new API suites, plus the independent post-corrections (16), intelligence (9), operational matrix (239) and edge-case suites: **444 passed, 0 failed** (12 min 26 s).
- Independent browser suites against a real production-style build: **66/66** mobile workflows, **24/24** focused browser recheck, **21/21** admin recheck, **15/15** supplier live views (Henry 1.8 s, staff 0.79 s update), **32/32** medication checks, offline 2/2, cold offline reopen 2/2, new outcomes/history **3/3**.
- New `test_phase10.py`: trip alert once, removed user, roster filter, cursor over 450 records, results-awaited summary, yard clock.
- Found and fixed during testing: Dailies read at most 1,000 records for one day, oldest first, so an extreme day could silently drop the newest work. The ceiling is now 10,000.
- No independent assertion was weakened.

## 6. Accounts
Unchanged rules, all passing in the matrix and lifecycle tests:
- Peptizole €18 and Antepsin €6.25 per confirmed tube.
- Farrier never charged; observations never charged.
- Planned, cancelled, not-done and reopened work produces no charge, and re-completion produces exactly one.
- Results pending is not charged; transport uses only the horses that actually travelled; historical imports produce no charges.
- Missing prices, ownership shares and Yardman mappings stay explicitly unresolved.

## 7. Performance
Already-open screens update within about 0.8–1.8 s through the change check. Bursts: 100 simultaneous users, every request succeeded (500/500: channels, Dailies, day view, 200 messages sent). 200 simultaneous users, every request succeeded (1,000/1,000). The earlier 200-user failure was the test machine running out of connections, not the app. Dailies is still the slowest endpoint under 100–200 simultaneous users. No architectural change was made. Startup and search timings were not re-measured on a real phone.

## 8. Decisions for you or Henry
1. Link the When I Work staff to their YardApp accounts (1 of 59 today) so reminders respect shifts.
2. Should yard staff get medication reminders? They hold the confirm-medication right.
3. Prices, owner shares and Yardman mappings for the chargeable services.
4. Approve publishing. Then the deployer checks the first 03:15 backup, a restore check, the yard-clock runs and the AI slots in production.

## 9. Recommendation
Ready for a **controlled pilot with a small group** once it is published and the first production backup and yard-clock runs are confirmed, and push has been checked on one iPhone and one Android phone. Not yet for all 59 staff at once.
