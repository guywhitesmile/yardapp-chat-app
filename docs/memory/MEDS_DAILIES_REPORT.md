# Chats → Dailies → Horse profile: Peptizole & Antepsin (report, 2026-12-19)

## What was built
| Part | Where |
|---|---|
| Course on the existing treatment instruction (no new medication database): a structured Peptizole/Antepsin card from a trainer, vet or barn manager gets `course` = scheduled, once a day from start to last day (inclusive). From anyone else the card posts exactly as before and is marked "not scheduled". The same course sent twice is marked duplicate. | `backend/meds.py` `attach()`, called from `structured._record` |
| Dailies → Treatments & Medication: Peptizole/Antepsin Starters, Continuing and Finishers (empty sections hidden). Each row shows the horse, day n of N, dates, tick, status, x/N given, who instructed it and the original message. | `GET /api/meds/day`, `frontend/src/components/MedChecklist.jsx` |
| Tick = one administration record: horse ID, medication, instruction ID, scheduled day, time given, the confirmer's name and user ID, and the chat message reference. Never automatic. | `POST /api/meds/confirm` (collection `administrations`, unique `med_key` and `client_id`) |
| "Mark not given" with a reason; correcting a mistaken tick keeps the original (status `corrected` plus who, when and why). | `POST /api/meds/administrations/{id}/correct` |
| Changing dates or cancelling (trainer, vet, barn manager): future days follow automatically, ticks already made always stay, and the history keeps issued → amended → cancelled. | `POST /api/meds/courses/{id}/amend`, `/cancel` |
| Overlapping courses for the same horse and medication are flagged on each day they overlap, and ticking is blocked until one is cancelled. | `meds_day` conflict flag |
| Offline: a tick is saved on the phone (the same outbox as chat messages), shows "waiting to sync" and is sent when signal returns, keeping its original time. Retries and two people ticking at once never make a second record. | `lib/api.js` outbox type `med` |
| Horse profile → Medication: Treatment instructed / scheduled / cancelled, the changes, and one line per day: Administration confirmed (name, time) / Reported not given / Not confirmed / Scheduled. | `meds.horse_courses`, `SectionViews.jsx` `CourseLog` |
| Dailies restyled like Chats (racing-green bar, logo, date bar, chat-style rows). Veterinary is now its own section. "Horse Dailies (Demo)" removed from the menu. | `Dailies.jsx`, `DailyCategory.jsx`, `ledger.py` groups, `Shell.jsx` |

Permissions: issue, change or cancel = trainer, vet, barn manager (`meds.manage`); tick = every approved user (`meds.confirm`).
Not built, as asked: tasks, reminders, acknowledgements, AI dose advice, billing changes. The chat card's existing potential-charge behaviour is unchanged.

## Tested (isolated test database `test_database_reliability` on port 8002; the real preview data was not used)
Backend journey `backend/tests/test_meds_dailies_isolated.py`: **12/12 passed** (log: `test_reports/meds_journey_log.txt`)
1. Henry posts Peptizole for 3 horses, today to +7 days → 3 courses scheduled, and the chat card is unchanged.
2. Day 1: 3 Starters (due); day 4: 3 Continuing; day 8: 3 Finishers (scheduled, can't be ticked yet); the day after the last day and the day before the start: none.
3. Aoife (yard staff) ticks one horse: the record holds every required field, and the other horses stay unticked.
4. The horse profile shows that day as "Administration confirmed · Aoife Murphy".
5. Siobhán (barn manager) sees the same tick.
6. The same tick sent twice → 1 record; 6 simultaneous ticks by two people → 1 saved, 5 told "Already recorded by …".
7. A mistaken tick corrected (the original is kept); a tick made 2 hours earlier without signal syncs once, with its original time.
8. Last day moved from day 8 to day 10: the finisher moves to day 10, day 8 becomes continuing, and the earlier tick is kept.
9. Cancelled: future days are gone, and the day already given stays on Dailies and the horse profile.
10. Yard staff and racing office can't change or cancel (403), an unapproved user can't tick (403), a future day can't be ticked (422), a yard staff Antepsin card posts but isn't scheduled, and a barn manager can change dates.
11. Exact duplicate → marked duplicate; overlap → both flagged and ticking blocked.
12. Antepsin over the last 3 days: "not confirmed", "not given" with a reason, and a finisher due today.

Frontend (testing agent, iteration_32, 390px wide, against the isolated backend): every flow passed, including the offline tick (waiting to sync, kept through a reload, synced once with its original time). The issues it found are fixed: the green top strip on Dailies, a word breaking in the horse card, the amber "waiting" circle, labels on cards that weren't scheduled, and the course log wording after a cancel.

Screenshots (390px): `memory/screens/1_dailies.png`, `2_treatments_medication.png`, `3_treatments_medication_full.png`, `4_row_sheet.png`, `5_yesterday.png`, `6_future_day.png`, `7_horse_profile_course.png` (re-create with `python scripts/meds_screens.py <horse_id>` while the isolated backend runs).

## Not tested on a real iPhone
Real-device offline behaviour (airplane mode) and the 15-second refresh between two real phones have only been checked in a browser.

## Note on existing cards
Peptizole/Antepsin cards sent before this change were checked once, using the same rule. Cards sent by an administrator account (not trainer, vet or barn manager) stay "not scheduled".
