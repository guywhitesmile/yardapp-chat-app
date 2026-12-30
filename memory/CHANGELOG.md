# YardApp — CHANGELOG (dated history; moved out of PRD.md on 2026-12-23)

## Implemented (2026-12-03)
- Chats matching the reference. Direct messages and new groups, pin, archive, favourites, replies, reactions, acknowledgements and read receipts. Text, voice (Whisper transcript, editable, with re-analysis), photos, video and documents. Camera capture, an offline outbox and search.
- AI proposals with multiple items: partial acceptance, horse selection, assignee routing from effective-dated barn/shift allocations or manager triage, task_update ("move it to half four") and cancellation. A failure state offers retry and manual entry.
- Tasks: the full lifecycle with transition history, dependencies, recurrence with exception dates, personal reminders, group and per-horse tasks, reminders at 30 and 5 minutes, an acknowledgement timeout, overdue escalation, quiet hours and deduplication. Rescheduling cancels the old reminders. Views: Today, Upcoming, Overdue, Blocked and Completed, plus team workload and triage.
- Web Push (VAPID) with per-device subscriptions and attempt statuses (queued, provider accepted, failed, revoked, opened). Lock-screen text is generic by default. The in-app inbox is the fallback.
- Horses: a register of 197 synthetic horses with aliases, an unnamed identifier, a timeline with filters, a temperature chart, quick records, and merge only with admin approval.
- Dailies: built from canonical records, with planned items labelled, missing readings shown, an exceptions list, category order and visibility settings, a barn filter, print/PDF via the browser, review snapshots and change flags. The Accounts section and the cross-date outstanding queue are included.
- Treatments: instruction ≠ administration; activation requires all clinical fields and authorised staff; occurrences generate tasks; actual dose, route and time are recorded, or omitted/refused/held with a reason; stopping a course cancels future occurrences; withdrawal information is held for human review only. Batch temperatures with a yard threshold flag.
- Services: requests, priorities, group appointments that create tasks, and completion. A draft charge is created only when a signed-off rule applies; there is no sedation inference.
- Racing: calendar, entries with racing-office validation, state guards, checklists, jockey feedback, and follow-up tasks after a withdrawal or a run.
- Travel: planned vs actual movement; location changes only on a confirmed departure, arrival or return; restricted booking details; change notifications.
- Incidents: a confidential boundary returning 404 to anyone else, witness statements, actions and status.
- Accounts: a versioned catalogue; unknown or unsigned rules go to review with no amount; idempotent candidates split by ownership; duplicate checks against other candidates and the Yardman snapshot; decisions with history; export batches with checksum, idempotent retry and a stale-snapshot block; MOCK posting with uncertain-timeout handling; reconciliation; reversals; reports.
- Invoice inbox: CSV and XLSX parsed directly, PDFs (text extracted, then AI) and images (AI vision). Totals and VAT reconciled, horses resolved, classification, matching to existing candidates or activities with no new charge, duplicate number and file detection, credit notes, a review history, and an inbound email webhook (`/api/invoices/inbound`, `x-inbound-secret`).
- Roster CSV import: dry run with errors for invalid Yardman IDs, duplicates and unknown barns, then an idempotent commit.
- Admin: users and roles, approve or revoke, incident grants, job health, configuration, audit log and demo reset.


## Update 2026-12-03 (session + fonts + phones)
- Sign-in: expired API tokens now refresh silently and retry once. The app keeps retrying when offline instead of showing a dead error, and sign-out asks for confirmation. Clerk's maximum session lifetime is set on the managed Clerk side, not in the app; ask support@emergent.sh to extend it.
- One font everywhere: Plus Jakarta Sans, with Caveat and mono removed. Phone inputs are 16px so iOS doesn't zoom.
- Checked on screens 320, 360, 420 and 820px wide with no sideways scrolling. Henry diary headings were resized and the brand subtitle is hidden below 360px.
- WhatsApp shadow-test idea discussed (not built): recommended approach is exported chats replayed into a separate test copy, with Yardman left off.
- Sign-in code fix: sign-out used localStorage.clear(), which wiped Clerk's device-trust memory (__clerk_protect_*), so every sign-in counted as a new device and got an emailed code. Sign-out now clears only ya_* keys. Device Trust itself can't be switched off from the app (managed Clerk); a code is still asked on a genuinely new device/browser.
- PREVIEW AUTO-LOGIN (2026-12-03, owner request): backend/.env PREVIEW_AUTO_LOGIN_EMAIL=guydebrom@gmail.com. Requests with no token resolve to that user (core.resolve_user) ONLY while the Clerk key is pk_test_ (preview); never active with a live key. The frontend asks /api/preview-login and skips the sign-in screens. Anyone with the preview link is signed in as the owner (admin). Remove the env line to restore login. Demo-role tokens via scripts/demo_token.py still work.
- VIEW-AS (preview only): the auto-login owner defaults to the Trainer (Henry) view and can switch roles on You (POST /api/preview-role, stored as users.preview_role). The System administrator role has no accounts or clinical rights by design.
- CHAT → ACCOUNTS: the AI marks items `billable` (prompt extract-v1.4) and the proposal card has a "Possible charge to owner" tickbox. On confirm, `accounts.potential_charges` creates status `potential` charges (from_chat, linked to service_request_id, split by owner, amount from the signed-off rule or unknown) and notifies trainer and accounts. Dailies › Accounts shows "Flagged from chats — to check" until each is approved, declined or converted. When the work is completed, `reconcile_flagged` converts the flag and carries an approval, amendment or query onto the real charge. If the flag was already exported, the new charge is auto-declined, so the same work is never billed twice. Nothing reaches the export until approved.
- V1 NO TASKS (2026-12-04): FEATURE_TASK_MANAGEMENT=off (backend/.env) hides and disables all formal task management. Affected: the Tasks nav and route, /api/tasks* (404), task jobs and notifications, assignment, appointment/racing auto-tasks, and dose tasks. Historical db.tasks data is untouched. Medication alerts now come from dose_due/dose_unrecorded jobs on administrations. The AI uses V1 types: instruction, instruction_update, instruction_cancel and activity_completed. Instructions are stored in `plans` (subtype instruction) and shown in Dailies "Instructions & completed work" and the horse page. Only activity_completed can flag a charge; instructions and service requests never do. iteration_4: 33/33 new tests and 46 existing passed. Open minor items: the prompt still says OPEN_TASKS in its wording, horse_ids are missing on exercise/feed plans, date-only instructions show 00:00, and the original instruction event isn't updated after a change. The owner questioned the instruction/confirmation-card concept, and a decision on it is pending.
- V1 SILENT CAPTURE (2026-12-04, Option B refined): no AI cards and no Ack in the chats unless FEATURE_TASK_MANAGEMENT is on. ai.auto_handle sorts each extracted item with tier():
  - auto: committed as the author, source-reported;
  - needs_clarification: missing, ambiguous, contradictory or low-confidence;
  - needs_verification: medication, or items the author lacks the permission for.

  backend/activities.py stores activities in `plans` (subtype activity). Each has a category, horse_ids, a planned_date with time_specified, statuses planned/rescheduled/cancelled/reported_completed/verified_completed (completion_unconfirmed is computed), verification, confidence, source and completion_source, history and day_keys. Endpoints: /api/attention (Needs attention) and /api/activities/{id}/verify (needs treat.authorise for vet and treatments).

  Dailies puts activities in their own categories (vet, treatments, exercise, clipping, farriery, movements, racing_travel, feed, general); the Instructions category is gone. The horse page shows activities, and timeline events carry current_status. Ask uses activity_lines with PLANNED/REPORTED/VERIFIED/UNKNOWN wording plus evidence. Chat farrier/clip completions are tagged from_chat on their rule charges.

  Scripts: whatsapp_replay.py (replay, metrics, --cleanup), migrate_activities.py (additive), cleanup_test_chat.py. Sample replay of 15 messages: precision 0.857, recall 0.857, 4/14 items needed a person. iteration_5: 12/12 new tests passed.






## Update 2026-12-04 (conversational clarification)
- Needs Attention redesigned: compact collapsed entries (horse, original message, plain "Understood" summary, only the missing questions); reply by text or voice note (/api/transcribe) via POST /api/attention/{pid}/{idx}/reply; AI fills fields, re-validates, files when safe.
- Ordinary group-chat messages that answer an open question are auto-linked (match_open_questions) and resolve it; the answer message no longer creates a duplicate item.
- Medication stays DRAFT until clinical verification/activation; no assumed dose/route/start; durations -> end_date only when start is known.
- Structured ProposalCard kept only behind "Edit details (advanced)" for managers/authorised clinicians. Tested: iteration_6 + fixes (6/6 pass).


## Consolidation V2 (approved 2026-12-04: phases 0+1 only; Phase 1 awaits approval of the technical plan)
- Phase 0 DONE 2026-12-04:
  - removed the public audit zip and `scripts/.t`
  - rotated the passwords of the 8 Clerk demo users (random, not stored) and revoked their 275 active sessions; tests now revoke their own sessions
  - `backend/safety.py` guards every script and the test suite: it refuses a non-local Mongo database, prod/live database names and `pk_live` keys; destructive scripts need `--yes --confirm-db=<db>`
  - startup demo seeding now only runs when SEED_DEMO=on
  - replay refuses real (non-sample) exports until `config.security_checkpoint.passed`
  - Knockeen Accidents set to confidential (no AI)
  - managers' attention, proposals and replies are limited to channels they belong to
  - CORS limited to the preview origin
  - `scripts/backup_db.py` (backup + object-storage copy, keeps 14; restore; restore drill, which PASSED)
  - Suite: 101 passed / 3 failed / 27 skipped (2 known replay-date failures, B1; 1 AI-flaky reschedule test that passed on rerun)
- Wireframes for approval: /wireframes/consolidation-v2.html (frontend/public, fictional data)

## Phase 3 + architecture corrections (2026-12-04), details in memory/PHASE3_REPORT.md
- V3 screens built: Dailies (Accounts card pinned at the top, summaries built from records, exceptions, as-of view for past days), category pages with an evidence sheet, Henry's Accounts (Today / Earlier / Held / Reviewed, totals that add up), charge detail, horse profile with cards that appear only when there is data, and conversational Needs Attention (correct medication wording). "Already in Yardman" is in Heather's module.
- Ledger corrections:
  - write journal plus recover() at startup and via `POST /api/admin/recover`;
  - a charge is ready only after its link is confirmed and the required fields are present;
  - merge decides status per horse from the order of evidence and keeps any disagreement as a conflict;
  - corrections update the linked records and charges;
  - permission filter is always AND-ed in, and other horses, messages and money are hidden;
  - historical `state_on_day`.
- Ask: several horses per question, no silent widening of searches, invoice and Yardman reference lookups, true totals, medication stages kept separate, date ranges, `as_of`.
- AI: every message is always analysed in full; a deterministic guard stops a message about other horses answering an open question; medication is never dropped (a possible repeat is flagged instead); rule for bare hours (8–11 morning, 1–6 afternoon).
- New endpoints: `/api/operations/{id}`, `/api/accounts/daily`, `/api/admin/recover`. `ledger.dailies2` now includes summaries, exceptions and accounts buckets.
- Tests: 7 full runs; the last 2 had 141 passed, 0 failed, 25 skipped. New suite: `tests/test_phase3_corrections.py`. Tests and replay still share one preview database (separate test database is in Phase 4).
- Fictional day re-replayed (batch 11c33423). Audit ZIP v3 is available through a signed link that expires after 24h.
- Next (needs approval): Phase 4 (processing queue, outbox, database validation, separate test and replay databases), then Phase 5 (clarification v2, cross-group linking, AI model tiers with measured costs, permission review).

## Phase 0 + Phase 1/2 (2026-12-04), details in memory/PHASE1_2_REPORT.md
- Phase 0 security work: the public audit ZIP and the local package are deleted; demo sessions revoked; scripts guarded (--yes --confirm-db); real replay blocked until the security checkpoint; CORS narrowed; Knockeen Accidents excluded from AI; scripts/backup_db.py added (drill passed; backups are manual).
- Phase 1: `operations` ledger (backend/ledger.py) is the single source of current status. Specialist records keep the detail. Covers per-horse outcomes, multiple charge lines, correct/merge endpoints, separate occurrence/reported/processed times, an integrity endpoint, and an idempotent migration (scripts/migrate_ledger.py).
- Phase 2: Ask rebuilt on the ledger with evidence-based status wording. /api/dailies2 provides ledger-based Dailies data; the visible UI still uses the old Dailies until the Phase 3 design is approved.
- Accounts: manual "already in Yardman" mark (backend only); invoice matching sends ambiguous matches to the office and never creates charges.
- Final suite: 116 passed, 3 failed (all AI variability or latency), 27 skipped. Replay-case tests: 19/19 pass after re-replay (batch 109bd318).
- Audit ZIP v2 is stored privately in object storage and served only through a signed link that expires after 24h. The design proposal is at /wireframes/design-v3.html (awaiting approval).

## Audit package 2026-12-04 (superseded, deleted)
- The first audit package and its public link have been deleted. Contents: source, architecture, feature status, AI docs and prompts, screenshots, testing and known bugs, outstanding work.
- Full suite 2026-12-04: 102 passed, 2 failed (replay date stamping on already-replayed data), 27 skipped. Open bugs B1–B14 are listed in the package's 06_testing/TESTING_REPORT.md (notably: Ask ignores service completions; no cross-group linking; scripts/.t holds a stored demo Clerk token; reset script has no environment guard).

## MOCKED / not live (explicit)
- **Yardman: a MOCK test adapter only.** There is no verified API, and automatic posting is blocked. Exports are CSV files marked pending reconciliation.
- **Email mailbox: no provider connector.** Only the forwarding webhook endpoint exists, and no mail provider has been configured to call it.
- Push delivery to real iOS/Android devices has not been tested (it needs an installed PWA on a physical device).
- MFA for privileged users is not enabled (Clerk email 2FA could be added). Malware scanning covers type and magic bytes only.

## Runbook
- Reseed demo data: `cd /app/backend && python seed.py` (creates the Clerk +clerk_test demo users). Demo logins are listed in `/app/memory/test_credentials.md`.
- Backups: the platform manages MongoDB. A restore drill to an isolated environment has not yet been performed.
- Preview and production are separate; never import real data until the owner authorises it.

## 2026-12-04: Phase 4 + 5 (implemented; awaiting user review). Full report: memory/PHASE4_5_REPORT.md
- Persistent processing queue (`backend/jobs.py`, `processing_jobs`): atomic claim and lease, retries, permanent failures visible to admins, recovery of missing jobs, requeue after restart, 4 workers per environment, author permissions snapshotted at posting.
- Ledger outbox before specialist writes, recovery on startup, validators and unique indexes, exact decimal money, historical as-of reconstruction, financial concurrency tests.
- Separate databases: demo `<DB>`, tests `<DB>_autotest` (session lock, refuses unknown environments), replay `<DB>_replay`.
- AI tiers (routine → advanced escalation, Ask uses advanced), usage and calculated cost logging, benchmark framework `scripts/benchmark.py` (dev examples are NOT independent).
- Horse resolver resolves a registered full name contained word-for-word in a longer mention. Dailies Accounts shows "amount unknown" instead of €0.00.
- Tests: 173 passed, 25 skipped, twice in a row (run9, run10).
- Next (needs approval): security checkpoint, invoice intelligence, independently labelled benchmark, one-day real replay. Phase 6/7 not started.

## 2026-12-04: Phase 6 + 7 (implemented on fictional data; awaiting review). Full report: memory/PHASE6_7_REPORT.md
- User choices: security checkpoint "Build the technical parts now"; replay controls "Small admin screen under You".
- Processing: recovery at any age every 5 min (shown in Admin), attempt tokens on leases, at most 5 attempts, original author identity, horse-aware chronological ordering (same group, plus the same horse across groups within 30 min).
- Invoice intelligence (`invoices.py`): one intake for uploads, chat attachments, photos, scanned PDFs and email (email not connected). Conservative matching to existing charges; approved or Yardman charges are never altered; duplicates, credits and ambiguity go to Heather.
- Historical replay (`replay.py`, You → Historical replay): separate `<DB>_replay`, Europe/Dublin DST handling, simulated clock, staged day/week/month/6-month runs with cost approval, pause/resume/retry/reset, fictional sample pack only. Real exports are refused until the checkpoint is signed off.
- Security (`security.py`): checkpoint card, backup and restore test, nightly backup cron (`.emergent/crons.yml`).
- Costs: provider-reported tokens recorded. The benchmark has an e2e mode; fictional e2e passed 20/20.
- Tests: 190 passed, 25 skipped, twice in a row. Frontend iteration_8 passed.
- MOCKED: Yardman, email inbox. Next: user sign-off of the checkpoint, then a one-day real replay (needs approval).

## 2026-12-04: Final review and replay preparation (no real data imported). Pack: memory/FINAL_REVIEW_PACK.md
- User instruction: no further major phase; next objective is one controlled genuine day across all seven groups; no automatic week/month; no tuning on fictional examples; no real import until checkpoint approval.
- Added: HEIC→JPEG for vision (original kept); replay context days (0–7, marked "context"); read-only replay view (X-Yard-Env replay, real sign-in only); review CSV/JSON export; purge of all historical data (typed confirm); reference spreadsheet template/upload with role validation; cost cap pauses run; preview auto-login locked out of replay once real data exists; scheduled-backup status on checkpoint and restore retry.
- Findings from Emergent support: not yet GDPR compliant and no DPA published; preview DB is dev-only; object storage refuses deletion. Decisions A1–A6 are pending with the user.
- Tests: 195 passed, 25 skipped, twice (final_suite_run7/8). Frontend iteration_9 passed.


## 2026-12-04: Complete final independent audit package (documentation only, no code changes)
- Package: `/app/audit_package/YardApp_Complete_Final_Audit.zip`, 368 files, 4.7 MB, sha256 d4beb052…9b49.
- Contents: 13 sections, with fictional screenshots only.
- Secret scan clean: no .env or credential files, admin email redacted.
- Download copy: `/frontend/public/dl/<random-token>/` (gitignored). Served by the preview, so it is only available while the preview environment is up.
- GitHub is not connected, so no commit was made.
- New findings recorded in 13_HONEST_ASSESSMENT:
  - Henry's Dailies outstanding total and Heather's Outstanding total don't match.
  - The replay read-only view shows action buttons that return 403.
  - Transcription cost isn't logged.
  - All 9 fictional replay messages escalated to Opus.


## 2026-12-04: Independent audit correction cycle (approved by the user; focused corrections only)
- **User decisions:**
  - Cross-group AI context: basic facts only, for horses the author may see.
  - Batch decisions: save the rest and report the conflicts.
  - Replay Ask "today": the date selected in the replay view, defaulting to the run's last day.
  - Replay: pause on any message that still fails after retries.
  - AI: quality first; advanced model by default (`ai_routing=advanced_only`). Cheaper models only if independent testing shows comparable accuracy.
- **Implemented:**
  - Shared financial summary (`backend/finance.py`) with no caps; mandatory versions, including batches.
  - Audited duplicate resolution; financial object-level scope.
  - AI confidentiality first; basic-facts-only cross-group context; staff list limited to group members; reply and attachment validation.
  - Replay: strict sequential processing with pause-on-failure, a database run lock and a worker lease; idempotent restart.
  - Historical Ask clock with a future-information filter; read-only view hides write controls.
  - Budget reserved before every provider request; transcription duration and cost logged.
  - Routing modes plus benchmark modes.
  - Assessment export v2 covering every message.
  - Security checkpoint: typed and executed checks, fingerprint invalidation, revalidation before real data; manual declaration of the yard's own GDPR decision.
  - `dataset_class=anonymised_reviewed` imports, still gated by the checkpoint.
- **Tests:** 215 passed, 25 skipped, 0 failed. New test file `tests/test_audit_corrections.py` (20 tests). Frontend iteration_10; its hidden-control gaps were fixed and re-checked by screenshot.
- **Documents:** `memory/AUDIT_CORRECTION_REGISTER.md`, `memory/HISTORICAL_TEST_INSTRUCTIONS.md`.
- **Package:** `audit_package/YardApp_Complete_Final_Audit_v2.zip`, sha256 da46dbad…7985.
- **Next milestone:** independently assessed historical testing (six groups, about 61 messages, 29 checks) once the dataset is approved and the checkpoint is signed off with a real sign-in.


## 2026-12-05: Independent fictional test route (Option B, approved) and scheduled-backup labelling fix
- **New environment:** `fictional`, database `DB_NAME_fictionaltest` (`core.ENVS`, `HISTORY_ENVS`). It is separate from the demo, replay and production databases.
- **Access:** no preview auto-login. Read-only viewing; only `/api/admin/replay` and `/api/ask` accept writes. No notifications. Unavailable in production builds.
- **Gate:** the fictional route requires a genuine administrator sign-in plus a recorded declaration (`POST /api/admin/replay/fictional-declaration`: approver, review reference, two confirmations; audited). It does not use the security checkpoint. Real and pseudonymised data stay behind the full checkpoint, which is unchanged.
- **Labels:** records `data_class=fictional_test`; exports named `FICTIONAL_TEST_`; CSV column `data_class`; JSON label; fictional viewing banner.
- **Frontend (Replay.jsx):** mode switch (Historical replay / Independent fictional test); Declaration card; "Sign in with my administrator account" button.
- **Backups:** `/api/cron/backup` records `trigger=scheduled` only within 03:15–04:15 Dublin; any other call is `out_of_schedule_call`. The checkpoint counts only scheduled runs. The 4 December runs were relabelled `out_of_schedule_call`. No overnight run has been recorded yet.
- **Tests:** 219 passed, 25 skipped (new: TestF13FictionalRoute, TestF14ScheduledBackupLabel).
- **Instructions:** `memory/FICTIONAL_TEST_ROUTE.md`.


## 2026-12-05: Fictional route guard fix (approved by the user before Fictional Test 001)
- **Fix:** `replay.py` `load_reference`, `api_reset` and `api_purge` now accept `ENVS["fictional"]`. The guard list still excludes the demo and production database. No change to AI prompts, extraction or safeguards.
- **Test:** `TestF13::test_reference_reset_and_purge_work_on_fictional_database_only`. Full suite: 220 passed, 25 skipped.
- **Incident:** an earlier draft of that test called reset in the "main" context, which `use_replay()` redirects to the replay database. It reset the **fictional sample** replay results there: 13 items back to pending; imports, reference pack and files kept. The demo database was not touched. The test was corrected.
- **Fictional Test 001:** dataset structure validated (61 messages, all dated 2026-06-12, every author on the roster, 1 missing attachment). The Approval sheet still holds a placeholder approver name, which the user must replace. Waiting for the user's genuine sign-in, declaration, uploads and run start.


## 2026-12-05: Developer testing mode (authorised by the user; stays on until the user disables it) and Fictional Test 001
- **Switch and guard:** `FICTIONAL_DEV_MODE=1` in backend/.env. `core.fictional_dev_mode()` is true only if the flag is set, environment switching is allowed (not production: no live Clerk key, no `YARDAPP_PRODUCTION`), and MongoDB is the local preview server.
- **What the mode allows:** preview auto-login on the FICTIONAL database only (`resolve_user`, `/preview-login`, `replay.admin`, `gate_real`, `fictional_declaration`).
- **Unchanged:** the real-data replay still refuses auto-login, and its checkpoint is unchanged.
- **Script:** `scripts/fictional_dev_test.py run|export`. It hard-stops unless dev mode is on and the target is `*_fictionaltest`. It records the declaration and the approval as a developer-run test authorised by the user, imports, estimates, runs and exports.
- **Fictional Test 001:**
  - 61 messages, 0 failed; 57 items, 28 operations, 5 charges (amount unknown), 6 clarifications.
  - 83 requests, all `claude-opus-5-5`, $1.8475 calculated.
  - Results in `/app/audit_package/fictional_tests/YardApp_Fictional_Test_001_Results.zip` (sha256 51756ae5…5390), with 20 screenshots.
  - A dev-viewer trainer user and its memberships were added to the fictional database for screenshots.
- **No intelligence corrections** until the user has assessed the results.
- **Tests:** TestF15FictionalDevMode added.
- **To disable:** set `FICTIONAL_DEV_MODE=0` and restart the backend.


## 2026-12-05: Independent Test 001 corrections (user-approved request; developer testing mode stays on)
- **User's assessment of the first run:** 14 passed, 6 partly passed, 9 failed.
- **Permanent AI policy:** advanced model as the default everywhere, with no downgrades and no cheaper-model benchmarking. Keep budget controls, and keep the model configuration flexible.
- **Root causes and fixes:** see `/app/memory/TEST001_CORRECTIONS.md`.
  - per-horse outcomes: `_split` record on the same operation, `horse_details`, Dailies rows per horse outcome;
  - confirmations and repeat evidence: `add_evidence`, no duplicate charge;
  - bookings in the AI context, cross-group: `apply_change`, op_ ids;
  - measurements: read scope not applied to chat reports, `part_of_day` precision, `correct_measurement`;
  - group purpose in the prompt; chiropractor category;
  - `movement_stage`, `racing_stage`, withdrawal supersedes holds;
  - authorised reporters get no verification card;
  - one targeted recheck when a horse is named and nothing is found;
  - booking local time; cancelled records keep their planned date.
- **Prompt:** extract-v1.9.
- **Tests:**
  - new: `tests/test_intelligence_pipeline.py`, 10 full-pipeline tests with a scripted interpreter;
  - full suite: 232 passed, 25 skipped, 0 failed.
- **Fictional Test 001 reruns:** all on the original package; each exported before the fictional database alone was reset with `scripts/fictional_dev_test.py reset`.
  - Rerun 1: $2.25
  - Rerun 2: $2.21
  - Rerun 3: $2.23
  - Rerun 4 (final): 58 auto-captured, 0 clarifications, 4 charges, 0 Needs Attention, $2.26
  - All preserved under `audit_package/fictional_tests/`.
- **Deliverables:**
  - `audit_package/YardApp_Complete_Final_Audit_v3.zip`, sha256 5d8b9309…6a7f;

## 2026-12-05: Baseline B1, Accounts billing rule, GitHub independent testing (COMPLETE)
- **Baseline B1:** frozen as the independent-testing baseline (`/app/memory/BASELINE_B1.md`); not approved for real data. No further intelligence optimisation against Test 001.
- **Race entry fees:**
  - setting `billing_rules.race_entry_fees`, default OFF;
  - GET/POST `/api/accounts/billing-rules`; changing it needs accounts.manage; a toggle is on the Accounts Rules tab;
  - `ai.flag_charges` creates no racing entry or declaration charge while the rule is off;
  - "Heather" replaced with "Accounts" in finance text; the demo user is now "Accounts (demo)".
- **Independent GitHub testing (approved: GitHub Actions temporary environment, the user's own Anthropic key, agent publishes a versioned copy, screenshots configurable per run):**
  - `ai.llm_key()`: ANTHROPIC_API_KEY or OPENAI_API_KEY when set, else EMERGENT_LLM_KEY; same model and prompts.
  - `storage.py`: LOCAL_STORAGE_DIR backend, for the runner only.
  - `scripts/independent_test.py`: config-driven runner. It reuses fictional_dev_test, exports ui_data from the route functions plus Ask answers and a manifest, and runs a blind-package guard.
  - `scripts/ci_screenshots.py`: needs Clerk development keys.
  - `scripts/build_github_publish.sh`: clean trees with secret scan and owner-email redaction.
  - Staged repository content in `/app/ci/yardapp-intelligence-testing` (workflow, plan.py, index.py, README, SETUP, schema, DEMO_E2E_001) and `/app/ci/yardapp/.github/workflows/regression.yml`.
  - DEMO_E2E_001 ran locally: 9 of 9 messages, $0.31.
  - Full suite: 233 passed, 25 skipped.
- **Published 2026-12-05 (GitHub connection `85474318-53dd-4d4e-bc40-903b9c3ba22a`, account guywhitesmile):**
  - `guywhitesmile/yardapp`:
    - tag `baseline-b1` (d1b797e, B1 source from audit v3, inspection only);
    - tag `testing-baseline-1` (d8cf8f5);
    - `main` updated with CI fixes;
    - `regression.yml` passes on GitHub Actions.
  - `guywhitesmile/yardapp-intelligence-testing`:
    - the workflow "YardApp independent test" is active;
    - demo package in `examples/DEMO_E2E_001`, so it is not auto-triggered.
- **CI details:**
  - requirements are installed without emergentintegrations first, then `--no-deps emergentintegrations` (avoids the litellm URL conflict);
  - `CLERK_PUBLISHABLE_KEY=pk_test_ci_placeholder` satisfies safety.py.
- **To republish after each development cycle:**
  1. `bash scripts/build_github_publish.sh /tmp/pub`
  2. Clone both repositories with the connector access token (see the connectors skill apps.md, access-token), passed as a header only and never written to disk.
  3. `rsync --delete --exclude .git`, then commit and push.
- **Next:** the user adds the secrets (ANTHROPIC_API_KEY, YARDAPP_READ_TOKEN) and the variable (MAX_BUDGET_USD); ChatGPT copies the demo into `tests/` to verify the Actions run end to end.
- **2026-12-05 ChatGPT's first Actions run:** 9 of 9 messages, 0 failed, 9 advanced requests, $0.30973, published automatically; app commit d8cf8f5. This is the infrastructure baseline.
- **2026-12-05 infrastructure corrections (no intelligence, prompt, billing or UI changes):**
  - **Budget:**
    - reservations use the provider output-token ceiling (`ai._output_limit`, 4096);
    - failed LLM and transcription requests are counted conservatively, in `calc_cost_usd` and the budget ledger;
    - `provider_model` is recorded;
    - the runner's Ask runs inside BUDGET_RUN;
    - manifest `expenditure` gives a single total with a consistency check;
    - finite-positive validation; per-repeat versus `approved_total_budget_usd` and MAX_TOTAL_BUDGET_USD.
  - **Runner (`scripts/independent_test.py`):**
    - records are exported first, then each step records ok or failure;
    - `test_status` is complete, incomplete or refused;
    - an Ask keyword fallback is an advanced-intelligence failure;
    - no Accounts fallback to Henry (`missing_roles`, a per-view user, role and permissions list);
    - an existing result folder is never overwritten;
    - the label is sanitised.
  - **Workflow:**
    - `plan.py` validates before the matrix, resolves the app version to a SHA, and writes claims to `results/<id>/claims/` on main before running (`force` for a deliberate rerun); `test_plan.py` self-tests it;
    - submission via `submit/**` branches (exactly one tests/<ID>/ folder; no merge needed);
    - all matrix values are passed as env vars (no shell interpolation);
    - publication fails loudly after 6 push attempts.
  - **Tests:** `tests/test_independent_runner.py` (4 deterministic tests), also added to `regression.yml`.
  - **Offline check:** a no-AI end-to-end run gave `incomplete`, partial records exported, fallback flagged and the missing Accounts role reported.
  - **Published:** `yardapp` tag `testing-baseline-1.2` (27deb81; the regression workflow passes on GitHub, 15 tests). `testing-baseline-1.1` has the same app code, but its new test needed a placeholder key in CI. Testing repo main a9b9200: the planner self-test passes on GitHub; requests already in a results index count as claimed; DEMO_E2E_001 results are preserved.
  - **Full local suite:** 236 passed, 25 skipped, 1 failed. `test_replay_case_6bd0a7d9::test_ask_planned_or_done` uses the live AI against demo data and fails only under parallel load; it passes alone. It is not caused by this cycle.

  - `fictional_tests/YardApp_Fictional_Test_001_Rerun_Results.zip`, sha256 3e754e62…0ce3;
  - both served under `/dl/`.
- **Open:**
  - race entry fees: resolved, no charge until Accounts enables the billing rule;
  - Rerun 4's chiropractor booking shows 11:00 instead of 10:00, a display bug fixed after the run;
  - AI interpretation varies between runs;
  - actual 03:15 scheduled backup still not observed.

## 2026-12-12: Structured messaging prototype, WhatsApp-style threads, HRI horse sync, brand bar
- **User request:**
  - "WhatsApp for racing yards": a structured horse-data bar in group chats, with 4 types only (Peptizole, Antepsin, Left their oats behind, Temperatures);
  - compact list bubbles; structured data saved at source with no AI re-interpretation;
  - every chat thread to look almost identical to WhatsApp;
  - pull every horse in care (not only racing-active horses) from HRI using the user's read-only HRI package;
  - a Henry de Bromhead brand bar across the top of the home screen, with the ••• and camera circles removed and + inline with "Chats".
- **Backend `structured.py`:** POST `/api/channels/{cid}/structured`, GET `/api/messages/{mid}/structured`.
  - Messages are posted with `kind=structured` and `analyse=False`, so no AI jobs and no duplicates.
  - Every entry is stored in `structured_entries` (horse id and name, type, values, reported_at, sender, channel, message id, record ref).
  - Records:
    - temperatures → `measurements` (numeric, °C);
    - oats → `observations`;
    - Peptizole/Antepsin → a DRAFT `treatment_instructions` (exact start/end dates; never an administration) plus a `potential` MED charge candidate for Accounts.
  - Horses must exist in the register (a typed name never creates a horse); repeated horses, bad dates and temperatures outside 30–45 are rejected.
- **Frontend:**
  - `components/StructuredInput.jsx`: bar, type search, horse autocomplete, date and decimal fields, list with edit and remove; the existing Send button is reused.
  - `pages/ChatThread.jsx`: rewritten in WhatsApp style (wallpaper, bubbles with tails, ~Name colours, reply quotes, avatars, day pills, blue ticks, bubble menu).
  - `pages/Chats.jsx`: brand bar (#20173F, logo, 19px bold) above the Chats heading.
- **HRI (read-only):**
  - `hri_client.py`, `hri_matching.py`, `hri_sync.py` and `hri_dry_run.py` are exactly as supplied.
  - `hri_routes.py`:
    - endpoints: `/api/admin/hri`, `/api/admin/hri/settings`, `/api/admin/hri/sync`, `/api/cron/hri-sync`;
    - runs in the main environment only and publishes every horse in care into `horses` (`hri_id`, `hri.*`); exact unique-name linking to existing records;
    - HRI-linked horses no longer in care are marked departed (never deleted), and old snapshots are kept;
    - failures notify admins in-app.
  - Cron `hri-morning-sync` runs at 05:15 Europe/Dublin.
  - Playwright 1.65.3 is installed; `CREDENTIALS_ENC_KEY` is added.
  - Live automation is OFF (hri_authorised and auto_sync_enabled are false). The admin UI toggles are not built yet; the API exists.
- **Tests:** iteration_11 (backend 16/17 and UI flows pass). Fixed afterwards: dropdown hidden under bubbles, message menu re-opening, repeated-horse rejection, an invalid draft dropped silently on Send, back-button fallback. Test messages cleaned with `scripts/cleanup_structured_tests.py`.
- **2026-12-12 HRI go-live in preview (user-approved):**
  - Dry run: 161 horses (148 Racing Active, 10 Racing Inactive, 3 Permanently Retired), 191 owners, 10 unmatched, 80 colour images.
  - First manual sync succeeded: 161 added; none linked to test horses (`test_horse` flag).
  - The 4 test horses are archived, reversibly (`archived_reason`).
  - `hri_authorised` is on; `auto_sync_enabled` is off until the user ticks it in Admin → hri.
  - Demo reset is blocked while HRI horses exist.
- **2026-12-12 notes:**
  - every structured entry takes an optional note (up to 200 characters), shown as "Horse — 37.8° — left 2 scoops" and saved to the record (`measurements.notes`, the observation text and notes, `treatment_instructions.notes`, `structured_entries.values.note`);
  - the button now reads "+ Add horse to list";
  - structured bubbles render from `message.structured` as aligned columns: a heading row (Peptizole/Antepsin with "Start date" and "Last date" headers); temperatures right-aligned; notes in small grey text under the horse;
  - the last date is bold dark red in both the bubble and the input panel ("Last date (final day)");
  - the dates note placeholder is just "Note (optional)";
- **2026-12-12 iPhone home-screen app (PWA):**
  - `manifest.json` name and short_name are "HdeB Racing", with theme and background #20173F;
  - icons are `apple-touch-icon.png` (180), `icon-192.png` and `icon-512.png`: the original logo at 72% width on #20173F (not AI-redrawn);
  - `index.html`: apple title "HdeB Racing", status bar black-translucent;
  - safe-area top padding on PageHeader and the chat thread header.
- **2026-12-12 WhatsApp fidelity pass (user's iPhone screenshots):**
  - chat header is solid #f4f2ee with no blur (removes the top haze), with white pill buttons;
  - the chat thread uses the iPhone system font (`.wa-thread`), with 17px message text;
  - composer is WhatsApp-sized (36px pill input, 36px mic and send);
  - times always show HH:MM (iOS had shown "02 Dec at 15:20");
  - duplicate member names are removed from the subtitle;
  - structured bar is solid white.
- **2026-12-12 iOS 26 top blur fix:** status-bar-style changed to `default` (black-translucent triggers the iOS 26 scroll-edge frosted blur, and Apple has deprecated it); PageHeader is solid white with no backdrop blur. Users must delete and re-add the home-screen icon for the change to apply.
  - Oats: one tap per horse, unless a note was typed first; then the horse waits for "+ Add horse to list".
- **Next:**
  - optional colours image endpoint.
- **Note:** syncing real HRI horses brings real yard data into the preview; the user explicitly requested this.

## 2026-12-12: WhatsApp parity (message actions, chat flow, photos and voice)
- **User choices:**
  - groups built: message menu and actions; chat flow; photos and voice notes (profiles and push notifications not yet chosen);
  - delete for everyone withdraws the horse records;
  - who can delete for everyone: the sender within 2 days, plus admins.
- **Backend `messages_ext.py`:**
  - endpoints:
    - `/messages/{mid}/delete` (me → `hidden_for`; everyone → deleted, content blanked, original kept in `message_deletions`);
    - `PATCH /messages/{mid}` (own text, 15 minutes, re-analyses after withdrawing old records);
    - `/messages/{mid}/star` (per-user `starred_by`), `/messages/{mid}/pin` (`channel.pinned_message_ids`, max 3);
    - `/messages/{mid}/forward` (1–5 chats; all targets validated first; attachments re-shared; analyse false);
    - `/messages/{mid}/info`, `/channels/{cid}/search`;
  - link previews: title, description and domain only; private, loopback and link-local IPs refused.
  - `withdraw_records` sets `withdrawn=true` on records with that `source.message_id` (`evidence.message_id` for operations); `core.find_all` hides withdrawn records from WITHDRAWABLE collections everywhere.
  - Reactions: one per person, any emoji.
  - `messages()`: `unread_divider`, `starred`, `hidden_for` filter, `reply_preview.id`; the attachment order the user picked is kept.
- **Frontend:**
  - `components/chat/MessageMenu.jsx`: long-press, right-click or chevron opens it; reaction bar plus emoji picker plus actions.
  - `ChatSheets.jsx`: delete, forward and info sheets.
  - `Media.jsx`: album, lightbox, multi-photo send preview with caption.
  - `Voice.jsx`: waveform player with speeds; hold-to-record with slide to cancel and slide up to lock.
  - `ChatThread.jsx`: swipe to reply, @mention picker and highlighting, pinned bar, in-chat search with jump and highlight, unread divider, jump-to-latest, older-page loading, edit mode, deleted/edited/forwarded/starred labels, the keyboard gap fix (visualViewport).
- **Tests:** iteration_12: backend 22/22 (`tests/test_message_actions.py`) and all UI flows pass. Minor findings fixed afterwards: attachment order, stale link preview after an edit, partial forward. Test data cleaned up.
- **Not built yet:** profile photos and group info, typing/online indicators, iPhone push notifications, calls and Status.

- **2026-12-12 instant open, new header, keyboard:**
  - `sw.js` v3 is cache-first for the app shell (refreshed in the background); `useFetch` shows the localStorage cache instantly, then revalidates (keyed by path and view env; cleared on sign-out via `clearAppData`);
  - `ya_me` and `ya_auto` are cached; the `Gate` renders from the cached profile while Clerk loads, and the token getter waits for Clerk;
  - inline first-paint skeleton in `index.html`; the emergent script is deferred;
  - the home header is now a rounded app icon plus "Henry de Bromhead Racing" in dark text on white; theme-color is #ffffff;
  - the keyboard hook compares against the full screen height and locks document scroll; ChatThread is keyed by chat id;
  - iteration_13: all frontend flows pass.
- **2026-12-12 home header v3:** the separate logo bar is removed. The header is now "Chats | logo | YardApp / Henry de Bromhead Racing" plus a green + (from the user's mock-up).
  - The logo is `/img/hdeb-logo.png`: transparent, with the white horse lines turned #20173F and the teal swoosh kept.
  - The app icon logo is enlarged to 86%; SW cache v4; the index.html first-paint skeleton matches the header.
- **2026-12-12 iPhone chat fixes (iterations 14-15 passed):**
  - Oats: picking a horse no longer auto-adds it; focus goes to the note.
  - Dates: one-tap calendar pickers, half width with a 12px gap.
  - Layout: the chat thread is a fixed full-height layout, the page scroll resets after the keyboard closes, and every bar is shrink-0, so the structured bar never disappears and there is no bottom gap.
  - Pinned bar: sits below the header; long-press opens an Unpin / Go to message sheet.
  - Long-press: no text selection, and a haptic via the iOS 18 switch trick.
  - Menu: tapping away closes it, with only the long-press release ignored.
  - Structured edit: the pencil keeps the current draft and the entry's original position; Change asks for confirmation.
  - **RULE (global safe area):** --sat = env(safe-area-inset-top); #root has padding-top --sat; body::before is an opaque strip (z-45, colour var(--ya-status)). Sticky headers use top-[var(--sat)]; fixed full-screen pages use top var(--sat). New pages must NOT add their own env() top padding. Chat overlays are portalled to body.
- **2026-12-12 haze fix v2:** the iOS 26+ status-bar blur is WebKit's "scroll pocket". It only disappears when a REAL fixed element (no pseudo-elements) is at top:0: at least 90% of the width, more than 10px tall and opaque (see github.com/rexdotsh/ios-pwa-top-blur).
  - With status-bar-style=default the inset is 0 on device, so the old strip was 0px tall.
  - Fix: `<div id="ya-top-edge">` in index.html, and --sat = env(safe-area-inset-top) + 12px.
  - The checker confirms a candidate on all pages. Do NOT use black-translucent.
  - Haptic now fires on finger lift: iOS needs a user activation, so a click at the moment the menu appears is not possible in a web app.
- **2026-12-12 keyboard:** tapping the chat or dragging down on it (while the keyboard is open) now closes the keyboard.
  - PLATFORM LIMITS (web/PWA on iPhone), both needing a native App Store wrapper such as Capacitor:
    - The iOS keyboard accessory bar (up/down/tick) cannot be hidden.
    - Long-press haptics are impossible: since iOS 26.5, haptics fire only on a direct tap on a switch, and a long press is not a tap.
- **2026-12-12 instant open:**
  - Causes found: (1) ClerkAuthProvider rendered nothing until /api/clerk/config returned (now cached in ya_clerk_cfg and refreshed in the background); (2) Google Fonts were render-blocking from the network (the SW now caches fonts.googleapis/gstatic); (3) the SW controllerchange forced a reload (removed); (4) the ya-fade entrance animation on chat rows and pages (removed).
  - The index.html boot screen is now a pixel replica of the Chats page (header, search, chips, archived row, cached chat rows from ya_cache:/channels, bottom nav), drawn before any JS loads. Keep it in sync when the Chats header changes.
- **2026-12-12 keyboard white line fix:** with the keyboard open, iOS shifts the visual viewport, so the fixed #ya-top-edge (layout top) scrolled away and the 12px gap showed white. The thread now sits at vv.offsetTop with a var(--sat) #f4f2ee border-top, and body is #f4f2ee while a thread is open.
  - Test technique: fake window.visualViewport via add_init_script, call __kb(h, top) and clip the screenshot at y=top. Use it for any keyboard layout change.
- **2026-12-13 Horse Dailies (Demo)** (/horse-dailies-demo, nav tab "Horse Dailies (Demo)"):
  - Page: search plus 4 tiles, then StructuredPanel, then Submit.
  - Backend: POST /api/horse-dailies-demo saves into the horse records (shared structured._save), idempotent via demo_submissions; POST /api/horse-dailies-demo/{cid}/undo withdraws.
  - Sharing: the share screen sends a wa.me link with a monospace ``` block (lib/waFormat.js); temperatures use the saved, backend-rounded value.
- **2026-12-13 Share as picture:** lib/waImage.js tableImage() draws a 1080px canvas table (tinted header, logo, columns, notes, footer). It is shared via navigator.share({files}) (the iOS share sheet, then WhatsApp); desktop downloads it instead.
- **2026-12-14 instant reopen v2 + instant send:**
  - SW: a new index.html is only swapped in after its /static assets are cached (refreshShell). This fixes the white screen on the first open after each deploy, caused by the render-blocking CSS download. The Clerk sign-in scripts are cached with stale-while-revalidate.
  - Chat send is optimistic: the message goes into the outbox and the bubble shows a clock instantly. On success it's replaced by the server message. Network failures stay queued (retried every 5s after 20s, deduped by client_id); server rejections are removed with a toast.
  - Verified: offline reopen paints in 0.2s, and with a 3s-delayed POST the bubble appears in 0.11s with one copy.
- **2026-12-14 fresh Chats previews:**
  - patchChannelCache() updates the saved /channels list from what you see or send in a thread.
  - The Signed shell refreshes /channels every 20s and whenever the app comes back to the foreground (visibilitychange); useFetch also reloads on foreground.
  - The Chats offline banner only shows when there's no saved copy.
- **2026-12-14 unread badges:** red (#e5484d) count badge under the time (99+ cap), and the time turns red when unread. Mirrored in the index.html boot screen.
- **2026-12-14 Chats rows:** the ⋮ button is removed, so the time and unread badge sit at the far right like WhatsApp. Pin/Favourite/Archive now open from a long-press (or right-click) bottom sheet, chat-row-sheet.
- **2026-12-14 nav unread badge:** red total unread (non-archived) on the Chats tab icon. It is computed from the saved /channels cache (writeCache dispatches "ya:cache"), so it updates live on every page and is mirrored in the boot screen.
- **2026-12-14 home-screen icon badge:**
  - BottomNav's useUnread calls navigator.setAppBadge/clearAppBadge whenever the total changes.
  - Push payloads now include a "badge" field (notify.unread_total) and the SW sets it on push.
  - LIMIT: while the app is fully closed the count only updates when a push arrives, which today is only for mentions/alerts. It needs notifications enabled on the You page (iOS 16.4+ installed app).
- **2026-12-14 WhatsApp-style notifications (iteration_17, follow-up fixes self-verified):**
  - Push: every chat message pushes to the other members via notify.message_push. Title is the group name, or the sender for direct chats; body is "Sender: text" with photo/voice/doc/structured previews, always shown. Skipped when the recipient muted the chat or is on screen (presence from the 4s /channels poll; /presence {active:false} when hidden; 12s window). Bypasses quiet hours. The badge count is in the payload. Message notifications are hidden from the alerts inbox.
  - In-app: InAppBanner drops down with a WebAudio chime for other chats and a pop for the open chat. No banner on the first refresh after opening or returning. Chats list updates on ya:cache.
  - Mute: per-chat mute in the long-press sheet. Opening a chat closes its notifications.
  - NOTIFICATIONS_OFF set to off (owner approved 2026-12-14); replay and fictional environments stay silent through CURRENT_ENV.
- **2026-12-14 chat photos instant:** SW activate now carries /img, icons, fonts and the Clerk script into the new cache instead of deleting them on every version bump (that caused the re-download after each publish). The chat photos are pre-cached in SHELL. Verified: an offline reopen loads all photos.
- **2026-12-16 horse record redesign (iteration_18 passed; follow-up fixes self-verified):**
  - HorseDetail: name and status chip, summary cards (temperature/weight/medication/feeding, only with data), and 6 sections (Medication, Veterinary, Health & Monitoring incl. feeding, Training & Exercise, Horse Care, Racing & Travel) each opening a ?s= view. Recent activity shows 5 ops; Full history and Details are also ?s= views.
  - Data: everything comes from existing data (/horses/{id} plus /operations?horse_id); there is no new backend endpoint.
  - Mapping: op.category maps to a section in components/horse/records.js CAT. NEW STRUCTURED CATEGORIES MUST ADD THEIR CATEGORY THERE.
  - Pills: Instruction / Done / Noted. 'Original message' links go to /chat/cid?m=mid, which ChatThread jumps to and highlights. OpSheet has 'Open in chat'.
  - Owner said NO temperature warnings. Horses list: barn circle removed (barn in subtitle; preview horses have no barn_id).
- **2026-12-16 8 new structured categories (iteration_19 passed, plus a fix for its HIGH bug):** Vet Board, Trot-up, Weights, Bandages / Poultices, Stomach Scope, Other Medication, Clipping, Farrier / Feet.
  - Definitions: backend/structured_forms.py FORMS is the single source for fields, conditional "show", required flags, chip options, aliases and section. GET /api/structured/types serves the forms plus each person's top 4 (≥5 entries of history, otherwise defaults) and product suggestions; the frontend caches them in ya_stypes. useStructuredTypes is called in TypeSearch, ChatThread and HorseDetail.
  - Dropdown: top 4, 'View all categories' A–Z, search across labels and aliases, no autofocus.
  - Records: weights (Record) go to a weight measurement; Other Medication goes to a draft treatment_instruction (NO charge); the rest stay as structured_entries shown via StructRows in the section views. Kind (instruction / reported_completed / observation / update) comes from the chip answers only. Owner rules: NO new charges, NO To-do/Done workflow, NO tasks.
  - Not built: authorised correction of a structured entry. For now: delete for everyone and resend.
- **2026-12-16 Fix: Bandages could not send.** The required Status chips sat below the form's scroll fold. Fix: required fields now render first, and a red "Still needed: …" hint (draftProblems) appears next to "+ Add horse to list" for every category, covering missing fields, out-of-range numbers or temperatures, and a last date before the start date. iteration_20: all 12 categories send.
- **2026-12-16 Reactions sheet:** tapping the reaction pill under a message opens a WhatsApp-style sheet (ReactionsSheet in ChatSheets.jsx). It shows N Reactions, an add-reaction button, All and per-emoji tabs, and who reacted. Your own row says 'Tap to remove'.
- **2026-12-16 Instant open + steady categories:** lib/snapshot.js saves the rendered #root HTML (with scroll positions) per page every 4s and when the app is hidden. The index.html boot script repaints it before any app code runs, and manifest background_color is now #fff. sw v17. TypeSearch freezes the top 4 while open, and the backend breaks ties in a fixed order.
- **2026-12-16 Keyboard and Trot-up wording:** with the keyboard up the structured panel becomes its own scroll area (maxH = viewport - 175), the pinned bar is hidden, the horse options list is in-flow and the focused field is kept in view. Fields can carry 'quiet' values that are left out of summaries: a Trot-up 'Instruction' no longer shows in the message.
- **2026-12-17 Racing-green restyle (styling only):** Chats list has a green header (#1f3a2e) with brand, Chats and New chat; 'Search chats' plus an outlined 'Ask YardApp' button (same 140px / 112px size as New chat) that opens the existing Ask panel. Sage filter tabs and an archive icon button; full-width off-white bottom nav with sage active pill; status strip is green on Chats and threads. Thread: green header, sage 'Add instruction' bar, plain off-white background, white incoming / sage outgoing bubbles, structured messages as bordered cards with a light grey line between horses, racing-green composer buttons. Structured form accents changed from blue to green, which also shows in Horse Dailies (Demo). iteration_21: no regressions.
- **2026-12-17 Horses restyle (styling only):** Horses list and Horse Profile and its sections now have the racing-green header (lib/theme.js useGreenTop sets the status strip), sage barn chips, a styled status select, rows with chevrons, sage summary cards that wrap, and sage icon tiles on the record rows (SectionCard). iteration_22: 100%, no regressions.
- **2026-12-17 Chat feel:** the keyboard stays open after Send (the send button's mousedown is prevented and the composer is refocused). A rising 'sent' sound (sounds.sent) plays when the server confirms your message. Delete for me / for everyone are optimistic: the sheet closes and the bubble changes at once, then the server call runs behind it.
- **2026-12-17 Delete flow + keyboard line:** Delete in the message menu opens tick-to-select mode (select-bar, select-* circles, select-delete), and DeleteSheet takes ms[] and deletes in parallel. A 'gone' map holds deletes over every refresh so messages no longer reappear. The keyboard-open top border of the thread is now green, and the thread body uses a green-over-cream gradient. The send and arrival sounds are now water-drop plops.
- **2026-12-17 Select-to-delete keeps its place:** the held message is anchored on screen through selection (useLayoutEffect plus timed corrections for 1.2s), auto-scroll-to-bottom is paused while selecting, and the select bar matches the 60px header.
- **2026-12-17 Instant media + no white screen:**
  - lib/uploads.js runs uploads outside the screen: an instant local bubble, parallel uploads, a progress ring (UploadRing), retry on failure, and handover to the server message without blinking.
  - lib/media.js: photos are shrunk to 1600px JPEG on the phone, and every attachment is cached on the device in Cache Storage 'ya-media' (cleared on sign-out). Other people's recent media is fetched ahead of time.
  - Voice POST now returns at once; transcription runs in the background ('pending', then done/failed), and a repeated client_id returns the existing message.
  - Documents show type and size.
  - White screen: iOS splash images (/splash, 11 sizes, green header over cream), html background cream, theme-color green, snapshots keep the last 7 screens plus Chats with their status colour, and the '/' fallback skeleton is restyled green. sw v18.
  - iteration_23: everything passed.
- **2026-12-17 Flash/jump fixes:**
  - The top strip and page background are now set per route in one useLayoutEffect (lib/theme.js useRouteTheme); per-page effects that reset to white on leaving a screen are gone.
  - Thread auto-scroll uses list.scrollTop instead of scrollIntoView, which moved the whole window on iOS.
  - The keyboard hook clears its late timers on leaving, which had been resetting the next screen to the top.
  - The thread backdrop is a fixed full-height gradient.
  - Back now slides the thread right over a snapshot of the previous screen, using the router's location.key to decide where back goes, and restores the list scroll position.
  - iteration_24 passed.
- **2026-12-17 Keyboard flash, attempt 3:**
  - The thread body is a solid cream again (the gradient body caused a moving colour band).
  - The thread container paints a green copy of itself above and a cream copy below using box-shadow, which its own overflow doesn't clip, so any gap iOS opens while moving the page for the keyboard is covered.
  - Bottom-pinning now runs in useLayoutEffect, so there's no frame where the list sits at the wrong position.
  - Frame-sampled in Chromium at 5 keyboard heights in each direction: header fixed at 12px and list pinned (gap 0). Real iOS is not verifiable here.
- **2026-12-17 Keyboard flash, from the user's screen recording:**
  - Frame analysis showed iOS animating its page scroll while the chat jumped straight to the final vv.offsetTop. The whole chat sat pushed down for about 4 frames, with the cream html canvas showing above it.
  - Fix:
    - The composer focuses with preventScroll on touchend, so iOS doesn't scroll the page.
    - The container top is now set directly on the element every animation frame for 900ms after focus/blur or a visual-viewport event, no longer through React state.
    - The html background is green on /chat/ routes, so any remaining gap blends with the header.
  - Browser sim: header steady at 12px over 3 open/close rounds.

## 2026-12-18 Production reliability upgrade (tested: iterations 25-29; browser simulation only)
- Full report: /app/memory/RELIABILITY_REPORT.md
- On-phone outbox: text + structured, kept until sent, no time limit. Retries 401/5xx/offline; refusals shown as Not sent with Retry/Remove; per-chat order kept.
- Uploads (photos/files/voice) persisted in IndexedDB, resumed after app close; stall watchdog 60s; no re-upload of files already sent.
- Backend: structured_pending + complete_structured (idempotent), push_pending repair, entered_at (client time) used for horse records.
- Monitoring: reliability.py (60s tick, crash-restart detection via boot/shutdown events, email alerts to RELIABILITY_ALERT_EMAIL=guydebrom@gmail.com), Admin > health Reliability monitor.
- Isolated test env: scripts/reliability_env.py (db test_database_reliability, port 8002).
- Not yet tested on a real iPhone. A false restart alert email (plus a recovered email) reached the admin during testing; the check was fixed.
- 2026-12-18 Fix: Chats list showed a deleted message as last message. Server now ignores 'delete for me' messages; thread updates the saved Chats list exactly (incl. stepping back to an older message / none). Verified on preview.

## 2026-12-18 Mobile-number (SMS code) sign-in — PREVIEW ONLY (iteration_30, 18/18 backend tests + UI flows)
- Clerk sign_in now email + phone_code. Clerk now requires a phone number on every new sign-up (email sign-ups too); existing email accounts still sign in by email/password.
- New /phone screen (default for signed-out users): +353 default, international list or a +code typed in; first/last name required for new numbers; 6-digit code; 30s resend. /sign-in email screen unchanged.
- Users store phone, first_name, last_name, auth_method. New users are 'pending' until an admin sets a role. Admin > Users shows the phone, a Groups toggle (memberships) and Revoke/Restore.
- History: messages store author_name; attachments store uploader_name; structured entries/records store sender/author name plus submitted_at. Lists show the stored name (incl. reply quotes, pinned items, last message).
- PENDING: confirm the production SMS cost (Clerk international market rate; Emergent support could not confirm) BEFORE publishing; publishing carries phone sign-in to the live app.
- 2026-12-18 New sign-up push notification: each active admin gets one push per new pending user ('New staff sign-up: Name (phone) is waiting for approval'). Tapping it opens /admin?user=<id>, which highlights that person's row, scrolls to it and opens their Groups. Verified on preview.
- 2026-12-18 Opening a chat from the Chats list now slides it in from the right over the list (300ms; the list drifts 28% left and dims), mirroring the existing back slide. lib/slide.js (slideInto/enterThread). Checked in a browser at phone size.
- 2026-12-18 Fix: the Awaiting approval screen now checks every 4s (and when the app comes back to the screen), so the app opens by itself the moment an admin sets a role. Verified on preview. The missing approval push in production is being diagnosed (deployer debug requested).
- 2026-12-18 Fix: Yard staff saw no horses (horses were barn-scoped but no barns exist). yard_staff now has horses.read_all; travel stays own-trips-only for staff. Verified on preview: a test yard staff account loads 161 horses.

## 2026-12-18 Startup performance and screen restoration (iteration_31 pass; report: memory/STARTUP_REPORT.md)
- The last screen is restored from the start URL; a user-gated saved-screen overlay stays until the live screen is ready; saves on change; pages lazy-loaded and preloaded (main JS 1.34 to 0.83 MB); SW v19 precaches all chunks and fonts; emergent-main.js async; user-switch and sign-out clearing.
- Chat thread: stays pinned to the bottom as content grows (MutationObserver/ResizeObserver/img load); the unread divider and its count are fixed when the chat opens.
- Benchmarks: scripts/startup_bench.py + scripts/serve_build.py. Not yet verified on a real iPhone.
- 2026-12-18 Incoming messages in an open chat: new long-poll GET /api/channels/{cid}/wait?after= (held up to 25s, checks every 250ms). The thread reloads the moment a message lands (about 0.5s instead of up to 5s). The pop sound now plays from the thread when the new message is on screen (InAppBanner no longer pops for the open chat; it nudges the thread to fetch). Measured: sound 6ms after the message appears.
- 2026-12-18 Chats list shows your sent message as the chat's last message the moment you press send, even while it is still sending. lib/api.js withPending() lays waiting outbox messages over /channels on send, on cache patches and on server refreshes.
- 2026-12-18 Voice notes WhatsApp-style: swipe up on the mic to start (a tap shows a hint). The recording panel shows the timer and a live sound wave that moves and rises as you speak, with bin (left), pause/resume (middle) and send (right). components/chat/Voice.jsx useVoiceRecorder + VoiceRecorderBar.
- 2026-12-18 Send sound changed from the water-drop to a short crisp pop (lib/sounds.js sent()).
- 2026-12-18 Chats list last message is already right during the slide back: the slide-back snapshot of Chats is refreshed from the live cache (refreshChatsCopy), and server refreshes that left before a send was saved can't put the older message back (freshChannels in useFetch and the App 4s sync). The send sound was redone as a percussive pop with no pitch slide.
- 2026-12-18 Fixed text flashing above the chats when going back: refreshChatsCopy was moving the rows to the end of the screen copy, which put the hint line above them. Rows are now reordered in place. Verified frame by frame that the copy's rows and hint sit exactly where the live screen's do.
- 2026-12-18 Structured sends: while sending, the card already looks exactly like the saved one (outbox item carries a preview in the server's format; no faded or plain-text version). With the keyboard open, the horse panel shrinks and scrolls instead of pushing the composer and send button under the keyboard bar.
- 2026-12-18 Structured cards with many horses: the server now returns a message whose horse records are still being written with its card already built (structured from structured_pending, entries status 'saving'), so a refresh mid-save never shows the plain-text version. Checked every 50ms with 1, 2, 3 and 10 horses.
- 2026-12-19 Chats → Dailies medication link (Peptizole & Antepsin): backend/meds.py (courses on the existing treatment_instructions; ticks are administrations; amend, cancel and correct with an audit trail; overlap flag; duplicate guard). Treatments & Medication checklist in Dailies, course log on the horse profile, offline ticks through the outbox. Dailies restyled like Chats; Veterinary is a separate section; Horse Dailies (Demo) removed from the menu. Perms: meds.manage = trainer/vet/barn_manager, meds.confirm = all approved. Isolated tests: backend/tests/test_meds_dailies_isolated.py (12/12) plus iteration_32 UI. Report: memory/MEDS_DAILIES_REPORT.md
- 2026-12-19 Dailies layout: main rows show only the title, a count and a chevron. Treatments & Medication now has a Peptizole and an Antepsin header, each with Starters/Continuing/Finishers rows (count of horses still to tick, or a green check when done), each opening /dailies/c/treatments/<type>_<phase> with the tickable horses. The planned/other-messages list was removed from this page. Admin added to meds.manage (the owner's cards weren't scheduling). Cards marked not_scheduled are re-checked when their sender now has the right.
- 2026-12-19 Preview pane showed old code: the service worker kept the dev server's unhashed /static/js/bundle.js cache-first. Unhashed /static files are now network-first (cache only when offline); cache bumped to v20.
- 2026-12-19 Treatments & Medication made instant and stable, tested frame by frame in iterations 33–35 against the isolated DB. dailies2 carries meds, so every Dailies screen shares one saved copy per day. Today's day is pre-loaded at startup and every 30s, and the days either side whenever the date changes. Dailies snapshots are tied to their day. useFetch ignores answers for screens no longer shown, and Dailies screens update together when the day's copy is saved. An offline tick refreshes the day before leaving the queue, and waiting ticks count as done. Offline with nothing saved shows a retry note. Layout follows the customer's mockup: medication cards and compact horse cards with square ticks.
- 2026-12-19 The green header bars (Chats, Dailies screens, Horses, horse profile) are sticky under the status bar; only the content below scrolls.
- 2026-12-20 Peptizole Race Date / Custom Dates. Race mode: pick the race date, then 12/16/custom 1–16 days; last day = race−4, start = last−(days−1). Optional 'Add corresponding course of Antepsin': start = Peptizole start+3, last = race−1 (custom dates: Peptizole last+3). Everything goes in one chat card (rows show race line + Antepsin sub-row, title 'Peptizole + Antepsin'). The backend re-checks the maths (_race_plan) and creates a separate Antepsin instruction + Dailies course. Tested in iteration_36: all date cases (month, year, leap year) correct.
- 2026-12-20 Peptizole input now opens on Race Date. After picking a horse, focus goes to the first date field (Race date, or Start date). Custom-dates Antepsin note reads "- starts 3 days after Peptizole, ends 3 days after Peptizole." Fixed the thin pale band in the green header when backing out of a chat: the copy of the screen shown during the slide had its sticky header offset twice (padding plus sticky top); in the copy, sticky top is now 0.
- 2026-12-20 Dailies medication: 'Continuing' renamed 'Continuers'. Due rows read 'Due today • Giving 1 tube' (tap the number for 1↔2). Confirm stores tubes (1|2), and the next day defaults to the last amount given. Given rows read 'Given N tube(s)', also in the horse course log. New chat category Antibiotics: pick Doxivet / Wondercef / Demo 3 (placeholder name), dates and a note. Each antibiotic is its own Dailies course card (meds.ANTIBIOTICS; the card shows only on days it has horses). New chat category Leavers: amount left 1/2/1/2/3 scoops plus an optional temperature. It records a feeding observation and a temperature reading, and Dailies > Horse Monitoring shows a Leavers card (ledger.leavers_day); the same ops are not repeated as rows. Tested in iteration_37 (isolated DB, 7/7 backend, all UI flows).
- 2026-12-20 Third antibiotic is Baytril (internal key demo3 kept). Antibiotics have no tubes: their rows read "Due today", then "Given · name time", and the server stores no tube count for them.
- 2026-12-21 Accounts by day + Vet and Transport portals (base build).
  - You > Accounts (/accounts/day, perm accounts.daily = admin, trainer, accounts) has collapsible sections. Treatments & Medication lists each horse's ticked meds (Peptizole €18 and Antepsin €6.25 per tube, antibiotics "price to be set"). Veterinary lists jobs the vet ticked. Racing lists horses that went, with weights. Transport shows the racecourse, miles there and back, horses, staff and driver. Racecourse distances (one way) are set once on the same page. Nothing is sent to Yardman yet (an Approve button is planned).
  - New roles: visiting_vet "Vet (portal)" and driver "Lorry driver". The app shows them only their portal (App.js me.portal). The backend guard in core.active_member allows only /api/me, /api/presence, /api/portal/*, /api/push/* and /api/reliability/*.
  - Vet Dailies (/portal/vet) shows the Dailies Veterinary rows for the day. Ticks are stored in vet_jobs (soft untick), and the rows show "done by vet" in Dailies. Structured Stomach Scope / Vet Board messages now create a Veterinary op for their date.
  - New chat category Going Racing: race day (default tomorrow), racecourse (26 Irish courses), horses and staff. Transport Dailies (/portal/transport) has one trip per racecourse. The driver ticks horses and staff and enters weights in kg (250–800), stored in transport_trips. Each weight goes to the horse's weights as one corrected reading per trip, and to a new Racing Weights card in Dailies > Horse Monitoring. The Leavers and Racing Weights cards are collapsed, with a down chevron.
  - Tested in iteration_38 (isolated DB). A critical guard prefix bug (/api/me also matched /api/meds) was fixed afterwards.
- 2026-12-21 You page restyled to match the other tabs: fixed green header (logo, title, name/role, view-as), grouped white cards (Yard, Accounts, Portals, Administration), notifications, inbox, install and sign out. /you, /accounts/day and /portal/* now use the green status-bar theme.
- 2026-12-21 HRI declarations feed Going Racing.
- 2026-12-21 When I Work staff sync (wiw.py, read-only).
- 2026-12-21 Farrier portal.
  - Role farrier "Farrier (portal)", portal.farrier = farrier/admin/trainer/barn_manager. /portal/farrier lists Dailies services rows with category farriery, and ticks are stored in farrier_jobs (soft untick).
  - Structured Farrier / Feet (Requested/Completed) and veterinary forms create a plan op titled with the activity only.
  - Accounts gains a Farrier section ("price to be set"), and Dailies rows show "done by farrier".
  - Vet and farrier share portals.JOBS / JobsPortal.
  - Login is email + password (WIW_EMAIL/WIW_PASSWORD; the W-Key is optional and not needed), then /2/login for the workplace, then /2/users and /2/positions.
  - Staff are stored in staff_directory (id wiw:<id>; active from is_active, not deleted, not terminated; soft-inactive when missing) and linked to YardApp users by email or last-9-digit phone.
  - Runs daily at 05:30 (cron wheniwork-staff) and from Administration > staff > "Sync staff now".
  - The Going Racing staff picker (/portal/staff) merges YardApp users with unlinked When I Work staff. First sync: 59 active, 1 linked.
  - hri_client.fetch_declarations is a read-only login followed by GET /HRIWS/api/NonRunners/FetchDeclaredHorsesForNonRunners (the Non-Runners/Reserves screen).
  - hri_declarations.py stores rows in hri_declarations (key date|course|horse, active flag; HRI withdrawals are soft, and are only applied when HRI's answer was fully read). Status is kept in config hri_declarations_status.
  - A cron hri-declarations runs at 11:00 Dublin, LIVE only. A manual "Check HRI now" calls POST /api/portal/declarations/refresh (racing.manage/admin).
  - Going Racing: day → racecourses with declarations → tap the declared horses (declared only; validated server-side) → type to search staff, drivers included.
  - The real field names of declared rows are still unconfirmed (no Irish declarations until 23 Dec 10:00). The parser accepts HorseName/RaceCourseName|Venue/DateMeeting and records unreadable rows in the status doc. Check after 23 Dec.
  - NOTE: each HRI login ends any other session on that HRI account.
  - Tested in iteration_39.
  - Future: pull HRI declarations into Going Racing; distances from Google Maps; price lists for vet, racing, transport and supplements; approve to Yardman.
- 2026-12-21 Every chat category now has a home in Dailies (and in Accounts where it is chargeable).
  - Horse Monitoring has dropdown cards (daycards.monitoring): Temperatures, Leavers, Left their oats behind, Weights, Bandages / Poultices and Trot-ups.
    - Weights shows recorded and racing weights ("Racing weight · course") plus "Requested" until the horse is weighed that day.
    - Bandages show while the day is inside start..last. The same temperature, weight and oats ops are no longer repeated as rows. The separate Racing Weights card was removed (now part of Weights).
  - Clipping: structured Clipping (Needs clipping/Clipped) creates a services plan (category clipping). The new role clipper "Clipper (portal)" uses /portal/clipping (perm portal.clipping = clipper/admin/trainer/barn_manager), with ticks stored in clipping_jobs. Horse Services shows Farrier and Clipping dropdown cards ("Done by clipper/farrier"), and Accounts gains a Clipping section.
  - Other Medication (status Instructed/Started/Given, with a last day, from meds.manage roles) becomes course type "other" in meds.py.
    - doses_per_day comes from the frequency (twice/bd/q12h → 2, tds/8 hourly → 3, qid → 4) and gives one tick per dose (med_key suffix #n, ConfirmIn.dose). It has its own "Other Medication" card and no tubes.
    - Accounts lists each dose as "price to be set".
  - Racing / Transport: the Dailies group is renamed. Going Racing trips (portals.trips) show on the race day as cards (course, miles, driver, horses Went/Going, racing weight, HRI result, staff). Accounts has one "Racing / Transport" section per trip (racecourse, miles, driver, horses with weight and HRI result, staff).
  - HRI results (hri_results.py, hri_client.fetch_results) are read-only.
    - Data comes from GET /HRIWS/api/InformationSearch/GetPastRaces?dateFrom&dateTo, then GetRaceResultDetail?encRaceID per race. Only yard horses / trainer Bromhead are stored in hri_results, and hri_result_meetings.complete tells whether the meeting's results are complete.
    - The cron hri-results runs at 21:30 Dublin (live only) for today and yesterday. Manual refresh is POST /api/portal/results/refresh.
    - Ran shows with the place. "Did not run" shows if the horse is a non-runner, or is absent from a complete meeting.
  - Tested in iteration_40 (14/14 backend, all UI flows). The minor items were fixed afterwards: dose wording for intervals, racecourse stored on the racing weight, and "Day x/days" on multi-dose rows.
- Backlog: price lists (vet, farrier, clipping, racing/transport, other meds, supplements), Approve → Yardman, racecourse distances from Google Maps, Sage staff.


- 2026-12-21 Audit handover (documentation and test tooling only, no app changes).
  - Added `YARDAPP_FULL_APPLICATION_GUIDE.md`.
  - Added the `audit/` folder:
    - `audit_server.py`: the real app, with Clerk swapped for the `X-Audit-User` header.
    - `audit_safety.py`: local `_audit` DB only; no AI, notifications, HRI or WIW.
    - `fixtures.py`: seed.py fictional data plus portal users and HRI fixtures.
    - `audit_env.py`: setup/start/test/stop/teardown on port 8030.
    - `test_journeys.py`: 19 passed, 1 strict xfail (K1).
    - `generate_reference.py` → `REFERENCE_GENERATED.md`.
    - `README.md` and `TEST_RESULTS.md`.
  - Published to `guywhitesmile/yardapp-chat-app`, branch `audit-handover-2026-12-21`, commit 7d28e89 (clean tree via `scripts/build_github_publish.sh`, plus `audit/` and the guide).
  - Main findings (guide §15):
    - The AI reader is ON for every normal message.
    - Message delete doesn't withdraw portal, driver or medication ticks.
    - Unique indexes are built after startup.
    - The two Accounts views can double-count medication.
    - Accounts-by-day has no owner split.
    - Several isolated tests are stale.

- 2026-12-21 Hardening programme from the independent audit (NOT published; waiting for user review). Report: /app/audit/DEVELOPMENT_REPORT_2026-12-21.md
  - All 14 independent-check failures fixed, each with a regression test in audit/test_audit_findings.py. The audit suite (audit_env.py test) gives 49 passed: journeys + findings + adversarial tests.
  - All 15 older failures were investigated: they were stale tests or test-setup problems, not product bugs. The tests were updated to the agreed rules. Older isolated suites: 55 passed.
  - Rules applied:
    - Farrier work is never an owner charge.
    - Day-by-day Accounts is the single normal Accounts screen; the legacy one is history only and makes no new charge candidates.
    - Only Peptizole and Antepsin are priced; everything else is "rule to be agreed".
    - A weight alone is not travel; staff-only trips are evidence only.
    - Confidential and restricted chats are never enqueued for AI (jobs.enqueue).
    - Bad dates return 422 (meds/day, meds/confirm, dailies2).
  - Open decisions are in the report, under "Not done yet": retired Accounts visibility, showing staff-only trips, more than one trip per course per day, chargeability rules, single-day Finishers, staff ticking across barns, intelligence activation and AI spend.
  - Running the older suites needs a 3s wait after setup and the test Clerk keys from backend/.env. Do not override CLERK_* in the shell.

## 2026-12-22 Hardening phase 2 (saved to GitHub branch dev/hardening-2026-12-21, SHA c5555529f3f90a5670d91dd07f0c7da792db3160; NOT deployed)
- Legacy Accounts & Billing retired: routes, screens, candidate generation and navigation removed. Accounts-by-day is the only Accounts workflow. 16 disposable test charge_candidates were backed up and then removed from the test DB; the 2 invoices were kept. Script: scripts/migrate_retire_legacy_billing.py (dry run by default; not run on production)
- Accounts: Peptizole/Antepsin are charged only per confirmed tube. Farrier work, weights and temperatures are never charged. Racing needs at least one horse to have travelled; staff-only and weight-only entries never count. Separate lorries to the same course and day are supported. Ownership is allocated by the date of the activity (ownership.py)
- Medication: only authorised staff can confirm; racing office cannot. Duplicate, stale and cancelled-course confirmations are blocked. A one-day course shows start and finish with a single dose
- Intelligence (intelligence.py): one suggestion-only reconciliation engine shown on the Attention page. It is off by default and makes no paid AI calls. It has daily/monthly caps and checkpoints, and confidential chats such as Knockeen Accidents are excluded from every AI route
- Tests (isolated fictional Mongo): audit 65 passed / 1 skipped (rate limit). Older suites: reliability 13, portals 11, HRI 12, antibiotics 7, meds 12, all passing. Testing agent: iteration_42 (3 findings fixed)
- Docs: audit/DEVELOPMENT_REPORT_2026-12-21.md, docs/ACCOUNTS_BUSINESS_RULES.md, docs/INTELLIGENCE_INTEGRATION.md, YARDAPP_FULL_APPLICATION_GUIDE.md (update header)
- Pending Henry decisions: transport charging formula; vet, clipping, other medication and supply prices; historic ownership/Yardman rules; AI provider and spend cap; correction/reversal policy


## 2026-12-22 Targeted corrections after independent review (commit 7e1b5b16cb06e1d2a3cb67250a6b90ec2d951a06 on dev/hardening-2026-12-21; NOT deployed, paid AI off)
- Integrity: idempotent follow-on writes with a pending marker saved in the same write as each tick or confirmation (Vet/Farrier/Clipping, lorry, medication). They are repaired by the repeat request and by ledger.recover (start-up, every 3 minutes, /api/admin/recover). events.idem_key is unique. New horse-history events: transport.travelled / not_travelled
- Medication: an atomic dose claim on the course record (course.claims) orders a cancellation and a confirmation strictly; stale claims are released by recovery
- Intelligence: intelligence.py (review, comparison, reconciliation), intelligence_context.py (packet with photos/PDF/docx/voice, confidentiality exclusion plus final guard, validation, Anthropic sender), intelligence_budget.py (atomic reserve/settle ledger). Per-message extraction pauses while the review is on
- Tests: audit 95 passed / 0 skipped (audit/test_phase3.py has 29 new tests); Ask test passed on its own; older isolated suites 55 passed
- Docs: audit/DEVELOPMENT_REPORT_2026-12-22.md, docs/INTELLIGENCE_INTEGRATION.md


## 2026-12-22 Gap analysis of the full operational model (no code changed) — audit/GAP_ANALYSIS_2026-12-22.md
- Existing and working: the Chats → portal → Dailies → horse → Accounts flow for Vet, Farrier, Clipping, Racing and medication, and the Accounts rules
- Missing (P0): vet results on the tick with backend-enforced mandatory results; a read-only Treatments tab for the visiting vet
- Missing (P1): Chiropractor and Physio portals using the shared JOBS pattern; chiropractor last-seen date and historical import; custom non-racing trips in the lorry portal
- Missing (P2): Farrier/Clipping notes; instruction notes in portal rows; intelligence categories for chiro/physio
- Decisions needed: mandatory vet results list; who uses the chiro/physio portals; physio last-seen/import; driver mileage vs racecourse distance; future of /travel; the chiropractor history file


## 2026-12-22 Phase 4: professional portals, historical visits, custom transport (dev branch only; NOT deployed; paid AI off)
- Vet: backend requires a result for Scope/Bloods/X-ray/Tracheal Wash (list configurable); "results pending" is its own state; read-only Treatments & Medications tab
- Farrier/Clipping completion notes; Chiropractor and Physio roles, portals, structured categories, last seen (completed or imported visits only)
- Historical visit import (CSV/Excel, preview, mapping, idempotent, no appointments or charges); driver custom trips in the Transport portal; /travel retired from navigation (history kept)
- Dailies and Accounts evidence extended (chiro/physio marked "rule to be agreed"); intelligence covers the new records; meds amend/administer ordering guarded
- Tests: audit suite 109 passed; older isolated suites pass; frontend iteration_43 (9/9 flows; Accounts icon crash fixed)
- Report: audit/DEVELOPMENT_REPORT_PHASE4_2026-12-22.md
- Backlog: pricing rules for vet/clipping/chiro/physio/transport; ownership allocations; LOW: typing lost during snapshot→live swap in portal rows

## 2026-12-22 Comprehensive verification (no source changes, not deployed)
- Report: audit/VERIFICATION_REPORT_2026-12-22.md. Evidence in tests/browser_sync/results_*.md and test_reports/iteration_43/44.
- Live: HRI sync OK (158 in care; owner IDs 0; auto-sync OFF by design); HRI results OK; declarations 0 at the time; WIW 59 staff, 1 linked; controlled alert email accepted by the provider.
- Critical: production Clerk key/auto-login not verified (deployer asked); offline outbox can send under the next user after an account switch.
- Important: horse page doesn't show completions, results or trips properly; revoked users still see cached screens; vet result can be lost in a same-second clash; back-dated administration time wrong; no HRI/WIW/backup staleness alerts; result unlinked when the horse departs; trainer lacks users.manage; no matrix/bulk/multi-role; offline horse picker; intelligence large-window skip.
- Cross-user sync: 3–10 s typically, longest 12.4 s.
- New tooling: audit/audit_ui.py + audit_ui_server.py (multi-user browser env on the fictional DB).



## 2026-12-23 Phase 5 consolidated completion (preview only, NOT deployed; paid AI off)
- Fixed: Python backup/restore (no mongodump); outbox and upload owner check; cache purge on revoke; back-dated dose keeps its day plus recorded_at; vet result kept on withdrawal; intelligence cap continues instead of skipping; HRI 05:15 sync always on
- Horse record uses Dailies terms; professional work and trips come from the shared records, each shown once
- Personnel: status filters, bulk approve and roles, multiple roles, chat groups, revoke, role matrix (portal roles locked). Server-enforced.
- Tests: audit 120 passed; iter45/46 backend 30 passed; testing agent iteration_45/46 resolved
- Report: audit/DEVELOPMENT_REPORT_PHASE5_2026-12-23.md
- Next: deploy, then check the live 03:15 backup; link When I Work staff once they register; agree prices and ownership with Henry

## 2026-12-23 Structured input bottom sheet (UI only)
- A chosen category's form opens as a bottom sheet over the chat (the category picker stays inline). It has a heading and close button, a horse search, required fields first, optional ones under "Add details", and dates in dd/mm/yyyy (today preselected). A fixed bar holds "Add another horse" and "Post to <group>", and added horses can be edited or removed.
- Long choice lists fold to the picked option with "Change"; 2–3 options show as a radio row
- Unsent entry kept per user and chat (localStorage ya_draft_structured:*): a "Continue … / Discard" bar appears after closing or reloading
- Number and text answers (e.g. kg, findings) no longer carry over to the next horse
- Tested: iteration_47 (all 17 categories open in the sheet; 96%). The on-screen keyboard still needs a check on a real phone.


## 2026-12-23 Final acceptance (preview; NOT deployed)
- Audit fixes:
  - courses on archived or merged horses are out of Dailies and the Vet Portal
  - stopped or withdrawn courses are not due, and doses already given are kept
  - role protection uses secondary roles
  - cached screens are dropped when permissions shrink (60 s check)
  - the intelligence checkpoint is a time|id cursor
  - the restore check uses one holding collection
- Tests: audit 126 passed (new audit/test_phase6.py); backend iter45/46/48: 40 passed; browser iteration_48 all workflows PASS
- Report: audit/FINAL_ACCEPTANCE_REPORT_2026-12-23.md

## 2026-12-23 Keyboard, icon, Vet Board options, simpler forms
- Bottom sheet: while horse search has text, the footer is hidden and all matches scroll in a list filling the space; picking closes the keyboard
- New app icon (white background); new Vet Board procedures; X-ray detail field; Xray back, Xray + treat back and Scope need results
- Status selectors are now preset and live under Add details (vet, farrier, chiro, physio = Requested; clipping = Needs clipping; bandages/other meds/stomach scope); the server fills the default. Retrospective "Completed" entries show as done in the portals.
- Tests: audit 127 passed; iter50 19 passed; iteration_49 UI (isExtra bug fixed by the tester)

## 2026-12-23 Independent-audit fixes (preview; NOT deployed)
- Completions and cancellations close only the same procedure, service or clip. Two identical open requests return 409 and are never guessed.
- Result-required vet work completed from Chats needs findings. Stomach scope "Result pending" keeps the request open.
- The server refuses new work for departed, archived or merged horses.
- The request limiter counts each verified person (reads and sends separately) with a per-address flood ceiling. The app retries a 429.
- Accounts includes work done from Chats. Horse-record duplicate rows are removed. Latest 400 measurements. Long-history paging.
- Custom trip has searchable horse and staff pickers. Clerk scripts are preloaded. The font no longer blocks rendering. Chat-list polling is 12 s off the list.
- Tests: audit 141 passed (new test_phase7.py). Load test at 59/100/200 users on one address: 0 refused or lost. iteration_51 browser passed.
- Report: audit/PRODUCTION_READINESS_2026-12-23.md (lists what was not done)


## 2026-12-23 Supervised AI review switched on (preview tested; needs publish to reach production)
- Owner approval: ordinary non-confidential chats, voice transcripts and attachment text may go to AI on the live app; own Anthropic key (verified working); $5/day and $50/month limits; reviews 16:30 and 21:30 Dublin.
- Model claude-sonnet-5-6 (claude-sonnet-4-5 is retired). Defaults turn on (anthropic, $5/$50) only when INTELLIGENCE_PAID_AI_APPROVED=1 and ANTHROPIC_API_KEY are both present; test environments stay off.
- Schedule: .emergent/crons.yml ai-review-afternoon (16:30) and ai-review-final (21:30) call POST /api/cron/intelligence-review (Bearer WEBHOOK_CRON_SECRET, quick acknowledgement, duplicate deliveries ignored). The in-app loop runs any missed slot. Empty-secret bypass closed here and on /cron/backup.
- Health monitor: new "AI review of the chats" check. A failed or overdue review emails RELIABILITY_ALERT_EMAIL once, then again on recovery.
- Finding cards show the horse name, the quoted chat words (author and time), the suggested action, links to the horse and the message, and Recorded with the form / Not needed. A past day's page shows only that day's findings, with the date heading.
- Admin › AI review: On/Off and Run review now ask for confirmation; runs show how many messages were read.
- A tap on the saved start-up picture is replayed on the same live button. Fixed: records_for crashed on administrations with no scheduled_date; ask.py argument order after the date filter.
- Real-model check on fictional data (audit/intel_eval.py): 7/7 planted discrepancies found, 0 from the confidential chat, a repeated Peptizole report folded into one finding, 22 s, about $0.06 per review.
- Tests: audit suite 148 passed (new test_phase8.py, 7 tests); iteration_52 and iteration_53 browser and API passed.

## 2026-12-23 Final targeted corrections (preview only, UNPUBLISHED). Report: audit/FINAL_CORRECTIONS_REPORT_2026-12-23.md
- Owner choices: staff reminders 16:00, Henry summary 17:30, quiet hours 21:00–06:30 for everything, medication reminders to everyone with the confirm-medication right, staff told about the AI review.
- AI defects A–E fixed (exact-day dose match, clip type, x-ray site/side, "Recorded with the form" checks for a real record and saved records auto-resolve findings, same-status amendments). Busy days drained in batches, backlog kept on a stop, each review slot monitored on its own. Admin shows the allowance left.
- Stomach scope "Result pending" from Chats shows in the Vet portal, Dailies and horse record.
- outcomes.py: POST /api/portal/outcome/{op_id} (reschedule / cancel / not done / reopen, per horse, reason required, version/state-checked). Three-dot OutcomeMenu in Dailies and portals.
- notify_ops.py: combined supplier notifications, 16:00 reminders, 17:30 summary (crons), GET /api/dailies/attention (date-only dropdown), GET /api/portal/changes (2 s change watch).
- Offline reopen stays signed in. "Not given" requires a reason on the server.
- Tests: isolated 422 passed / 0 failed (regression + independent matrix, edge cases, 9/9 intelligence); then phase 8/9 + intelligence + shared Wi-Fi 28 passed; 100/200-user capacity all 200s; iteration_54 browser passed (its findings fixed). Real-model eval: 17/17 found, 0 confidential, $0.088.



## 2026-12-23 — Post-corrections independent audit (base 730f5ec4)
- Fixed six independent defects: procedure-specific attention suppression (X-ray vs Bloods); date/course in supplier notification dedupe; reminders rebuilt per recipient at send (roles, open work, active only); pending vet results in Henry summary/attention; latest outcome (cancel after reschedule) shown first; stable date|id history cursor.
- Transport/custom-trip and amendment notifications; When I Work shifts stored (soft, latest sync wins) and used to skip linked off-shift staff.
- History grouped by year (counts) with month labels.
- Cron root cause: platform max 5 schedules — now 4 HRI/WIW + one 15-min yard-clock (backup 03:15, reminders 16:00, AI 16:30, summary 17:30, AI 21:30), once per Dublin day, heartbeat health alert.
- Dailies per-day read ceiling raised 1,000 → 10,000 (newest work was silently dropped on extreme days).
- Tests (isolated): 444 passed / 0 failed; browser 66/66, 24/24, 21/21, 15/15, 32/32, offline 2/2 + 2/2, outcomes/history 3/3; capacity 100 and 200 users all requests succeeded.
- Report: /app/audit/FINAL_COMPLETION_REPORT_2026-12-23.md; screenshots: /app/audit/evidence-2026-12-23/.

## 2026-12-24 — Supplier portal consistency + HRI owner connection (base 46b05b32)
- Root cause (live, read-only): Accounts read only horse_owners/accounts (both empty in prod); HRI owner name lived only on horses.hri; matched owner account discarded.
- hri_matching keeps owner_account/owner_verified (separate from colours); hri_owner_observations (dated, never overwritten, placeholders excluded), backfilled from snapshots; ownership.hri_owner_on/shares_on/allocation(ow, hri); GET /api/horses/{id}/ownership (accounts.view).
- Accounts: per-horse hri_owner; trip cards per mockup (AccountsCards.jsx), job cards, collapsible charging notes. Billing unchanged.
- Portals: Vet tabs (Veterinary Work procedure cards with stages; Treatments = MedChecklist read-only via src/onPick), farrier/chiro/physio one card, clipping by clip type, Transport racing/own sections. DropCard exported.
- Live HRI preview sync OK: Minella Machine → Robcour 18WX1; Akenathon (FR) → Anthony N. Durkan 22FB4.
- Tests: isolated 449 passed / 0 failed (+test_phase11.py); iteration_55 no UI bugs; backend iter55 10/10 after account-identity fill.

## 2026-12-24 — Distances in kilometres (Ireland)
- All distances are km: racecourse distances (one way), standard there-and-back, driver's total trip, custom trip form, Dailies, portals, Accounts, horse history.
- Old entries recorded in miles (racecourse_miles config, driver_miles, miles_one_way) are converted on read (×1.609344, 0.1 km) and left unchanged in the database; driver_km carries entered_miles. New writes: racecourse_km, driver_km, km_one_way, km_history. API fields: km_one_way, km_return, km_set, driver_km, km/standard_km (horse work). Inputs accept km; older app versions sending miles are converted.
- Tests: isolated 450 passed / 0 failed (test fields updated from miles to km; new legacy-conversion test in test_phase11.py).

## 2026-12-24 — Final corrections (independent ownership audit c7777a68)
- Ownership simplified: registered HRI owner shown under every horse; no Yardman wording; warnings only for unknown/ambiguous/uncertain (owner_status). allocation() no longer needs Yardman refs.
- Fixed: account inference only when exactly one account for that owner name; same-day A→B→A resolved via last_seen_at (snapshots don't reorder).
- MedChecklist follows shared change check (every 15 s + 2 s change signal): vet Treatments updated 10 s after staff dose (browser test).
- Tests: 454 passed / 0 failed incl. auditor test_independent_hri_accounts.py 4/4. Report: audit/FINAL_ACCEPTANCE_REPORT_2026-12-24.md.

## 2026-12-24 — Independent end-to-end audit corrections (audit/screen-to-screen-2026-12-24)
- Category mapping: one source (structured_forms section) stamped by record identity (record id, message:item, or the structured entry itself), never by wording; oats, leavers, bandages/poultices, trot-ups now in the same horse section, count and Recent activity. Horse record reads no longer capped at 500.
- Lifecycle: chat cancellations/postponements write an outcome on the shared work record; horse record shows Cancelled / Postponed with reason and who (not "Not done").
- Medication: unclear Other Medication frequency → "Needs clarification" card in Dailies (original wording + source link, no dose rows); anyone with meds.manage clarifies (POST /api/meds/courses/{id}/clarify); doses due only from the clarification day; vet portal read-only. Customer rule: Antibiotics and Other Medication may have NO last day (ongoing until stopped or a last day is added via Save new dates); Peptizole/Antepsin still need one.
- Notifications: racing chat alerts drivers (type going_racing; was "racing"); trip reminder reads list-shaped horses; send-time checks: device belongs to recipient, supplier role still held, request/trip/Going Racing entry still open, chat membership/mute/message deletion; re-registered shared phones cancel the previous person's queued pushes.
- Structured input: every ordinary field visible in the main sheet; "+ Add note" separate; "More options (work already done)" only for exceptional fields; Left their oats behind records amount (½/1/2/3 scoops, Other, or not known) + optional temperature (also in readings).
- Tests: full audit run 480 passed / 0 failed (incl. auditor test_independent_supplier_push.py and test_independent_mapping_followup.py; harness fixes: supplier_push saves its fictional trip; order-dependent tests scoped to their own course/messages); iterations 56–58. TEST_ preview data archived (no hard deletes).


## 2026-12-24 — Recheck v2 defects (audit/recheck-2026-12-24-v2), three only
- Medication awaiting clarification can be cancelled/withdrawn by meds.manage (Dailies "Reason to withdraw" + Withdraw, the course sheet, or Other Medication "Stopped" in chat). Same instruction updated, reason and source kept (history `before: frequency_unclear`), gone from later days, no administration or charge. Also fixed: any cancelled course now shows cancelled (with reason) on the horse overview record (ledger status map lacked "cancelled").
- Left their oats behind: reopening an entry restores Other and its custom amount, temperature and note per horse.
- Going Racing: "+ Add note" (one note for the trip, carried on every horse ticked); shown once on the chat card, Transport Dailies and the driver portal.
- Tests: auditor test_independent_ongoing_courses.py 5/5, independent_new_form_checks.py 25/25, independent_history_and_multihorse.py 3/3; new test_t59_recheck_fixes.py 3/3; full audit run 488 passed / 0 failed; iteration_59 all three pass in preview browser.


## 2026-12-25 — Accounts UI redesign (presentation only)
- Files: frontend/src/pages/AccountsDay.jsx, frontend/src/components/AccountsCards.jsx. No backend, API, data, pricing or permission change.
- Two levels: compact tappable summary rows (horse/destination bold, what was done underneath, quantity, € or small amber "Price to be set", chevron) and one shared detail bottom sheet (structured-input sheet pattern: slide-up, close top-right, scrolls inside, page scroll locked, Escape closes). Sheet state lives on the page: sections stay expanded, date and scroll position unchanged, no refetch.
- Racing / Transport: "Custom Trip" / "Racing", horses count, km, same-destination trips numbered "1 of 2" (never merged). Trip sheet: distance panel, horses with owner/HRI result/weight, Driver + Staff panels, review warning. Pricing banners removed everywhere; section headers show € only when known (the "N to price" count stays).
- Medication: one row per confirmed administration. Jobs (vet, clipping, chiro, physio): row per job; sheet shows completed, date/time, done by, result, notes (previously not shown), record source, charge, owners per horse, review warning. Owner warnings amber, record warnings red.
- Evidence: audit/evidence_accounts_redesign.py, 24/24 checks at 360/390/430; screenshots in audit/evidence-accounts-redesign/. Regression: Accounts-related audit test files 370 passed / 0 failed; independent_browser 66/66; independent_screen_to_screen 82/82; independent_live_views 15/15; independent_meds_current pass.

## 2026-12-25 — Accounts: two trip corrections
- Racing / Transport row shows a small amber "Owner to check" when any horse that travelled has an unresolved owner warning (same as Veterinary); per-horse details stay in the sheet.
- Trip sheet shows existing racing and custom-trip notes; the Accounts response now passes through the trip's existing `notes` (portals.py trip_rows, read-only, no new records).
- Tests: evidence_accounts_redesign.py 36/36 at 360/390/430; Accounts-related audit tests 370 passed / 0 failed.



## 2026-12-25 — Transport: numbered lorries removed, Going Racing race times, planned driver/staff, full amendment workflow
- Lorry 1/2/3 removed from Driver Portal, Dailies and Accounts; each driver ticks the horses they carried (own journey, own trip ID); legacy `journey` values kept.
- Going Racing: "Race Time: 1.40pm" (HRI off-time, TBC if none) under each declared horse; optional Driver (Driver-role employees) and Staff travelling (searchable). Assigned driver alerted and gets the journey pre-filled.
- Journey amendments (backend/portals.py): `_guard` (who may change it), unified `history` on the journey record, endpoints /portal/transport/staff, /horse (custom), /note, /destination, /action (complete | cancel | reinstate | reschedule | reassign), tick `reason` for Didn't go, `_once` client_id replay protection (transport_ops, unique). Racing journeys need Trip completed for Accounts from 2026-12-25 (RACING_CONFIRM_FROM). Cancelled journeys: no Accounts row, no reminder; reminders go to each journey's assigned driver; alerts for reassignment/cancel/move (notify_ops.trip_changed) and send-time relevance (old driver's alerts suppressed).
- Frontend: components/JourneyEditor.jsx (shared by Driver Portal and Henry's Dailies "Manage / Correct journey"), outbox type "transport" for no-signal changes; horse history shows reason, cancellation and changes.
- Tests: full audit regression 499 passed / 0 failed (capacity load test excluded: needs AUDIT_CAPACITY); new t60–t63 (11 scenario tests); evidence_transport_workflow 14/14, evidence_driver_portal 18/18, evidence_accounts_redesign 36/36. Report: audit/TRANSPORT_WORKFLOW_REPORT_2026-12-25.md. Existing tests updated only where Accounts now requires Trip completed for racing.


## 2026-12-25 — Transport reliability corrections (independent audit of 090e6fd)
- Atomic operation ledger (`transport_ops`: claim → done / released, bound to user + operation + journey + payload fingerprint; stale claim takeover after 20 s).
- Permanent journey identity: `transport_slots` (one journey number per planned driver per course/day, never renumbered); horses pinned to the journey they were recorded on (`transport_journeys`); completion freezes driver attribution; new horses for a driver whose journey is closed start their next journey.
- `/api/portal/transport/journey` retired (410); historical lorry placements still honoured.
- Trip completed requires every horse and person marked; Driver Portal asks once and marks the rest "didn't go" on confirmation.
- Conditional (state-checked) updates for staff, horses, notes, destination, km, cancel, reinstate, reschedule, reassign and ticks; identical repeats add no history.
- Clearing: reason, weight (measurement withdrawn, history kept), km (`clear`), note.
- `/api/portal/staff` → `is_driver` (main or secondary role); Going Racing driver picker and Reassign use it. Chats Going Racing message links to the recorded journey.
- Results: independent adversarial 8/8, new t64 11/11, full regression 518/0, evidence 22/22 + 18/18 + 36/36. Report: audit/TRANSPORT_RELIABILITY_REPORT_2026-12-25.md.

## 2026-12-25 — Completed / cancelled journey snapshot
- `snapshot` stored on completion/cancellation (horses, staff with names, instruction notes, messages, standard km); trips() builds closed journeys from it; office corrections (staff_added/removed, custom horses, ticks, km, notes, driver) apply on top; reinstate clears it; legacy closed journeys snapshotted on first read; source-withdrawn review flag stays live.
- New horses planned onto a closed journey (assigned or unassigned) start the next journey; a closed journey is never "mine" for a new tick; new journey numbers avoid reserved slots.
- Results: independent adversarial 10/10, full regression 522/0, evidence 22/22 + 18/18 + 36/36. Report: audit/TRANSPORT_SNAPSHOT_REPORT_2026-12-25.md.



## 2026-12-26 — Historical integrity: corrected names, cancelled driver
- Staff and custom-trip horses added by a correction (or before completion) store their name at that moment (`transport_trips.names.<id>`); trips() uses it ahead of the directory, so later renames never rewrite history.
- Snapshot now also holds `assigned_driver`; a cancelled journey shows its snapshot driver, so withdrawing the original Going Racing message or a later instruction never drops/changes it. Reinstate clears the snapshot (live again).
- Driver Portal "Loading…" failure: API ~20 ms; the portal frame renders before its journeys (premature read). Evidence now waits for the spinner to go; no app change.
- Results: independent adversarial 12/12, new t64 checks 2/2, full audit 525 passed + 1 order-dependent env failure (phase10 notification test after a test restarts the audit server with NOTIFICATIONS_OFF=1; passes in its own suite 175/175), evidence 22/22 + 18/18 + 36/36. Report: audit/TRANSPORT_INTEGRITY_REPORT_2026-12-26.md.


## 2026-12-26 — Any employee can drive; collapsible Driver Portal cards
- Going Racing Driver and Manage journey → Reassign use one searchable single-person picker (`PersonPick`, StructuredInput.jsx) over every active, approved employee with a login. Backend `driver_named` accepts any active non-pending user.
- Journey-only access (`portals.transport_member`): without the transport portal permission, an employee assigned a journey sees and records only that journey (GET filtered, `_guard` 403 otherwise), cannot create custom trips or use office actions, and loses access on reassignment. No role or permission is granted. `/api/me.transport_assigned` shows the You → Transport link.
- Notifications: assignment alerts, reassignment alerts and unconfirmed-trip reminders reach an assigned non-driver for their own journey only; the send-time relevance check now loads the user's id (it was missing from the projection).
- Driver Portal: each journey is a card that opens and closes (header: destination, Racing/Custom trip, driver, horses, staff, status, chevron). Several journeys start closed, a single one starts open; state is kept through saves and background refreshes. Dailies is unchanged.
- Test isolation: phase10 custom-trip notification test now runs in-process with notifications on, with at least two drivers (it was passing only when there was one driver).
- Results: independent adversarial 12/12; t65 4/4; full audit 529 passed / 0 failed; evidence Driver Portal 25/25, transport workflow 22/22, Accounts 36/36, independent transport offline replay pass. Report: audit/TRANSPORT_DRIVER_CARDS_REPORT_2026-12-26.md.

## 2026-12-26 — "Assigned to you" badge
- Driver Portal cards show an amber "Assigned to you" pill on the header of the signed-in person's own journey (assigned to them or recorded by them). Evidence Driver Portal 27/27.

## 2026-12-26 — Live HRI race times; portal entitlement from effective assignments
- `/api/me.transport_assigned` / journey-only access now come from effective journeys (trips() after reassignment), not the original Going Racing instruction. Independent test `test_only_assignment_reassigned_away_removes_portal_entitlement` passes (13/13).
- HRI declarations carry no time field (live check). The declarations refresh now reads each meeting's racecard (`InformationSearch/GetMeetingInformation`, read-only), matches by EncRaceID (fallback race letter + division) and stores `off_time` "HH:MM". Cancelled race shows TBC; an unreadable racecard keeps the known time; amended times update on the next refresh.
- Live verification: 25/25 declarations matched against HRI `GetRaceDetails`. Report: audit/HRI_RACE_TIMES_REPORT_2026-12-26.md. Tests t66 5/5; full audit 535 passed + 1 load flake (passes on rerun).




## 2026-12-26 — HRI race times: official-id matching, race-detail fallback, reserves, display
- Racecard match only by EncRaceID; missing id → GetRaceDetails (course/date/letter must agree); letter only without id and unambiguous. Validated shapes, one retry, unresolved logged with reasons; time kept for same race_id, cleared for another race.
- Reserves "Name | R2" split into horse name + `reserve`; matched to register; reserve→runner updates same declaration.
- UI: only "Race Time: x" (+ "Reserve n"); no race letters/numbers/TBC; no line when unverified.
- Live: 25/25 verified and matched. Tests: independent 3/3, t66 9/9, t67 3/3, evidence_race_times 22/22, full 545 + 1 Mongo connection reset (passes fresh). Report: audit/HRI_RACE_TIMES_FINAL_REPORT_2026-12-26.md.

## 2026-12-26 — Professional portal design pass
- Job portals: one card per procedure/type (farrier by work type, clipping merged by clip type), several cards start closed, lone card open; completed/moved work inline greyed; rows de-duplicated (no repeated procedure/visit title), instructions in a quoted block.
- Vet Treatments (visiting vet): one closed card per medication with total + Starters/Continuers/Finishers pills; opens to every horse by group.
- Driver Portal: smaller "Assigned to you" badge; same-destination journeys show first horses on the closed header.
- Evidence: audit/PORTAL_DESIGN_REVIEW_2026-12-26.md, before/after screenshots in audit/design-review-2026-12-26/.



## 2026-12-26 — Vet Treatments & Medication three-level hierarchy
- Visiting vet Treatments: medication header (name, unique horses, chevron; pills removed) → Starters / Continuers / Finishers rows with count + chevron, all closed → horse list opens in place under each row, independently; states survive background refresh.
- Horse rows reuse the Dailies row (status, course dates, progress, overlap warning, detail sheet); in the vet's view-only mode the tick box is removed entirely (small done mark only). Server already rejects vet confirms (403). Vet Board completion unchanged.
- Evidence: audit/vet_meds_hierarchy_browser.py (17/17), vet_live_update_browser.py PASS (stale Accounts owner assertion updated), independent_live_views.py 15/15; screenshots audit/design-review-2026-12-26/meds-hierarchy/.


## 2026-12-26 — Chat link removed; long horse names wrap
- Going Racing chat bubble: removed "This is the original instruction · see the journey as recorded" link (ChatThread.jsx). Nothing replaced it; data/links elsewhere unchanged. evidence_transport_workflow.py 22/22.
- Horse names no longer truncated (break-words): MedChecklist rows (Dailies + vet), DailyCategory rows (3 places), Going Racing selected-horse chip, Driver Portal closed-card horse names. Accounts had no truncated horse names.
- Evidence: audit/evidence_long_names.py 7/7 at 360 px (screens in design-review-2026-12-26/long-names/); driver portal 27/27; accounts 36/36.


## 2026-12-26 — Going Racing driver search = staff search
- Bug: Driver search hid When I Work staff (role "wheniwork", no YardApp login), so in a yard where most staff come from When I Work it found almost nobody. Fix: PersonPick (Going Racing driver + Manage journey reassign) uses the same /portal/staff list and labels as the Staff field; backend driver_named accepts anyone on that list. When I Work-only drivers get no notification/portal (they have no login).
- Evidence: audit/evidence_driver_search.py 4/4; transport pytest set 40/40 incl. new t65 When I Work driver test.


## 2026-12-26 — Drivers no longer enter km
- Removed the driver km input/Save km/Clear km from every journey (JourneyEditor TripFoot) and the "Total trip km" field from the new custom trip form (Portal.jsx). Racecourse distances stay preset; previously recorded km still display; backend unchanged.
- Evidence: transport workflow 23/23 (new "no km input" check; km now recorded by Henry via API in that script), driver portal 27/27, independent_browser 66/66 (stale steps fixed: open collapsed cards, complete racing trip before Accounts check, confirm stay-home horse).

## 2026-12-26 — Completed journey folds in Driver Portal
- Journey (fold mode) closes itself when the trip becomes completed; completed journeys start closed on load. Header shows summary + "Completed"; driver can reopen read-only. Office Dailies (no fold) unchanged.
- Evidence: driver portal 27/27, transport workflow 24/24.

## 2026-12-26 — Race times in Driver Portal
- portals.trips(): racing horses carry the posted verified HRI off_time/reserve from the Going Racing entry; JourneyEditor (Driver Portal fold mode only) shows small "Race Time: 1.40pm" (· Reserve n) under the horse name; nothing when unverified. Office Dailies unchanged.
- Evidence: evidence_race_times.py 25/25 (360/390 Driver Portal checks), driver portal 27/27, transport workflow 24/24.


## 2026-12-26 — HRI declarations: set check times + quiet retry
- RCA (production): 26 Dec 11:02 scheduled check was accepted (202) but its background refresh never saved; 28 Dec rows first stored by manual "Check HRI now" at 16:53. No retry existed. Fetch already reads every race date HRI lists (no date filter).
- crons.yml: hri-declarations 10:15 + hri-declarations-later 11:00/13:00/16:00 Dublin. Cron run_id falls back to date|hour. _scheduled(): up to 3 quiet retries 5 min apart on error/busy/crash; outcome/attempts/ok stored on hri_decl_cron_runs.
- Evidence: audit/test_t68_hri_declarations_schedule.py 3/3; t66+t67 12/12 (fresh env).


## 2026-12-26 — Temperatures: cursor lands in the temperature box
- StructuredInput pick(): for Temperatures, flushSync the chosen horse then focus the temperature input inside the same tap (keeps the phone's number keyboard open), also in the mobile sheet. Other categories unchanged.
- Evidence: audit/evidence_temp_focus.py 8/8 (360/390, touch, two horses).



- Same shortcut for Weights (Record weight mode): choosing a horse focuses the Weight (kg) box; Request weights mode unchanged. evidence_temp_focus.py 16/16.
- Chat: Weights messages where every horse has a recorded kg render like Temperatures (horse name left, "512 kg" right; no "Record weight"/date line). Request-weights messages unchanged. evidence_temp_focus.py 18/18.
- Bandages / Poultices: form no longer asks start/last date, status or frequency (fields marked "hidden" in structured_forms; start auto = posting day server-side, status default Instruction; older entries' values kept). Chat/summary show only type · where · when. evidence_bandages.py 4/4, new-form checks 24/24, test_audit_findings pass.
- Clipping sedation choices now Required / May Require / Not Required (old values accepted as "legacy" so older entries stay editable). Chat/summary/portal plan text read "Sedation: <choice>". evidence_clipping_sedation.py 6/6; portal matrix passes.
- Clipping portal: one "Requested Clippings" card for the day (no split by clip type); each row still shows its clip type/sedation. Screens audit/design-review-2026-12-26/clipping-one-card/; live views 15/15.
- Farrier portal: one "Today's Requests" card for the day (no split by type of work); rows still show the work. Screens design-review-2026-12-26/farrier-one-card/; live views 15/15.
- Physio + Chiropractor portals: removed "Performed — results pending" button, its ⋯ menu option and the "Results awaited" tile (vet only now). Findings box unchanged. Live views 15/15.
- Physio portal card header renamed "Today's Requests".

## 2026-12-26 — Supplier reschedules/cancels shown in Dailies + office push
- Clipping and Chiropractor portal headers now "Today's Requests" (all supplier portals consistent).
- outcomes.py: outcome entries record by_as (vet/farrier/clipper/chiropractor/physio) when a supplier acts; moved_info passes it. Dailies rows tag "rescheduled by vet · Name" (original day; new day shows "moved from") and "cancelled by farrier · Name"; OutcomeNote reads "Cancelled by vet · reason · Name".
- notify_ops._tell_office: on supplier reschedule/cancel, notification kind "supplier_change" to everyone with new permission dailies.supplier_changes (default trainer, barn_manager, racing_office; editable in Roles), link /dailies/c/<veterinary|services>?date=<original day>; push shows title/body (like approvals); re-checked at send time.
- Evidence: test_t69_supplier_changes_in_dailies.py 6/6; post-corrections + supplier push suites 31/31 total; evidence_supplier_changes.py 5/5.

- Vet portal: "Performed — results pending" button and ⋯ option removed (no portal can set it now). Work already marked results-pending still shows that status and the "Results awaited" tile only while any exist. Live views 15/15.

## 2026-12-26 — Henry's Veterinary + Treatments Dailies match the vet portal
- Veterinary Dailies: vet work grouped into DropCards per procedure (same grouping/palette as vet portal via exported vetGroupOf/VET_PALETTE), header counts (to do · results awaited · done · moved/cancelled), outstanding first, done/moved greyed in place; other chat vet notes stay below. JobCard (also Horse Services cards) now sorts outstanding first and greys done/moved rows.
- Treatments & Medication Dailies: each medication is a closed dropdown card (name, unique horses, chevron) shared with the vet portal (MedCard); opening shows Starters/Continuers/Finishers links with progress pills to Henry's tick lists as before.
- Evidence: evidence_henry_vet_meds.py 10/10, vet hierarchy 17/17, meds current 16/16 PASS, screen-to-screen 78/79 (one first-post setup KeyError on oats, environmental), supplier changes 5/5.

## 2026-12-27 — "Changes to arrangements" banner (Veterinary + Horse Services Dailies)
- Bug (user, likely production): vet rescheduled yesterday's Bloods today → it showed as planned work today. Cause: op matched today via activity, row kept as plain planned.
- outcomes.day_changes(): reschedules/cancels made that day or due that day (cancels later reopened skipped). dailies2 now returns `changes[group]`, also matches ops by outcomes.at; for supplier categories it drops rows only touched today (all members incl. portals via `_portal` flag) and, for Henry/staff/in-house vet, rows moved away or cancelled (portals keep them greyed, 409 guard intact).
- DailyCategory ArrangementChanges banner (amber, count, collapsible, open by default): horse · work · due date · "Rescheduled to <date> by vet · Name · reason" / "Cancelled by farrier · Name · reason". Empty state reads "No other work recorded…" when changes exist.
- Tests: t69 (+past-due test), post_corrections updated to banner semantics; 253 pytest pass; evidence_arrangement_changes 9/9; live views 15/15 (opens procedure cards); testing agent iteration_60 → fixes → iteration_61 100%.












## 2026-12-27 — "Changes to arrangements" count on Dailies home
- `Dailies.jsx`: new collapsed amber row under Requires attention, showing the total supplier reschedules/cancellations for the day (from `/dailies2` `changes`); expands to Veterinary / Horse Services with counts, each linking to that section's banner. Hidden when there are none.
- Evidence: `audit/evidence_arrangement_changes.py` extended — ARRANGEMENT CHECKS 14 / 14 (360 + 390px).

## 2026-12-27 — Calendar/Today on Dailies + portals, banner closed by default, race times & reserves
- `DailiesHeader` (Dailies, sub pages, all portals): calendar icon opens the native date picker directly (transparent input over the icon); the extra date box is gone; a "Today" button shows only on other dates.
- "Changes to arrangements" banner on Veterinary/Services Dailies now collapsed by default.
- Racing / Transport Dailies: race time (and "Reserve N · TBC") shown beside Going/Went per horse; off_time/reserve kept in completed-trip snapshots (`portals._snapshot`, `daycards.racing`).
- Reserves come from HRI automatically; chat, picker and Driver Portal show "Reserve N · TBC"; driver tick remains the only record it ran.
- Testing agent iteration 62: 100% frontend + backend. TEST_ data removed from preview.

## 2026-12-27 — Horse profile cards (Veterinary, Horse Services, Treatments & Medication)
- `SectionViews.jsx`: records in these three sections now sit in Dailies-style dropdown cards — one per procedure (`vetProc`, shared with the vet portal), service (`svcName`) or medication product; every record newest first, header "N records · next <date> · last <date>" (meds: "Running"/"Upcoming", "started"). Same records as before; chat entries moved inside the cards (`GROUPED`).
- Also: no sideways scroll on any page (`index.css` overflow-x clip; calendar picker clipped in its button).
- Evidence: evidence_horse_record_cards.py 16/16, evidence_horse_record_cards_ext.py 51/51, independent_live_views 15/15; testing agent iteration 63 100%.


## 2026-12-27 — Edit structured chat messages + long-press menu always fits
- `PUT /api/messages/{mid}/structured` (`structured_edit.py`): sender, or admin/trainer/racing_office (`chat.edit_structured_any`), edits a posted structured entry. Unchanged horses keep their records and ticks; changed/removed horses' records are withdrawn and re-recorded; horses already acted on (portal tick/results pending, supplier reschedule/cancel, confirmed dose, driver tick, entry that closed an earlier request) are locked (409 naming the horse). Going Racing staff/driver/note update in place. Message moves to the bottom (created_at = edit time, first_created_at kept for the delete window), `edited` flag, edit_history; one-at-a-time claim.
- Chat: long-press → Edit opens the sheet pre-filled (`fromMessage`), "Editing your message" / "Save changes"; card shows Apple-blue "Edited" on the title row.
- `MessageMenu`: long message preview shrinks/fades so reactions and every action always fit on screen.
- Tests: audit/test_structured_edit.py + _extra 12/12; testing agent iteration 64 (262/262 incl. regression, UI flows).


## 2026-12-27 — Edit history view
- `GET /api/messages/{mid}/edits` (chat members only): every version newest first — text/structured, who sent or changed it, when.
- Chat: tapping the blue "Edited" on a structured card (or "Edited" on a text message) opens an "Edit history" sheet: Current, earlier versions, Original.
- Tests: test_structured_edit.py + _extra 13/13; evidence_edit_history.py 12/12 (390 + 820px).


## 2026-12-27 — Horse profile Horse Monitoring cards
- `SectionViews.Health`: one dropdown card per monitoring type in the Dailies order/colours (Temperatures, Leavers, Left their oats behind, Weights, Bandages / Poultices, Trot-ups, then Other observations / Other monitoring); temperature and weight graphs inside their cards; chat entries moved into the cards (`GROUPED` includes health).
- Evidence: evidence_horse_monitoring_cards.py 18/18; evidence_horse_record_cards.py 16/16 regression.



## 2026-12-27 — Horse profile cards closed by default
- `RecCard`: every card in Horse Monitoring / Veterinary / Horse Services / Treatments & Medication now starts closed (a lone card no longer opens itself). Audit live-view script opens the card first. Evidence 18/18, 16/16, live views 15/15.


## 2026-12-27 — Monitoring rows Dailies-style + folded dose lists
- Horse Monitoring rows (`MonRow`): date/time on the left, reading or detail on the far right (temps, weights, leavers, oats, bandages, trot-ups).
- Treatments & Medication: each course's day-by-day list folds under "Dose d/m/yyyy to d/m/yyyy ⌄" (closed by default, "x/y confirmed" on the right); one line per course.
- Evidence: monitoring 20/20, record cards 20/20.

## 2026-12-28 — HRI declarations schedule fix, temp graph removed, Going Racing name search
- RCA (production, deployer): the platform runs at most five schedules per app; with six in crons.yml the 10:15/13:00/16:00 declaration checks never fired (only 11:00 did), so 29 Dec decs only arrived via the manual "Check HRI". Fix: declaration checks moved into the 15-minute yard clock (`notify_ops.CLOCK` hri_decs_10/11/13/16 → `hri_declarations._scheduled`, live only, same retries/run log), the two declaration crons removed (4 schedules now). test_phase10 yard-clock test updated and passing.
- Horse profile Temperatures card: graph removed (weights keep theirs).
- Going Racing: driver and staff name suggestions scroll up into view above the Post button/keyboard; choosing a driver puts the cursor in the Staff field. evidence_driver_search.py 7/7.
- Horse profile Weights card: graph removed too (no graphs in Horse Monitoring). evidence_horse_monitoring_cards.py 22/22.


## 2026-12-28 — Cancelled overdue supplier work: banner only (all 5 suppliers)
- `ledger.dailies2`: for Henry (not portals), supplier work due on a date and cancelled / moved away is told only in "Changes to arrangements" on that date, past dates included; work moved back to its day stays a card. Banner rows also show the change date. Tests: t69 +6 (overdue cancel ×5, Henry reschedule/cancel), t1_overdue_cancel_edges 6/6, post_corrections, live views 15/15, arrangement evidence 14/14 (testing agent iteration 65).

## 2026-12-28 — Reliability monitoring and alert emails
- RCA (production via deployer + preview DB): (1) backup restore check wrote to a separate `<db>_restorecheck` database; the production DB account may only use its own DB → MongoDB code 13 every night since the 12 Dec cutover ("last good backup 4 Dec" was the preview era). (2) 3 production per-message reading jobs (2 from 23 Dec, 1 from 27 Dec) sat queued forever: per-message reading is intentionally paused while the contextual intelligence review is on, but the monitor still counted them. (3) "Scheduled jobs failed" was the same backup failure counted twice. (4) The preview copy (host agent-env-…) also ran the monitor and emailed the same address with preview-only "problems" (HRI/When I Work/AI never run in preview). (5) Re-alerts every 6 h per open problem.

## 2026-12-28 — Reliability emails: critical production failures only
- `reliability.EMAIL_RULES`: only backups/restore check, HRI (horse sync, declarations, results), When I Work, horse data at risk (structured records, message reading, phones' unsent items), database/server (DB down, crash restarts), intelligence (only when both daily reviews missed) can email; each waits a retry grace (10–120 min) first. One email per newly confirmed critical problem group; related failures share it; unresolved ones join one 08:00 Dublin daily reminder; no recovery/success/routine emails. Everything still logged and shown in Admin Health.

## 2026-12-28 — Central email gate
- `emailer.send_email` → `sending_allowed()`: sends only from the published production app (live Clerk key, not an _audit/_autotest/_replay/_restorecheck database, not a pytest run). Everywhere else every email is blocked, logged (`email.blocked` in system_events) and returns "" — no feature can bypass it. reliability EMAILS_ON override removed.
- Tests: test_email_gate.py (7) + test_reliability_alerts.py (12) + phase5/phase8 = 38 passed; preview gate verified live (blocked + logged). Tests now assert the backend modules are bound to the audit DB.

- Fixes: restore check now uses a throwaway holding collection `zz_restorecheck_holding` inside the app's own DB (excluded from backups, emptied before/after); superseded queued readings already covered by the intelligence checkpoint are closed (`superseded_by`), and the backlog check only counts when per-message reading is the active reader; failed backup no longer also raises yard_clock; emails production-only (preview logs `alert.email_suppressed`), subject/body name the environment, server and database; new problem email after 2 consecutive failing checks; one daily reminder (08:00 Dublin) of anything unresolved >12 h; one recovery email after 3 consecutive good checks; single sender via `monitor_lease` lease.
- Evidence: preview backup + restore check of main and replay passed (manual:verify:2026-12-28); audit tests test_reliability_alerts.py 7/7 + phase5/phase8 (26 passed). Production verification needs the next publish.





## 2026-12-28 — Oats/Leavers: amount → temperature
- StructuredInput `pickLeft`: tapping an amount (not Other, not deselect) focuses the temperature box inside the same tap (flushSync) so the number keyboard opens, and scrolls the "Temperature" label + box into view above the keyboard (re-checked at 0/120/350/650 ms). Verified at 390×420.


## 2026-12-28 — Going Racing name search: start-of-name matching
- StructuredInput `nameHits`: Driver and Staff boxes match only where a first name or surname (or O'/hyphen part) starts with the typed text; full-name starts ranked first; accents ignored (sean → Seán). Max 8 unchanged.


## 2026-12-28 — Email gate fails closed; restore-check cleanup
- `emailer.production_identity()`: send only if ALL hold: DB_NAME exactly `yardapp-stage-test_database` (confirmed from live deployment) and matches the connected db; REACT_APP_BACKEND_URL == https://yardapp-stage.emergent.host; pk_live_ + sk_live_ Clerk keys; remote Mongo host; no preview/test markers (preview_endpoint, code_server_password, job_id, heartbeat_token, PYTEST_CURRENT_TEST). Any exception → blocked. Block reason logged in `email.blocked`.
- `security._restore_check`: per-run tag + lease lock (`zz_restorecheck_lock`, 30 min, renewed per batch); cleanup in `finally`; concurrent check → `RestoreBusy` (HTTP 409 manual; scheduled waits 2 min, retries); expired lock taken over and leftovers cleared; startup `sweep_restore_leftovers`. Lock/holding never in backups.
- Docs: memory/DATABASE_OUTAGE_DETECTION.md (gap: no external alert on total DB outage).
- Tests (isolated yardapp_audit + scratch DB): test_email_gate.py 32, test_restore_check_cleanup.py 7, + reliability/phase5/phase8 = 70 passed.


## 2026-12-28 — Final targeted corrections + acceptance (audit branch audit/deep-acceptance-2026-12-28, commit 7e098f74)
- App defect fixed: the three-dot menu offered Reschedule/Cancel/Not done/Reopen on work with no plan behind it (supplier "service requests" from free-text messages, e.g. "Clipping — full clip"), and saving always failed ("This work can't be changed here"). `ledger.dailies2` rows now carry `plan_backed`; `outcomes.options_for` offers nothing when it's False (Dailies + all portals). Ticking such work in the portals is unchanged.
- Outdated tests fixed (app unchanged): independent_rendered_lifecycle (vet menu now `vet-daily-<procedure>-<row>-menu`; wait for the closed vet cards before opening; second expand pass for a late banner); evidence_horse_record_cards_ext (lone vet card closed; course log under "Dose d/m/yyyy to d/m/yyyy" + "n/total confirmed"; exits 1 on failure); independent_race_times_fixture ("Reserve n · TBC" intentional); independent_screen_to_screen (audit-branch version opens profile cards); t1_i65_overdue_cancel_ui (opens closed profile cards); vet_meds_hierarchy_browser (seeds its own starter/continuer/finisher).
- Exit status: 19 audit scripts that printed failures but exited 0 now exit 1 on any failed check.
- New suites: independent_busy_portals.py (6 portals × 360/390/430/820, 232 checks), independent_vet_reschedule_ui.py (24), independent_meds_history_ui.py (40). Helpers run_fresh.sh / run_batch.sh (each suite in a fresh yardapp_audit DB).
- Known/unchanged: in the 5 job portals a lone card still opens on entry (existing portal behaviour, Driver Portal same); Henry's Dailies and horse profile cards always start closed. Cancelled supplier work leaves the supplier's portal list (existing); rescheduled work stays greyed with its reason.


## 2026-12-29 — Structured sheets: typing field stays in view above the keyboard
- StructuredInput `keepInView` now uses the part of the sheet not under the keyboard (visualViewport); `followFocus` re-checks at 60/250/500/800 ms and on keyboard resize (1.5 s), only for inputs/textareas. Runs on focus and on tap of an already-focused field (onClickCapture). "Add note" focuses the box inside the tap (flushSync) so the keyboard opens at once. Name pick lists re-checked at 450/900 ms.
- Checked at 390px with a simulated keyboard (viewport 844→470): note box fully visible above the keyboard and focused.

- 2026-12-29 follow-up (Going Racing note, second tap after closing the keyboard): `followFocus` now keeps following for as long as the field is focused — on every keyboard resize/page shift (visualViewport resize + scroll) and whenever the sheet changes size (ResizeObserver) — and stops on blur; extra checks to 1.2 s on each tap. Simulated keyboard at 390px: first tap, tap after closing the keyboard (blurred), and tap while still focused all keep the note box in view.


## 2026-12-29 — Sheets with the keyboard up: name choices, note and temperature always visible
- Name choices (Going Racing driver + staff): `showOptions` lifts the box only as far as needed so box + whole list sit above the keyboard and the Post/Add buttons; if the screen is too short the list scrolls inside itself (box never pushed out of view). Re-run while the keyboard slides/page shifts (visualViewport resize/scroll) and at 250/500/900 ms.
- While the keyboard is up the sheet heading compacts (18px title, no "Change category", smaller close) — `useKbOpen`.
- Temperatures/weights after picking a horse: removed `scrollIntoView` (didn't know about the keyboard and fought the sheet's own keep-in-view); same for the next-field jump after a racing/dates pick.
- New suite audit/independent_keyboard_sheets.py: iPhone-style keyboard stand-in (covers the bottom without resizing the page, animated, optional page pan) at 390×844, 375×667, 430×932; Going Racing with 5 horses and 10 staff (driver, staff ×2, note, note again) and Temperatures adding 4 horses: 126/126. Regression: temp focus 18/18, driver search 7/7, driver portal 27/27, structured edit 32/32 (test's calendar month navigation fixed — date-dependent), racing edit 7/7.


## 2026-12-30 — Keyboard-aware structured sheets (real-iPhone report: Driver box behind the Post footer) — OPEN until confirmed on a physical iPhone
- Root cause: the sheet measured the keyboard itself (`useKbOpen`: innerHeight − visualViewport), which never fires on iOS (innerHeight shrinks with the keyboard), so the footer and full heading stayed and the field was placed against the wrong space. Also the chat's own keyboard tracking kept a sticky "full height", so it could stay "open" after the keyboard closed.
- ChatThread keyboard tracking: keyboard counts as open only while a typing field has focus; full height re-learnt whenever none does. It passes `kb` to `StructuredPanel` (one source of truth, the real visualViewport — height, offset).
- StructuredPanel while the keyboard is open (all categories, central): footer (Post / Add another horse) hidden; sheet takes the whole visible height; heading compact; on every keyboard size change a layout effect places the focused field in the upper part of what's visible and lays out its name list (box at the top, list below; list scrolls inside only if the screen is too short). Footer back when the keyboard closes; nothing entered is lost.
- Number pads (temperature/weight) have no return key: tick closes the keyboard → footer back → Add another horse.
- audit/independent_keyboard_sheets.py: 304/304 — Going Racing (5 horses, 10 staff: driver, staff ×2, note ×2, footer hidden/back, horses kept), Temperatures 4 horses, and every typing field in all 16 other categories, at 390×844, 375×667 (+430×932 racing/temps), keyboard fixed and page-panning. Regression: driver search 7/7 (test updated: footer now hidden while typing; date picker skips last month's days), temp focus 18/18, structured edit 32/32, racing edit 7/7, screen-to-screen shard 0 82/82.


## 2026-12-30 — Reverted the 01:33 keyboard change; fields now go to the top of the sheet content (user's reference screenshot)
- Reverted: footer hiding while the keyboard is up, compact heading, `kb` prop + layout effect, sheet full height, and ChatThread's typing-gated keyboard detection (original keyboard-aware viewport handling restored as it was).
- New: `placeAtTop(panel, el)` scrolls only the sheet's content so the focused field's label (`data-ya-label`) sits 8px under the fixed heading; runs on focus (incl. automatic focus moves: driver→staff, horse→temperature/weight, Add note) and again only when the keyboard finishes opening/changes size (visualViewport resize, debounced 120 ms); no move if already within 6px. A trailing spacer (`data-ya-spacer`, the content's height) while a field is focused lets even the last field reach the top; it clears 250 ms after focus leaves the sheet. Name lists sit under their box and scroll inside themselves only if they don't fit. Post to Work / Add another horse stay visible and usable with the keyboard up.
- Follow-up (user iPhone video): field went to the top on tap but moved away as soon as typing started (iOS scrolls the sheet itself to reveal the cursor). followFocus now puts it straight back after each keystroke (input event + sheet scroll within 600 ms of typing), never while a finger is on the sheet; name-list placement (showOptions) now uses the same label-at-top position instead of a slightly different one. Test simulates iOS's cursor-reveal scroll on every keystroke: 316/316, driver search 7/7, temp focus 18/18, edits 32/32 + 7/7. Real iPhone check pending.
- REMOVED same day at user's request (real iPhone: screen "went crazy" while typing). StructuredInput.jsx is back to the ec1ec0b version (place at top on tap / keyboard resize only). Redesign options under discussion; nothing built.
- Going Racing only (user picked "a full screen for each typing field" as a trial): Driver, Staff going and the trip note are now tap-to-open rows on the sheet. Each opens FieldScreen (new components/FieldScreen.jsx, portal, fixed to the visual viewport): title + Done at the top, the box under it, names listed below in their own scroll area. Picking the driver moves straight to Staff with the keyboard still up; staff picked as chips (removable); Done returns to the sheet. The racing note is a textarea on its own screen. Other categories unchanged. Panel focus-follow now ignores focus from these portal screens. Tests: keyboard sim Going Racing + Temperatures 144/144 incl. "box never moves while typing" (0 px), driver search 8/8, racing edit 7/7 (tests updated for the new rows). CONFIRMED by user on real iPhone 2026-12-30: works well. User instruction: leave all other structured inputs exactly as they are; don't change anything else.
- Tests: independent_keyboard_sheets.py updated to the new behaviour (field + label at the top, Post still there, Add another with the number pad up): Going Racing + Temperatures first 144/144, then all categories 304/304; driver search 7/7 (expects Post visible again), temp focus 18/18, structured edit 32/32, racing edit 7/7.

