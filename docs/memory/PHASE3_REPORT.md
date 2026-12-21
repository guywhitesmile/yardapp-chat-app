# YardApp: Phase 3 implementation and architecture correction report (2026-12-04)

All work used fictional or synthetic data in the preview environment. **No real historical data has been imported.** Preview auto-login is unchanged. Formal task management remains disabled.

## 1. Phase 3 screens (built from the approved V3 designs)
| Screen | Route | Notes |
|---|---|---|
| Dailies | `/dailies` | White background, large title, day stepper, and the Accounts card pinned at the top for authorised users. Shows the Needs Attention row (today only, for the current user), the 5 categories with short summaries built from the actual records, and exceptions in amber: high temperatures, "planned, nobody reported it done", and conflicting messages. Past days are shown as they stood at the end of that day. Print and "Mark reviewed" are in the ⋯ menu. |
| Category | `/dailies/c/:group` | Grouped as Needs checking / Done / Planned / Noted / Cancelled or not done / Not reported yet. Tapping an item opens a sheet with the messages, per-horse status, charges, verification and history. |
| Accounts (Henry) | `/dailies/accounts` | Buckets: Today / Previous outstanding / Held for investigation / Reviewed (last 7 days). One-tap Approve and Query; Approve is hidden when the amount is unknown, a possible duplicate exists, or the charge is not ready. The arithmetic is shown on screen: today + earlier + held = combined. |
| Charge detail | `/dailies/charges/:id` | Amount, message bubbles, invoice, rate, owner, verification, status, Yardman ("not connected"), history. More → decline / defer / amend / resolve query. Heather also gets "Already in Yardman…". |
| Horse profile | `/horses/:id` | Summary cards appear only when data exists: temperature with its recording time (amber if ≥ 38.5 °C), treatment (verified running / awaiting verification / none recorded as running), next run. Below: Latest (newest first, tap for evidence), collapsible sections, Full history, Documents, Details and the quick temperature entry. |
| Needs Attention | `/dailies/attention` | One question at a time ("1 of N"), showing the original message bubble and your replies. Medication wording: "Treatment instruction reported in chat · Awaiting authorised verification — nothing is given from it until a vet or trainer confirms it". Reply by text or voice. "Edit details" is shown only to authorised users. |
| Heather's Accounts module | `/accounts` | Unchanged, except each charge now has "Already in Yardman…" (records who, when and the reference; labelled "reported by hand, not independently reconciled") and an explanatory note on the Export tab. |
| Bottom navigation | — | Floating pill with the active tab in a green tint (V3). Chats is still the default tab. |

Deviations from the mock-ups:
- Charge history shows the last 3 events.
- "Previous outstanding" and "Reviewed" are collapsed by default.
- A category with nothing recorded still appears, labelled "Nothing recorded".
- Quick record moved into the profile's Details section.

## 2. Architecture issues from the independent audit
Status key: **FIXED+TESTED** = fixed, with a passing automated test. **FIXED (untested)** = fixed, no automated test yet. **OUTSTANDING** = not fixed.

| # | Issue | Status | What changed | Test |
|---|---|---|---|---|
| 6A | Write consistency | **FIXED+TESTED (partly)** | Each `ledger.sync` opens a `write_journal` entry before it writes and closes it after. `ledger.recover()` (runs at server start, and via admin `POST /api/admin/recover`) re-runs open journal entries, re-syncs specialist records that have no operation, and re-links charges. Re-running is safe. The integrity report lists open journal entries. **Still outstanding:** the specialist write and the journal entry are not one transaction. A crash after the specialist write but before the journal opens is caught by the "record has no operation" scan only for new records; an update to an existing record in that window is not caught. A full outbox (journal written first) is part of Phase 4. | `TestChargeReadiness::test_open_journal_is_recovered`, `test_recover_relinks_interrupted_charge` |
| 6B | Charge readiness | **FIXED+TESTED** | `ready` is set only after the operation exists (and has not been merged away), the link write is confirmed, the charge's horse belongs to the operation, and horse, owner, service date and service are all present. Problems are stored in `ready_problems` and shown on screen. Approval is refused when not ready. | `test_ready_only_when_linked_and_complete` |
| 6C | Merge status | **FIXED+TESTED** | The status ranking is gone. For each horse, the latest dated evidence decides the status. If any records disagree (done versus cancelled or not done), the disagreement is kept in `conflicts` and `needs_review`, and shown in managers' Needs Attention and on the item. It is never resolved silently. Confidentiality survives the merge, and duplicate charges are held, not deleted. | `TestMerge` (later cancellation wins and the conflict is kept; plan → done with no conflict) |
| 6D | Corrections | **FIXED+TESTED** | Canonical values are on the operation, with `corrected.*` flags so a later sync can't overwrite a correction. Linked specialist records are updated: horse identity (swapped 1-to-1), `corrected_occurred_date`, `corrected_title`, service detail. Each linked record keeps a history entry with its old values. Open charges follow the correction; a horse change clears the owner, sets "needs information" and blocks approval. An approved charge goes to query. | `TestCorrections` (horse + date, title surviving a sync, approved charge → query) |
| 6E | Permissions | **FIXED+TESTED** | `query()` now combines your permission filter with any search filter using AND, so a search can never replace or widen it. For multi-horse records you only see the horses you're allowed to see; titles containing other horses' names are changed to "another horse"; history and conflicts are filtered too. Messages from groups you're not in keep only their role and time (no text, author or message id). Charge and invoice links are hidden without accounts access. Correct and merge check that you can see the record and every horse involved (old and new). Needs Attention leaves out items about horses outside your area. Accounts endpoints and summaries are limited to your horses and need accounts access. | `TestPermissions`, `test_merge_needs_record_level_access`, `test_correction_outside_scope_refused` |
| 6F | Historical state | **FIXED+TESTED** | `dailies2` returns `state_on_day` (from history up to the end of that day) as well as the current `state`. Past days show what was known at the time, with "later: Done" inside the item. Items not yet reported by that day are excluded unless they were planned for that day. | `TestHistoricalState` |
| 7 | Ask YardApp | **FIXED+TESTED (partly)** | Several horses per question. No silent widening: if a word search finds nothing, Ask says so. Invoice-number and Yardman-reference lookups. True totals ("showing 8 of N"). Charge permissions limited by horse. Medication answers separate a reported instruction from a verified instruction from a recorded administration. Requested date ranges apply to charges, treatments, administrations, outstanding items and movements. An optional `as_of` date (simulated clock) is accepted. | Covered indirectly by the earlier Ask regressions. **Untested:** the multi-horse, reference lookup and `as_of` paths have no automated test yet. |
| 8 | Clarification matching (bute bug) | **FIXED+TESTED** | Every message is always analysed in full; a matched answer no longer stops analysis. A deterministic guard runs before the AI match: a message about other horses can't answer this item unless it is a direct reply to it. Open questions are matched only within the same data set (replay batch or live). The match prompt requires the same horse and subject. An extracted item is dropped only if it *is* the answered record (same type and horse; for medication, the same product and no conflicting dose). A different medication is always kept. | `TestClarificationMatchingAI` (new medication + observation captured together; other-horse message doesn't answer) and the iteration-6 conversational suite: all pass |
| 8 | Rescheduling failure | **FIXED (AI-tested)** | Root cause: the AI treated "at 10" as an ambiguous AM/PM time and asked a clarification instead of rescheduling. New rule: a bare hour from 8 to 11 means morning and 1 to 6 means afternoon; it only asks when both readings are realistic (7 or 12). | See the AI pass rates in §4 |
| 9 | Background jobs / database validation | **OUTSTANDING (Phase 4)** | Not started; it needs your approval. Plan in §6. | — |
| 10 | Test isolation | **PARTLY FIXED** | Tests use only TEST_ horses that are never replay horses. Clarification matching is limited to the same data set. Orphaned test operations are removed after each run. The fictional day was re-replayed (batch 11c33423). **Outstanding:** tests and replay still share one preview database. A separate test database needs a second backend instance, which is part of the Phase 4 proposal. | — |
| 10 | Demo-data tests | **FIXED+TESTED** | The 3 tests that needed deleted demo data were rewritten with their own fixtures: duplicate and unknown-amount block, racing validation gate (plus the profile's next run), and the Yardman manual mark. | `TestRewrittenFromDemoData` |

## 3. End-to-end consistency (one activity across every screen)
Farrier work on Knockeen Lantern from the fictional replay day (2 Dec), operation `op_<proposal>_0`:

| Screen | What it shows |
|---|---|
| Chats | Siobhán: "Farrier has replaced Knockeen Lantern's front shoe" (Work, 09:31) |
| Dailies → Horse Services | Done · Knockeen Lantern · Farrier · "Time not stated · reported, not verified" |
| Horse profile → Latest | "Farrier · Wed 2 Dec · Done" (tap → same messages) |
| Accounts | Held for investigation · Knockeen Lantern · Farrier · "Needs an amount before approval" (Approve hidden). Charge detail shows the same message, "Staff-reported · not verified", "Yardman: not checked — not connected". |
| Ask | "Has Knockeen Lantern been shod?" → "Farrier — done, as reported by staff (not verified), 2026-12-02 · reported by Siobhán Byrne" |

All five read the same operation record and the same charge record (screenshots are in the package).

## 4. Test results
- Seven full-suite runs today (166 tests each: 141 run + 25 skipped):

| Run | When | Passed | Failed | Failures |
|---|---|---|---|---|
| 1 | after the Phase 3 changes | 140 | 0 | — |
| 2 | " | 139 | 1 | AI: medication item lost (iter5 `test_medication_not_auto`) |
| 3 | " (code reloaded mid-run) | 138 | 2 | AI: medication item lost; same root cause in `test_message_about_other_horse_does_not_answer` |
| 4 | after the first fix | 140 | 1 | AI: the fix created a duplicate attention item for a plain answer (iter6 `test_06`) |
| 5 | " | 139 | 2 | iter6 `test_06` (same); one AI result not back within 150 s under load ("no proposal") |
| 6 | after the final fix | 141 | 0 | — |
| 7 | " | 141 | 0 | — |

- Root cause of the run 2–5 failures: an open bute question for the same horse in the same group (posted by another test running in parallel) was matched as the "answer", and the new instruction was dropped. Final fix: medication is never dropped. It is only treated as the same record when it adds no new dose, frequency or duration. Otherwise it is kept, with the question "Is this a new instruction, or the same one as earlier?".
- **Deterministic tests: 0 failures in all 7 runs.**
- **AI-dependent tests (those that post chat messages and wait for the AI):** 0 failures in the last 2 runs. One timeout under load remains a latency risk until the Phase 4 queue (retries) is built.
- **Not yet done:** AI accuracy measured against independently labelled messages.
- **Deterministic tests and AI-dependent tests are counted separately.** AI-dependent tests are those that post a chat message and wait for the AI. Every failure of an AI-dependent test is treated as a product reliability issue.
- **Skipped tests:**
  - 9 because tasks are disabled (by design).
  - 15 written for the superseded confirmation-card design. Their replacement flows are covered by the iteration-4/5/6 silent-capture and conversational tests.
  - 1 still depends on deleted demo data (`iter3 test_seed_flagged`, superseded). Its replacement is the Accounts arithmetic and split-share checks.
- **Coverage still missing:**
  - invoice routing for ambiguous matches;
  - clarification routing by role;
  - starting and stopping a treatment and individual dose administrations through the ledger;
  - concurrent updates (two approvals racing);
  - Ask multi-horse / reference / `as_of`;
  - UI end-to-end (to be run by the testing agent).

## 5. Known issues and limitations
- **MOCKED:** Yardman (test adapter only; nothing is ever posted). Email mailbox ingestion (no provider connected).
- Not built yet:
  - Cross-group linking (Phase 5); only service completions match open requests across groups.
  - Choosing a cheaper or stronger AI model per message (tiering), with measured costs. Token counts are estimates.
  - Independently labelled accuracy measurement (no independent labels exist yet).
  - Scheduled backups (manual backup and a restore drill only).
  - The security checkpoint (real login, restricted access, isolated replay database).
- Background processing still runs inside the server process: a restart while a message is being analysed loses that analysis (it is visible as "processing" with no result). Phase 4.
- Database validation rules are not in place; validation happens in application code only. Phase 4.
- Push notifications to real phones are untested.
- The fictional data is small (one replay day), so the Accounts screenshots show one unknown-amount charge rather than a list of routine approvals.

## 6. Proposed plan for Phases 4 and 5 (in priority order; not started)
**Phase 4: reliability foundations**
1. **Persistent processing queue:** each incoming message and attachment is saved first, then a `processing_jobs` record is written with a fixed id (one per message and prompt version). A worker claims jobs with a lease, retries with backoff on timeouts, and survives restarts. Failed jobs appear on an admin screen. Using fixed operation and charge ids means re-processing can't create duplicates.
2. **Outbox write coordination:** the journal entry is written *before* the specialist write, so every interrupted write is recoverable. A recovery worker runs every few minutes, and the integrity report runs daily.
3. **Database validation:** schema rules (warn first, then enforce) on operations, charges, treatment instructions, administrations and invoice lines, plus unique keys (operation id, charge idempotency key).
4. **Test isolation:** a second backend instance pointing at its own test database for automated tests. Replay goes to its own isolated database as well (this is also needed for the security checkpoint).
5. **Missing test coverage** from §4, plus a concurrency test suite.

**Phase 5: intelligence**
6. **Clarification matching v2:** replies and quoted messages linked to their records, a confidence threshold on matches, and every match explained in the item history.
7. **Cross-group intelligence:** completions and corrections reported in another group are linked by horse, subject, time window and the author's role, with ambiguous links sent for review. No information from later messages is used when replaying earlier ones.
8. **AI model tiers and cost measurement:** a free filter step, an economical tier and an advanced tier (medication, finance, corrections, ambiguity). Real token costs recorded per tier. Measured against an independently labelled sample (about 200 messages) before any model is chosen permanently.
9. **Permission review** of documents and of what information the AI is given.

**Ways to save credits:**
- Phases 4.1 + 4.2 share the same worker, so build them together.
- Phase 4.4 (separate databases) and the security checkpoint's isolated replay environment use the same mechanism, so build them once.
- Prepare the labelled benchmark sample (Phase 5.8) alongside the first real one-day replay, after the checkpoint, instead of creating synthetic labels.
- Run the full AI test suite once per phase rather than after every change, with deterministic tests run on every change.
