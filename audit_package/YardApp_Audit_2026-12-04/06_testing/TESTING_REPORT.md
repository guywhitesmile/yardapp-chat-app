# Testing report

## 1. Latest complete automated test run
- **Run:** 2026-12-04, `cd backend && python -m pytest tests -q -rA` against the preview backend and database, with **live Claude calls**. Raw log: `full_suite_2026-12-04.log`.
- **Result: 102 passed, 2 failed, 27 skipped (105 s).**

| Test file | Passed | Failed | Notes |
|---|---|---|---|
| test_yardapp_core.py | 23 | 0 | auth/roles, chat, treatments, services, accounts, incidents |
| test_yardapp_bugs.py | 3 | 0 | regression tests for iteration_1 defects |
| test_yardapp_iter2_fixes.py | 13 | 0 | |
| test_yardapp_iter3_chat_charges.py | 3 | 0 | preview auto-login, role switch, chat → charges |
| test_yardapp_iter4_v1_no_tasks.py | 25 | 0 | tasks disabled; V1 types |
| test_yardapp_iter5_silent_capture.py | 12 | 0 | silent capture, tiers, verify |
| test_iter6_needs_attention_conversational.py | 6 | 0 | conversational clarification, group-chat answers |
| test_replay_case_6bd0a7d9.py | 17 | **2** | replay-day correctness |

**Failures (open defects):**
1. `TestHistoricalDailies::test_today_has_no_replayed_rows`: today's Dailies shows clipping and farrier requests from the replayed 2 Dec messages. Cause: service-request events created during replay were stamped with the processing time, not the message time. A code fix on 2026-12-04 stamps new events with the message time, but the records already in preview keep the wrong date. A replay re-run or data correction has not been done.
2. `TestAsOfUnit::test_history_uses_source_time`: viewing 2 Dec, an activity cancelled later shows "cancelled" instead of "planned", because its history entry is timed at processing time, not source time. The cause is the same as failure 1.

**Skipped (27):** 9 because formal tasks are disabled; 15 superseded by the V1 silent-capture design (the old confirm-card and chat-charge expectations); 3 because they depended on the demo seed data deleted on 2026-12-04 (race entries, three potential charges, an already-in-Yardman charge). **Those 3 behaviours currently have no automated coverage.**

**Limits of the suite:**
- Tests run against the shared preview DB; they create `TEST_`-prefixed records and clean up after themselves.
- AI-dependent tests are non-deterministic: the same test can pass or fail on reruns (see iteration_6).
- There is no automated frontend test suite in the repo. UI checks were done by the testing agent (Playwright) in each iteration; see `automated_test_reports/iteration_*.json`.
- No load, offline, real-device, push-delivery or production tests have ever been run.

## 2. Testing-agent history (`automated_test_reports/`)
| Iteration | Scope | Outcome |
|---|---|---|
| 1 | first full build, 8 roles, 390/1280px | core 27/27; 4 confirmed defects, later fixed |
| 2 | fixes + regression | 47/51, then fixed |
| 3 | preview auto-login, view-as, chat → charges | passed after fixes |
| 4 | tasks disabled (V1) | 33/33 new; 46 existing passed |
| 5 | silent capture | 12/12 new; 69 passed / 25 skipped regression |
| 6 | conversational Needs Attention | 6 tests; 1 critical (duplicate attention item after a group-chat answer, 2 of 3 runs) plus 2 minor issues, fixed afterwards; **post-fix verification was a single passing run of the 6 tests** |

## 3. Known bugs and unresolved issues (current)
| # | Severity | Issue |
|---|---|---|
| B1 | High | Historical replay dates: service-request events and activity history were stamped at processing time in already-replayed data, which leaks old items into today's Dailies and gives wrong as-of status (2 failing tests) |
| B2 | High | Ask YardApp ignores service-request completions: "Has Knockeen Lantern been shod?" → "Nothing recorded" although the farrier completion is stored (screenshot m_12) |
| B3 | Medium | Horse timeline: the original "requested · planned" event is never updated after completion; staff-reported events are labelled "confirmed" |
| B4 | Medium | Cross-group linking is absent: a completion or reschedule posted in another group is not linked to the original (unless the same author wrote both) |
| B5 | Medium | A clarified medication instruction reaches Treatments as a draft that cannot be activated: `times_local` and `prescriber` are never asked for in Needs Attention, and Treatments shows those raw field names |
| B6 | Medium | Group-chat auto-resolution relies on one LLM judgement (MATCH_SYS); a wrong match would fill another item's fields. Only same-type + same-horse duplicates are suppressed |
| B7 | Medium | Replay-discovered horses are matchable before review; AI-merged aliases become exact aliases |
| B8 | Low | Dailies Accounts counters disagree with the Accounts page (known €0.00 / 0 unknown vs 1 unknown) |
| B9 | Low | Native date inputs in US format; desktop layout is the mobile column |
| B10 | Low | You page still says "Demonstration environment — all … fictional" |
| B11 | Low | Hard-coded Barn A–D chips with no barns in the database |
| B12 | Low | `match_open_questions` is annotated as returning `bool` but returns a tuple (cosmetic code defect) |
| B13 | Low | Search is substring-only |
| B14 | Info | `financial_evidence` notes are extracted but not used anywhere |

## 4. Historical replay: methodology and results
**Method** (`scripts/whatsapp_replay.py`, runbook in `01_source/memory/REPLAY_RUNBOOK.md`):
1. Input is WhatsApp "Export chat (without media)" `.txt` files mapped to the 7 groups (`--map`), and one calendar day (`--day`).
2. Horse discovery: the LLM lists horse names from that day's text; each is created as a register entry with `needs_review=True`.
3. Stand-in users are created per WhatsApp sender with assigned roles (`--roles`).
4. Messages are inserted chronologically across all groups, keeping their original timestamps, with a `replay_batch` tag. Each one is processed by the **same** `process_message` pipeline as live chat. Notifications are off; no external calls except the LLM.
5. Output: JSON, a review CSV (one row per message for the human reviewer to fill with expected types, horses, links, charges and clarification), and a Markdown narrative with each item's `why`.
6. Scoring (`--score report.json --reviewed filled.csv`) compares against the reviewer's expectations: correct, incorrect interpretation, missed, incorrect completion, unnecessary clarification, missed or incorrect charge, incorrect horse, incorrect link.
7. Cleanup: `--cleanup <batch>` removes that batch only.

**Results so far (synthetic only, no real WhatsApp exports supplied yet):**
| Run | Input | Outcome |
|---|---|---|
| 2026-12-04 10:03 (batch cleaned) | `replay_samples/work_sample.txt`, 15 msgs, 1 group | 14 items; 10 auto, 4 clarification; precision 0.857, recall 0.857; 1 incorrect completion assumption; 2 missed |
| 2026-12-04 10:08 (batch cleaned) | same | 13 items; precision 0.923, recall 0.857; 1 incorrect completion assumption |
| 2026-12-02 day, batch 6bd0a7d9 (**live in preview**) | 11 msgs, Work group | 4 horses discovered; per-message narrative in `replay/replay_2026-12-02_6bd0a7d9.md`; not scored |

**Caveats that matter:**
- The sample conversation **and** the expected labels (`replay_samples/work_sample_labels.json`) were written by the build agent, so the metrics above are **not independent**. One label is itself inconsistent with the current rules: message 5 ("lost a front shoe") is labelled "planned", whereas the app now, correctly, records it as an observation.
- Only one group and no media have ever been replayed. Multi-group ordering, cross-group links, voice notes and photos are **untested in replay**.
- The two 10:0x runs used a different horse register (demo data, before the reset), which explains "Knockeen Lantern isn't on the list" in those runs.

## 5. Examples of incorrect or questionable AI interpretations (observed)
1. **Ask (2026-12-04):** "Has Knockeen Lantern been shod?" → "Nothing recorded…" **Wrong**: a farrier completion exists (B2). This is a query-routing gap, not an LLM error.
2. **Replay 10:03, message 12** "Vet is out of the country tomorrow, forget the vet for Copper Tide" → **two** `instruction_cancel` items, both auto-captured. Probable over-cancellation (the "two easy days" plan may also have been cancelled). The batch was cleaned, so this cannot be re-inspected. The 10:08 run produced one cancel: the behaviour is non-deterministic.
3. **Replay 10:03 / 10:08:** each run had one "incorrect completion assumption" according to the scorer (see run JSON).
4. **Replay day 6bd0a7d9:** the farrier completion's summary says "…replaced the front shoe lost at second lot (per the earlier thread)…". The model inferred a link from context and wrote it into the record text shown on the horse timeline. The inference was plausible here, but it is model inference presented as record text.
5. **iteration_6:** a group-chat answer ("Copper Tide bute starts tomorrow morning, oral") was also extracted as a **new** incomplete medication instruction in 2 of 3 runs, creating a phantom duplicate. This is mitigated now, but stability is unproven.
6. **iteration_6:** "Still need" omitted the route question when the AI's own questions did not mention it (fixed by the keyword cross-check).
7. **iteration_4:** the AI's clarification questions used the word "task" in V1 (fixed in the prompt).
8. **2026-12-04 screenshot m_06:** for "TEST_ Minella Mist to have bute for 5 days", the AI asked "Is this a real instruction?". That is sensible for the odd prefix, but it shows that free-form AI questions reach users.
9. **iteration_5:** "Physio did Copper Tide's back this afternoon", sent in the morning, was flagged for clarification. That is correct behaviour, but outcomes depend on message time.

## 6. Security and permissions testing
**Tested (automated or testing agent):**
- Role permissions on the server for 8 roles (iteration_1): staff get 403 on accounts; admin has no rates or incidents; treatments activation is limited to authorised roles; accounts decisions are limited to trainer/accounts.
- Incident confidentiality (404 for others), `test_incident_confidential`.
- Preview role switch is rejected for bearer-token users (`test_preview_role_404_for_bearer`).
- Ask refuses accounts questions for unauthorised roles.
- Tasks API returns 404 while disabled.
- Medication verification rights (iteration_5/6).
- Replay case: yard_staff with no barns (`test_replay_case`).

**Not tested / known exposure:**
1. **Preview auto-login:** any unauthenticated request to the preview URL acts as the owner (Trainer view, can switch to any role including admin). Anyone with the link has full access. This is guarded only by the Clerk key prefix `pk_test_`; the production behaviour has never been verified by a deployment.
2. **LLM data minimisation:** every extraction prompt contains the full horse register and all staff names, whatever the author's scope.
3. **Cross-channel visibility:** `/api/attention` and `/api/proposals` for managers (`tasks.manage_all`) do not check channel membership. A manager could see source text from groups they are not a member of. Not tested.
4. **Knockeen Accidents** is `restricted`, not `confidential`, so its messages are sent to the AI and can surface in Needs Attention.
5. `CORS_ORIGINS="*"` with credentials allowed in preview.
6. No rate limiting; no MFA; malware scanning limited to type and magic-byte checks.
7. `scripts/reset_operational.py` hard-deletes operational collections with only a `--yes` flag. There is **no environment guard**: run against a production `MONGO_URL`, it would wipe production data.
8. Background AI processing runs as in-process `asyncio` tasks: a restart mid-processing loses that message's analysis silently (no retry queue).
9. There is no automated test for restricted-horse leakage through AI extraction or Ask by a barn-scoped user with assigned barns (preview has no barns).
10. No penetration test, dependency vulnerability scan or secrets scan has been run (beyond the manual check done to prepare this package).
11. Found while preparing this package: the repository contains `scripts/.t`, a stored Clerk session token (JWT) left by the demo-token helper for a synthetic demo user. It was **excluded from this package** but is still in the app repository.
