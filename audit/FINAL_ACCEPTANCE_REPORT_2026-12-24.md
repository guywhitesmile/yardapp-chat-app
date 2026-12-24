# YardApp — Final acceptance report (2026-12-24)

Branch to save: `23rd-dec` (use **Save to GitHub**). **Not published.** All destructive, concurrent and operational tests used the fictional database `yardapp_audit`. No real staff or suppliers were notified, and no trips or charges were created in real data.

## 1. Corrections completed
| Item | Result |
|---|---|
| Ownership simplified | Each horse in every Accounts section shows its **registered owner from HRI**. No shares or Yardman mapping are needed to show it. All Yardman account wording has been removed. |
| Warnings | An amber line appears only when the owner is **unknown** ("No owner on record for this date"), **ambiguous** ("Owner could not be confirmed in HRI") or **historically uncertain** (first seen in HRI after that date, or shares that don't add up). |
| Independent HIGH: account guessed for a name shared by two accounts | An older record takes an account number only if **every** matched sighting of that owner gave the same single account; otherwise none. Auditor test passes. |
| Independent HIGH: same-day A → B → A showed B | Each sighting records when it was last seen; the latest sighting that day wins, and stored snapshots never reorder it. Auditor test passes. |
| Independent MEDIUM: notice hid the real reason | The notice now covers price/rule only. Each horse shows its own genuine reason underneath. |
| Vet Treatments & Medication | Updates by itself: a dose recorded by yard staff appeared on the vet's open screen in **10 s**, with no reload (real browser). It stays read-only: ticks are disabled and the server refuses vet writes. Henry's Treatments page follows other people's doses in the same way. |
| Charging rules | Unchanged: Peptizole €18 and Antepsin €6.25 per confirmed tube; farrier non-chargeable; no invented prices or shares. |
| Distances | Kilometres throughout; older mile entries are converted when shown and kept unchanged in the records. |

**Fethard, 23 Dec (genuine data, read-only):** one trip in production, no duplicate created.
- Minella Machine (HRI 1205592): **Robcour**, account 18WX1.
- Akenathon (FR) (HRI 1202192): **Anthony N. Durkan**, account 22FB4.

Both were verified and seen in HRI on 23 Dec. The preview resolves both as "known", with no warning. The cause of the original message was that Accounts read only the ownership-share tables, which are empty, and never the HRI owner.

## 2. Tests
- **Isolated regression: 454 passed, 0 failed.** This includes:
  - all existing suites;
  - the auditor's suites: 239-case matrix, edge cases, post-corrections, intelligence;
  - the auditor's **`test_independent_hri_accounts.py`: 4/4** (previously 2/4).
- One of my earlier tests required a Yardman account before ownership counted as complete. I updated it to your new rule that Yardman isn't required.
- **Browser (phone-sized, fictional data):**
  - vet live update and Accounts wording: pass;
  - portal and Accounts screenshots at 390 px and 360 px in `audit/evidence-2026-12-24/`.
- **Earlier on this branch:** 66/66 mobile workflows, 15/15 live views, offline and cold reopen, 365-record history, and 100/200-user bursts. The independent audit has re-confirmed these.
- **Failed:** none.

## 3. Live integration status
| Integration | Proven | Only verifiable after publishing or on a phone |
|---|---|---|
| HRI horses, owners, declarations, results | Live read-only sync succeeded in the preview with the existing credentials (158 horses, 148 owners verified). Production shows 2 successful syncs. | Owner observations backfill in production at first start after publishing. |
| When I Work | Read-only: 59 staff, 82 shifts. | Daily 05:30 sync in production; only 1 of 59 staff linked. |
| Anthropic AI review | Key and model verified; $5/day and $50/month caps; confidential channels excluded; advisory only (cannot confirm doses, complete work or create charges). | 16:30 and 21:30 runs in production: these were **never registered** in production (5-schedule limit). Fixed by the yard clock, which takes effect on publish. |
| Backups and restore check | Python backup works in the preview; restore verification exists. | Production: last scheduled backups **failed** under the old method. The first 03:15 success after publishing must be confirmed. |
| Failure and recovery emails | Health monitor plus yard-clock heartbeat (alerts if no tick for 45 min). | A real alert email in production. |
| Push notifications | Notifications are created, combined per person, scoped by role and held overnight. | Delivery to a real iPhone and Android phone, and the deep link. |
| Staff registration and approval | Phone sign-up gives "pending" until an admin approves; permissions matrix tested. | A real staff phone signing up on the live site. |

## 4. Decisions for Henry
1. Prices or charging rules for Veterinary, Clipping, Chiropractor, Physio and Racing/Custom Transport (shown as "Price to be set" until agreed).
2. Link the When I Work staff to their YardApp accounts (1 of 59 today), so reminders respect shifts.
3. Whether yard staff (who can confirm medication) should receive the 16:00 medication reminders.
4. Approve publishing.

## 5. Genuine blockers to staff rollout
- **Not yet published.** The production schedule and backup fixes take effect only once published.
- One successful production backup and one real-phone push test should be seen before giving access to all 59 staff.

## 6. Exact post-publishing verification steps
1. Publish. Ask the deployment check to confirm **5 schedules registered**: yard-clock plus 4 HRI/When I Work.
2. Next morning, check:
   - a successful **03:15 backup** with restore check (Admin → System health);
   - **05:15/05:30 HRI and When I Work** syncs: success.
3. Open Accounts on **23 Dec** and confirm the Fethard card shows **160.9 km**, with Robcour and Anthony N. Durkan, and no warning.
4. At **16:00**, reminders go only to people with open work. At **16:30 and 21:30**, an AI review appears under Admin → AI review. At **17:30**, Henry's summary arrives only if there are exceptions.
5. On one iPhone and one Android phone:
   - sign up with a phone number and approve the account;
   - receive a push notification and tap it to open the right portal and date;
   - airplane mode: send a message and a tick, then reopen with signal; both arrive once.
6. Stop the backend briefly, or wait for a failed job, and confirm the admin failure email and then the recovery email.
