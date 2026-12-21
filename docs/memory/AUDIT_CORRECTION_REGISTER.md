# YardApp: independent audit correction register (2026-12-04)

**Scope:** only the corrections you asked for.
- No redesign and no new product features.
- The V3 design, silent capture, disabled task management and fictional preview access are unchanged.
- No real data was imported and no benchmarks were run.

**Tests:**
- Full automated suite: **215 passed, 25 skipped, 0 failed** (`08_testing_evidence/test_logs/audit_corrections_full_suite.log`). The 25 skips are the same as before; reasons are in TESTING_EVIDENCE.md.
- New regression tests: `backend/tests/test_audit_corrections.py`, 20 tests. They are deterministic and make no AI provider calls.

## F1: Financial consistency (Henry's Dailies against Heather's Accounts)
- **Before:**
  - Henry's view counted `potential` charges and only service dates up to the selected day.
  - Heather's "Outstanding" tab left out `potential` but included every date.
  - Each view had its own arithmetic and its own cap (5,000 and 1,000 records).
  - Neither view applied object-level horse scope.
- **After:** there is one shared calculation, `finance.py`. It defines:
  - the status classes: outstanding, held, approved, rejected, transferred, closed_other;
  - one permission scope;
  - one way of adding up money.

  How the views use it:
  - Henry's view, Dailies and Heather's queue (`?cls=outstanding`) all use it.
  - "Outstanding" always means all dates. It is split by the selected service date into on that date, earlier, later and held.
  - Every matching record is counted, with no cap. Only the list of rows is paged, and the page tells you when more exist.
  - Known amounts and unknown amounts are counted separately, and unknown amounts are never valued.
  - Ask's charge answers use the same totals.
- **Labels:** "Yardman: not connected (MOCK adapter)" appears on both screens.
- **Files changed:**
  - `backend/finance.py` (new)
  - `backend/ledger.py` (accounts_summary, accounts_daily)
  - `backend/accounts.py` (list_candidates, reports)
  - `backend/ask.py`
  - `frontend/src/pages/Accounts.jsx`
  - `frontend/src/pages/AccountsDaily.jsx`
  - `frontend/src/pages/Dailies.jsx`
- **Tests:** `TestF1*`. They check that both views give identical figures for the same charges (including potential, future-dated, queried and unknown-amount charges) and that totals keep counting past 1,000 records.

## F2: Concurrency protection for financial decisions
- **Before:** the charge version was optional. Batch decisions ignored versions completely. "Already in Yardman" had no version check.
- **After:**
  - The version is **mandatory**. A request without it gets HTTP 428; a stale version gets HTTP 409.
  - A batch takes `items: [{id, version}]`. Charges nobody else changed are saved, and the conflicting ones are reported back (your choice).
  - If an approved charge is amended, the earlier approval is kept in `previous_approval`.
  - Transferred charges still can't be overwritten; they can only be reversed.
- **Files changed:**
  - `backend/accounts.py`
  - `frontend/src/components/ChargeRow.jsx`
  - `backend/tests/conftest.py`: the older tests now send the current version, the same way the app does.
- **Tests:** `TestF2*`.

## F3: Duplicate resolution
- **Before:** a free-text reason containing the word "duplicate" let a possible duplicate be approved.
- **After:** there is a new explicit decision, `POST /accounts/candidates/{id}/duplicate-resolution`, with two outcomes: `not_duplicate` or `duplicate`.
  - A note is required.
  - The reviewer must confirm **every** flagged match.
  - The decision is version-checked and audited.
  - "Is a duplicate" declines the charge and keeps its history.
  - A cleared charge is flagged again if a **new** match appears.
  - Approval is blocked while a duplicate is unresolved.
  - On screen, there is a small form in the charge row.
- **Tests:** `TestF3*`.

## F4: Financial object-level permissions
- **Before:** the charge list, charge detail, decisions, "already in Yardman", recheck and reports did not check horse scope. Charge detail showed the source message even from groups the reader isn't in.
- **After:** every financial read and write is limited to the caller's horses (`finance.scope`, `load_for`). A charge outside that scope returns 404. A source message from a group the reader isn't in is hidden.
- **Tests:** `TestF4*`. A user with horse-level scope can't list or open a charge on another barn's horse.

## F5: AI confidentiality and permissions
**Before:**
- For confidential messages, attachments were read and clarification matching was run before the confidentiality check.
- AI prompts contained the text of open activities from groups the author isn't in.
- They contained the whole staff register.
- A reply link was followed to any message.
- An attachment ID from another group could be linked to a new message.

**After:**
- **Confidentiality first:** the confidentiality check now runs first, before any attachment, clarification matching or prompt is built. Knockeen Accidents content never reaches a provider, directly or indirectly. The same is true for invoice routing and transcription.
- **Other groups:** they contribute **basic facts only**: the activity type, its status, its date and the horse names. This applies only to horses the author may see, and never to confidential groups (your choice).
- **Staff in the prompt:** only members of the message's own group.
- **Reply links:** a reply is used only if it is an earlier message in the same group.
- **Attachments:** a message can only use attachments uploaded to its own group.

**Files changed:**
- `backend/ai.py`
- `backend/activities.py`
- `backend/chat.py`
- `backend/invoices.py`

**Tests:** `TestF5*` cover:
- cross-group and horse-restricted context;
- a confidential message, which triggers no attachment read and no AI request;
- the prompt contains no reply from another group and no staff from outside the group.

**Note:** Ask, Dailies and horse records already filter by permission when they are read. Evidence from groups the reader isn't in shows as "(message in a group you're not in)".

## F6: Historical replay chronology
**Before:**
- A failed message was marked failed and later messages carried on, overtaking it.
- A restart marked interrupted messages as failed.
- Only in-process task tracking prevented a second worker from starting.

**After:**
- **Failures:** three attempts, then the run **pauses on that message**. Resume, or retry-failed, retries it first at its original simulated time. Nothing later has been processed in the meantime, so a retry can't see future information.
- **Restarts:** after a restart, the interrupted message goes back to pending and is re-run idempotently. The stored message, items and charges are reused.
- **One run at a time:** enforced by a database lock (`replay_locks`). Each run also has a worker lease, so only one process or host can advance it.
- **AI failures are no longer silent:** a failed AI step (proposal failed, invoice extraction failed, or a voice note that couldn't be transcribed) is now a material failure.
- **Context and dates:** context days are still reported separately. Occurrence, reporting and processing times are kept apart.

**File changed:** `backend/replay.py`.

**Tests:** `TestF7*` cover:
- pause on the failed message;
- resume order;
- the second-start lock;
- the lease can't be taken from a live worker.

## F7: Historical Ask
- **Before:** relative dates were resolved from the real date unless `as_of` was sent, and later information could appear in answers.
- **After:**
  - **Historical date:** in the replay view, the banner has a historical-date picker (your choice). If no date is picked, it uses the run's last day. The server also defaults to the replay clock in the replay database.
  - **No later information:** only facts reported by the end of that day are used, each shown as it stood that day. This covers ledger operations, treatments, administrations, open clarifications and charges.
  - **Write controls:** they are hidden in the read-only view. The server refuses them anyway, so hiding them is not the security control.
- **Files changed:**
  - `backend/ask.py`
  - `frontend/src/App.js`
  - `frontend/src/App.css`
  - `frontend/src/components/AskPanel.jsx`
  - `frontend/src/lib/api.js`
  - `frontend/src/pages/ChatThread.jsx`, `Chats.jsx`, `You.jsx` (test ids only)
- **Tests:** `TestF8*`.

## F8: AI budget controls
- **Before:** the cost limit was checked after each message, and transcription cost was not recorded.
- **After:** every provider request is checked against the approved budget **before** it is sent, with a conservative reservation.
  - **How the reservation works:** input = characters/3 tokens, plus 1,600 tokens per image; output = 3,000 tokens; plus 20%. It is reserved atomically against the approved total and settled with the calculated cost afterwards.
  - **What it covers:** routine and advanced extraction, retries, clarification matching, invoices and transcription.
  - **Transcription:** logs the audio duration reported by the provider and a calculated cost.
  - **Costs shown on a run:** estimated, reserved, calculated and billed (billed = not available).
  - **Shortfall:** the run pauses before the request is sent, and the message returns to pending.
  - **What it is not:** this is an application-level control, **not** a billing limit enforced by the provider.
- **Files changed:**
  - `backend/ai.py` (reserve/settle in llm_json)
  - `backend/chat.py` (transcribe_bytes)
  - `backend/replay.py`
- **Tests:** `TestF6::test_budget_checked_before_provider_request`. The request is blocked before any provider call.

## F9: AI model routing
- **Before:** every message started on the routine model and was then usually re-interpreted on the advanced model (9 of 9 in the fictional replay).
- **After:** routing is set with config `ai_routing`.
  - **`advanced_only` (default, your instruction):** a single advanced interpretation per message. This is the reference standard.
  - **`intelligent`:** clinical, financial or corrective messages go straight to the advanced model, so nothing is interpreted twice. Other messages start on the routine model and escalate as before.
  - **`routine_only`:** for benchmarking only.
  - **Safeguards:** they are unchanged. Validation, clarification and verification still apply in every mode.
  - **Prompt version:** now `extract-v1.8`. The prompt context changed, so cached answers are not reused.
- **Benchmark:** `scripts/benchmark.py extract --tiers advanced_only,intelligent,routine_only` (not run).
- **Tests:** `TestF6::test_advanced_only_is_default_single_interpretation`.

## F10: Assessment exports
- **Before:** only successfully processed messages were exported.
- **After:** every selected source message is exported, including skipped, failed and unprocessed ones. JSON schema `yardapp-replay-assessment-v2`. Each record has:
  - a stable `source_message_id`, its position and its export line;
  - its group and phase (context or evaluated);
  - occurrence, reporting and processing times;
  - its status, any skip reason, the error and every attempt;
  - each attachment's status (interpreted, not interpreted, missing);
  - the extracted items, with how each horse name was resolved, confidence and questions;
  - the resulting operations, potential charges and clarifications;
  - the AI requests (model, routing, tokens, calculated cost).

  Other details:
  - The CSV has reviewer columns for missed, incorrect, duplicate, wrong status, wrong horse and unnecessary question.
  - Confidential-group text is never exported.
  - No expected answers are given to the AI.
- **File changed:** `backend/replay.py` (export_records).

## F11: Security checkpoint
- **Before:**
  - Several checks were hard-coded successes or only checked that a setting existed.
  - A sign-off stayed valid for ever.
- **After:** every check is labelled `configuration`, `executed_test` (run every time) or `evidence` (recorded within the last 48 hours). Three checks are now executed every time:
  - the replay API refuses access without a real sign-in;
  - tampered and expired file links are refused;
  - a synthetic confidential message causes no AI request and no proposal, and the latest export contains no confidential text.

  **Sign-off:**
  - It stores a fingerprint of the security settings and of the security-critical code files. Any change invalidates it.
  - Before every real upload, run start and resume, the checks are run again.
  - Manual declarations now include persistent sign-in on actual devices, and the yard's **own** data-protection decision. YardApp does not accept that risk.

  **Other:**
  - Auto-login remains limited to the fictional demo environment.
  - Real data remains blocked.
- **Files changed:**
  - `backend/security.py`
  - `backend/replay.py` (checkpoint, gate_real)
  - `frontend/src/pages/Replay.jsx`
- **Tests:** `TestF9*`.

## F12: Historical test preparation
- **Import structure and first-run instructions:** `HISTORICAL_TEST_INSTRUCTIONS.md`.
  - Ownership and rates may be left empty; nothing is invented.
  - People not on the roster become `unverified`, with no permissions.
  - Missing attachments are listed in the export.
  - Context days can be set to 0.
- **Uploads:** take `dataset_class = anonymised_reviewed` and a required `dataset_review_ref`. They still need a valid checkpoint and a real sign-in; nothing bypasses it.

## Remaining limitations (honest)
1. **No real-device check:** persistent sign-in has not been confirmed on actual phones. This is a manual declaration.
2. **Replay view needs a real sign-in:** the read-only replay view needs a real sign-in, because auto-login is refused for replay data by design. The automated UI check of the hidden controls used demo data.
3. **Hiding is cosmetic:** controls are hidden by a style rule on known controls. Any control that is missed is still refused by the server (403).
4. **yard_staff and cross-group facts:** `yard_staff` without barn allocations get no cross-group facts. Choose roles accordingly for the test.
5. **The budget is not a provider limit:** the reservation is conservative, but billed cost is unavailable. A failed provider request may still be billed.
6. **Unchanged from the audit:** no DPA or GDPR position from Emergent; files can't be deleted; development-grade hosting; Yardman mocked; email ingestion not connected.
7. **Untested on real messages:** the advanced-only accuracy on real messages is not yet known. The independent assessment will establish it.
