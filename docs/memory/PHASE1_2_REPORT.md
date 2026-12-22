# YardApp: Phase 1 + 2 implementation report (2026-12-04)

Status labels used here:
- **IMPLEMENTED+TESTED**: built, with an automated test that passes.
- **IMPLEMENTED (untested)**: built, but no automated test yet.
- **PLANNED**: not built.

All work was done in the preview environment with fictional/synthetic data only. **No real historical data has been imported.** Preview auto-login is unchanged. Formal task management is still disabled: `/api/tasks` returns 404 and there is no navigation item.

## 1. What changed
| Area | Change | Status |
|---|---|---|
| Operations ledger | New `operations` collection and `backend/ledger.py`. One record per real-world event, with a stable id (`op_<proposal>_<item>` for chat-derived records, `op_<collection>_<id>` otherwise). It holds per-horse outcomes (`horse_outcomes`), an aggregate state (`mixed` when horses differ), evidence (messages, invoice lines), links to the specialist records, and an append-only history. | IMPLEMENTED+TESTED |
| Write-side consistency | Every writer calls `ledger.sync` after its own write, so current status lives in one place. This covers activities (create, reschedule, cancel, complete, verify), service requests (create, complete, cancel), observations, measurements, treatment instructions (create, activate, stop) and administrations (linked to their course's operation). | IMPLEMENTED+TESTED (activities, services); IMPLEMENTED (untested) for activate/stop/administration links |
| Charges | Charges carry `op_id` and `ready`. A charge only becomes approvable once it is linked to its operation, so an interrupted write leaves it unapprovable. One operation can have several charge lines; duplicates are judged on service + horse + date + owner (`dup_check`), not one-per-operation. | IMPLEMENTED+TESTED |
| Corrections | `POST /api/operations/{id}/correct`. The previous values are kept in history. Open charges follow the correction; approved or transferred charges move to "queried" with `changed_after_approval`. | IMPLEMENTED+TESTED |
| Merge | `POST /api/operations/merge`. Evidence, history, links and horse outcomes are combined, specialist records are re-pointed, and duplicate charges are held (`duplicate_after_merge`, not approvable), never deleted. | IMPLEMENTED+TESTED |
| Timestamps | Kept separately: occurrence (`occurred_at` / `occurred_date` / `occurred_precision`: time, date, reported or unknown), reporting time (message time) and processing time. "Yesterday" is recorded as a date, with no invented time. A completion with no stated time has precision `reported`. | IMPLEMENTED; "yesterday" test passed in 2 of 3 full runs (AI-dependent) |
| Historical date bug (B1) | Root cause fixed: events and history now use the source message time, and as-of status reads the source time. The fictional replay day was cleared and re-replayed: **both historical-date tests pass.** | IMPLEMENTED+TESTED |
| Ask YardApp (Phase 2) | Rewritten on the ledger. The AI only interprets the question; answers come from the operations, treatments and administrations, and charges records. Status wording: observed / asked for / planned, not confirmed / rescheduled / cancelled / done, reported by staff (not verified) / done and verified / confirmed NOT done / planned but nobody reported it. No record → "doesn't mean it didn't happen". Evidence is returned separately. The farrier question is fixed. | IMPLEMENTED+TESTED (core questions); the full question list was tested manually once (see §5) |
| Yardman manual mark | `POST /api/accounts/candidates/{id}/already-in-yardman` (accounts.manage). Records who, when and the reference, labelled `manually_reported_not_reconciled`. Blocks approval and transfer. | IMPLEMENTED+TESTED (backend only, no UI yet) |
| Invoice matching | Candidate scoring now uses date distance, amount, supplier and whether the charge is already matched. Only a clear winner is matched; several plausible matches go to the office (`ambiguous_match`, `review: office`). Overhead and credit lines are never matched. Matched lines attach to the charge and the operation as evidence. Matching never creates a charge. | IMPLEMENTED (untested in this phase; earlier invoice tests still pass) |
| Clarification routing | Configurable (`config.clarification_routing`): medication → `treat.authorise` or vet; general → the author, barn manager or admin. Henry (trainer) receives general questions only when he is the author or the routing names him. Charges never appear in Needs Attention. | IMPLEMENTED (untested) |
| AI architecture | `llm_json(..., tier=)`: the model for each tier comes from config `ai_models` (**default = the current model for every tier until benchmarked**). Results are cached by content hash (`ai_cache`). Estimated input and output tokens are logged per call (`ai_usage`). Short replies ("yes", "no") are only skipped when nothing is open in the channel; skipped messages are marked `ai_skipped`, so they can be reprocessed. | IMPLEMENTED (untested); tier escalation logic is PLANNED (Phase 4/5) |
| Dailies data | `GET /api/dailies2` builds the five operational groups and the Accounts summary (today / previous outstanding / known value / unknown count / Yardman not connected) from the ledger. **The screens still use the old Dailies data** until the Phase 3 design is approved. | IMPLEMENTED+TESTED |
| Integrity | `GET /api/admin/integrity` (admin) reports state mismatches, missing records and charges that aren't ready. It never auto-fixes. | IMPLEMENTED+TESTED |
| Migration | `scripts/migrate_ledger.py` is idempotent and can be undone (`--undo --yes --confirm-db`). Result: plans 3, service_requests 3, observations 1, treatment_instructions 1, charges linked 1; integrity OK. A backup was taken before it ran. | DONE |
| Replay | Staff roles now come only from the approved roster file (no longer inferred from names). Cleanup also removes the batch's operations. Re-replay done. | DONE |
| Security | Local audit package deleted; managers' attention and proposals limited to their own groups. | DONE |

## 2. Old vs new Dailies (fictional replay day, 2 Dec)
| Area | Old Dailies (rows) | New ledger (operations) | Why they differ |
|---|---|---|---|
| Farriery | 2 (request row + completion row) | 1 (planned → reported completed) | Old showed the same job twice |
| Clipping | 2 (one per horse) | 1 (Copper Tide + Minella Mist, per-horse outcomes) | One request covering two horses |
| Vet | 1 | 1 | — |
| Exercise | 2 | 2 | — |
| Observations (lost shoe) | 1 | 1 (observed, no charge) | — |
| Accounts | 1 to check, amount unknown | 1 today, 1 with unknown amount, known €0.00, Yardman not connected | Same charge record |

## 3. Example: one operation shown consistently (automated test `test_phase1_ledger.py`)
1. A farrier request, then its completion, produce **one** operation (history: planned → reported completed) and one charge linked by `op_id`.
2. `/api/dailies2` lists that same operation under Services, as staff-reported.
3. `/api/operations` (the horse view) shows the same state.
4. Ask "Has Ardmore Flyer been shod?" answers "done, as reported by staff (not verified)", with evidence pointing at the same operation.
5. A correction updates the operation (old title kept in history) and the open charge description. After approval, a correction moves the charge to "queried".
6. Merging a second visit holds its charge as a duplicate (approval blocked).
7. An office "already in Yardman" mark blocks approval.
8. Yard staff can't see operations for horses outside their barn, and confidential operations are hidden.

## 4. Automated test results (full suite, 3 runs after the changes)
| Run | Passed | Failed | Skipped |
|---|---|---|---|
| 1 (before test fixes) | 109 | 10 | 27 |
| 2 | 118 | 1 | 27 |
| 3 (final) | 116 | 3 | 27 |

- **Deterministic (non-AI) tests:** all pass in runs 2 and 3.
- **The run-3 failures are all AI interpretation or timing:**
  1. Reschedule follow-up: the AI asked "Is that 10am Monday?" instead of rescheduling. This unnecessary clarification also happened in the Phase 0 run, so it is 2 failures in about 5 runs.
  2. Medication-not-auto: the AI matched the new bute instruction as an *answer* to an earlier open Ardmore Flyer bute question in the same group, so no new item was created. This is a real weakness of same-group answer matching.
  3. Lost-shoe test: no AI result within 150 s (latency under parallel load).
- **27 skipped:** 9 because tasks are disabled by design; 15 written for the superseded confirm-card design; 3 that needed the deleted demo data (race entries, 3 chat charges, already-in-Yardman). These 3 still need rewriting with their own fixtures.
- **Data contamination found and fixed:** the iteration-6 test used the replay horse name "Copper Tide" and answered the replay's open bute question. The test now uses fixture horses, and the replay day was re-replayed. Lesson: tests and replay share one preview database; Phase 7 moves replay to its own database.

## 5. AI interpretation accuracy
No independently reviewed labels exist yet, so **accuracy has not been measured**. The synthetic sample labels were written by the developer and are not independent. Observed AI variability in this phase:
- 1 unnecessary clarification (above).
- 1 over-eager answer match (above).
- "Yesterday" handling was correct in the runs where it completed.

## 6. Outstanding / limitations
- Phase 3 screens are not implemented. The old Dailies and horse page are still in use. Design proposal v3 is awaiting approval.
- **Cross-group linking (Phase 5) is not built**, except that service completions already find an open request for the same horse in any group. Activity follow-ups are still same-group or same-author.
- **Tier escalation, benchmarking and measured costs are not done:** token counts are estimates (characters ÷ 4), and real billing figures aren't available from the AI library.
- **Background processing is still in-process (Phase 4).** A restart mid-message still loses that message's AI analysis; the outbox/retry worker is not built. Write ordering plus the `ready` flag protect charges, and the integrity report flags partial writes.
- **No database validation rules yet;** documents are validated in code only. This was deferred to Phase 4 to avoid rejecting legacy documents.
- **Yardman:** mock adapter only. The manual mark has no UI. CSV reconciliation awaits the real export format.
- Invoice routing, clarification routing, treatment activate/stop ledger sync and the administration links have no automated tests yet.
- **Security checkpoint not started:** no real login for the real-data environment, no scheduled backups (manual backup and drill only), and no isolated replay database.

## 7. Differences from the approved plan
- Combined Phase 1 + 2 as approved.
- Duplicate charges are prevented by occurrence (service + horse + date + owner), with several charge lines allowed per operation, as you required, instead of my earlier one-per-operation-and-owner rule.
- Ledger reads feed only the new `/api/dailies2` and Ask. The visible screens switch over in Phase 3.
- Database validation rules and the processing job queue were moved to Phase 4.

## 8. Checkpoints
- Database backups taken before and after migration (`/app/backups`, plus object-storage copies). Restore drill passed in Phase 0.
- Code checkpoints are on the platform (rollback available).
