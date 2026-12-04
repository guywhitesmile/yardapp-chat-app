# YardApp: Phase 6 + 7 and reliability corrections — implementation report (2026-12-04)

> **Addendum 2026-12-04 (final review):** the following were added and tested since this report:
> - HEIC photos are converted for reading; the original is kept.
> - A replay context period (0–7 days) marks context rows separately from the evaluated day.
> - A read-only view of the replayed yard needs a real sign-in.
> - A review-sheet CSV/JSON export.
> - "Delete all historical data".
> - A reference spreadsheet template and upload.
> - Each run pauses when its approved cost is reached.
> - Preview auto-login is locked out once real data exists.
> - The scheduled backup shows on the checkpoint and retries its restore once.
>
> Current status, decisions and step-by-step instructions are in `memory/FINAL_REVIEW_PACK.md`. That file supersedes the "Preparing the first genuine historical replay" section below. Tests now: 195 passed, 25 skipped, twice.

Only fictional data was used. No real WhatsApp messages, attachments or records were imported. Nothing was deployed. Yardman and email ingestion are still **MOCKED / not connected**.

## Status of each requirement

| § | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Preserve product | **KEPT** | Chats, seven groups, four tabs, V3 Dailies/Accounts/charges/horses/Needs Attention are unchanged. New screens are admin-only (You → Historical replay; Admin → health → Message processing). Henry's Dailies view is unchanged apart from invoice evidence on existing charges. |
| 2a | Missing-job recovery at any age | **DONE+TESTED** | Every message records `job_id`. A recovery scan runs every 5 minutes (`PROCESSING_RECOVERY_S`) with no age limit. It backfills older messages from existing jobs or proposals. Each run is recorded (`processing_recovery_runs`) and shown in Admin. Harness: a message 10 days old with no job gets one; a second scan creates none. |
| 2b | Chronological processing | **DONE+TESTED** | Each job records the horses named in it. It waits for an earlier unfinished message in the same group unless both name different horses from different authors (a message naming no horse, like "cancel that", always waits for everything earlier in its group). Across groups it waits for an earlier message within 30 minutes that names the same horse (`PROCESSING_DEPENDENCY_WINDOW_S`). Everything else runs in parallel. Older jobs without a timestamp are still claimed (this stalled the queue once in testing and is fixed). Harness: same-group order, different-horse parallelism, cross-group waiting, legacy jobs. Live AI test: two rapid related messages; the second started only after the first finished. |
| 2c | Worker leases | **DONE+TESTED** | Each claim issues an attempt token. Finish, retry and failure writes only succeed with the current token, so an expired worker's result is discarded and logged. An expired lease counts as an attempt, and after 5 the job becomes `failed_permanent` ("lease expired repeatedly"). At startup, only jobs held by this host's previous process are requeued; other instances keep their leases. All of this is tested. |
| 2d | Original reporting identity | **DONE+TESTED** | The posting author's identity and role are stored in a separate `message_identity` record that readers never see. Recovered jobs use it. If it is missing, the job is marked `current_role_fallback (original not recorded)` and counted in Admin rather than substituted silently. Permissions for reading are still checked against current access when each request is made. |
| 2e | Reprocessing identity | **DONE+TESTED** | The old check ("same type and same horses") was replaced by an item fingerprint: type, exact horse set, distinguishing fields (service, product, dose, route, frequency, dates and times, value) and title words. Each earlier item is consumed only once. Two bute doses at different times stay as two items. |
| 3 | Benchmark rigour | **DONE (framework + fictional results)** | `scripts/benchmark.py extract` assigns expected to found items one-to-one. Horse sets are scored exactly and per horse. Medication is normalised (2 g = 2000 mg, PO = oral, BID = twice daily, bute = phenylbutazone). Missing medication fields count as missed and extra ones as incorrect. Date and time are scored separately, and an invented time is penalised. Service completion is scored separately from whether it is rechargeable. Necessary and unnecessary clarifications are separate. `benchmark.py e2e` runs a whole conversation through the real replay pipeline and checks operations, cross-group links, incorrect merges or extra records, charges (amount and owner account, split ownership), invoice reconciliation, treatment instructions, open questions, exclusion of the confidential group, Ask as-of answers and historical Dailies. Files written by AI, unreviewed, or marked "not independent" are refused unless `--allow-unreviewed`, and the report is then labelled **NOT independent**. |
| 4 | Cost measurement | **DONE** | Every AI call now records provider-reported input and output tokens (`actual_*_tokens`, when the provider returns them), the estimated tokens, the calculated cost, and `billed_cost_usd: null` (the provider doesn't expose billed cost). Transcription, vision, escalation, retries, Ask and invoice calls are all logged. Finding: actual tokens were about 1.6–1.7× the old estimates, so earlier cost figures were too low. No model has been chosen permanently. |
| 5 | Phase 6 invoice intelligence | **DONE+TESTED** | One workflow (`ingest`) for uploads, chat attachments (PDF, CSV and spreadsheets always; photos when the message says invoice, bill or receipt; never the confidential group), photos, scanned PDFs (rendered to images for the vision model) and the email webhook (still unverified). It extracts supplier, number, dates, horse, service, quantity, net, VAT, gross, currency and keeps the original evidence. Lines are classed as rechargeable, yard expense or unclear (sent to Heather). Matching uses horse and aliases, service, supplier, date window, amount and existing charges, including approved ones. It never forces an ambiguous match, never creates a second charge, and never changes an approved or Yardman-recorded charge: evidence is attached, amount differences are recorded and the office is flagged. Also handled: duplicate invoice numbers and lines, credit notes linked to the original, possible duplicate billing, one line covering several horses (allocated manually), missing ownership, split ownership, non-EUR currency and "not an invoice". An invoice-only potential charge is created only for service codes the office lists in config `invoice_originated_codes` and only with a signed-off rule; it is clearly labelled `origin: invoice`. Everything else goes to Heather. Yardman CSV reconciliation isn't built because there is no real sample export. |
| 6 | Phase 7 historical replay | **DONE+TESTED (fictional)** | `backend/replay.py` and the admin screen. Imports `.zip` (with media) or `.txt` exports for any of the seven groups. Keeps original timestamps, group, author, multi-line text, deleted markers and attachment references. Media is stored by hash; missing or omitted files are flagged, never invented. Times are Europe/Dublin with DST: an ambiguous autumn hour or a non-existent spring hour is flagged. All groups are replayed in one chronological order with a simulated clock. Messages only appear when the clock reaches them. Records keep the original time, and the ledger's `processed_at` is the real processing time. Photos go to the vision model; HEIC and video are kept but not interpreted (flagged). Voice notes are transcribed. Documents go through the invoice workflow. Reference data comes only from an approved pack (horses, aliases, staff roles, ownership, rules). Authors not on the roster get the role `unverified`. Unknown horse names are listed for review and never added to the register. Re-importing is idempotent. A run can't start before the replay clock (that would leak later information). Pause, resume, retry-failed (reusing the stored message, never duplicating it), resume after restart, and a user-confirmed reset that keeps imports. No notifications and no external writes during replay. |
| 7 | Staged scope | **ENFORCED** | Run sizes are day (1), week (7), month (31) or six months (183 days, the maximum). Each run needs an explicit cost approval at or above the estimate. Nothing moves on to the next stage automatically. |
| 8 | Security checkpoint | **TECHNICAL PARTS BUILT; SIGN-OFF OUTSTANDING (yours)** | See the checklist below. |
| 9 | Outstanding testing | **MOSTLY DONE** | See test results. Remaining gaps are listed under limitations. |

## Evidence
- **Replay across groups:** the fictional pack (Work, Ted/Chiropractor, Racing, Horses for clipping, Knockeen Accidents, 24–26 Oct 2026, crossing the DST change).
  - The end-to-end benchmark passed **20/20 checks** (`benchmark_e2e_1796417817.json`).
  - The chiropractor visit requested in Work and reported in Ted's group became **one operation with evidence from two groups**. The clip requested in Work on Saturday was linked to the completion in Horses for clipping on Monday.
  - The PDF invoice was matched to the **existing** CLIP €45.00 charge, with no second charge created.
  - The race declaration for the split-owned Helvick Dancer gave two potential charges (one per owner, amounts unknown).
  - Ask "Has Copper Tide been clipped?" as of 24 Oct did not reveal the Monday clip; as of 26 Oct it did. Dailies for 24 Oct did not show the later walker plan.
  - The Accidents message was imported but got 0 AI calls.
- **Voice and photo:** the fictional voice note was transcribed and recorded as an observation ("Helvick Dancer was stiff…"). The handwritten temperature-sheet photo was read as 3 readings, each held as a **question** (not verified clinical data). The omitted media item was flagged.
- **Recovery and duplicates:** in the first run, a transient object-storage 503 failed one item. Retry-failed reused the stored message: there was still 1 message, the invoice was ingested once and no charge was duplicated. Re-importing an export added 0 items. Processing harness: 11/11 scenarios passed.
- **Invoice reconciliation tests:** match after approval (evidence added, amount and status unchanged, a second charge refused), possible duplicate billing, ambiguous match sent to the office, duplicate number and line, credit note, a line covering several horses, an unclear expense.
- **Benchmark (extraction, 6 developer-written dev examples — NOT independent):**

| Tier | Model | Cost | Items found | Medication fields | Unnecessary questions |
|---|---|---|---|---|---|
| Routine | claude-haiku-5-5 | $0.030 | 2 of 5 (3 missed) | 3 correct, 1 wrong, 1 missing | 1 |
| Advanced | claude-opus-5-5 | $0.169 | 5 of 5 | 3 correct, 1 wrong, 1 missing | 4 |

- **Cost, measured on fictional data (calculated, not billed):**
  - Replay of 11 messages: $0.27, with 13 of 14 AI calls carrying provider-reported tokens.
  - Live routine plus escalation: about $0.003–0.02 per message.
  - Photos: about $0.02–0.05 each.
  - The replay estimator now uses the measured cost per message once 10 or more exist.

## Test results
- **Full suite (deterministic + live AI):** 190 passed, 25 skipped, twice in a row (`phase67_suite_run3.log`, `run4.log`). Processing harness 13/13.
- **Frontend:** testing report `iteration_8.json`: replay screen, checkpoint, processing card, Dailies accounts and trainer gating all passed on a 390 px phone. Its two minor findings (estimate counting already-replayed items; endless loading for non-admins) are fixed and rechecked.
- AI-dependent tests use live calls. Passing synthetic tests does not show accuracy on real conversations.

## Security checkpoint (must be completed before any real data)
Built and checked automatically (You → Historical replay → Security checkpoint):
- Real sign-in (Emergent-managed Clerk) is configured.
- Preview auto-login is refused in the replay database (tested: 401).
- Replay data lives in a separate database.
- Knockeen Accidents is flagged confidential and has 0 AI calls.
- Files are served only through signed, expiring links after a membership check (tested: bad or expired signature gives 403; a non-member can't get a link).
- Backup and restore test: `mongodump` to object storage, then restore into `<db>_restorecheck` with a document-count comparison.
- Nightly backup cron at 03:15 Dublin (`.emergent/crons.yml`, `/api/cron/backup` with a bearer secret).
- Replay reports and backups are excluded from Git, and the audit ZIP excludes data, .env files and credentials.

**Needs you (cannot be automated):**
1. Confirm that real sign-in stays signed in on staff phones without repeated codes. Clerk sessions persist; the session length is set in the Emergent-managed Clerk settings.
2. Accept the attachment access review. Files reach a person only through a link signed for 10 minutes, issued after group membership is checked. Confidential-group files are excluded from AI and invoices.
3. Accept the AI context review. Prompts contain the horse register, staff names, the last 5 messages of the same group and open activities. Confidential messages are never sent, and document text is marked as untrusted.
4. Agree retention. Replay reset removes replayed records but keeps imports; backups are kept in object storage. Set how long to keep each.
5. Review the AI provider's data-processing terms (Anthropic/OpenAI through the Emergent universal key).
6. Sign off with a real sign-in. Preview auto-login cannot sign off.

## Preparing the first genuine historical replay
1. Complete and sign off the checkpoint above, signed in for real.
2. Prepare the reference pack (JSON):
   - `approved_by` and the approval date.
   - `horses` as `{id, name, aliases}` for horses in the yard during that period.
   - `staff` as `{whatsapp_name, name, role}`, exactly as names appear in the exports, with roles from your roster.
   - `accounts`.
   - `horse_owners` as `{horse_id, account_id, share, from, to}`, valid on those dates.
   - `charge_rules` with the rates that applied then and `office_signed_off`.
   Upload it under Historical replay → Reference.
3. On each phone, export each of the seven groups with media (WhatsApp → group → Export chat → Attach media) and import each `.zip`, choosing its group.
4. Choose one representative day and the "day" stage. Press Estimate, check the message, photo, voice and missing-file counts and the cost, then approve the cost and start.
5. Review the results and download the run report. Have an independent reviewer label the day for the e2e and extraction benchmarks (split dev/test).
6. Fix any significant problems. Reset the replay and replay the same day again, which is reproducible: same imports, AI cache.
7. Only with your approval: one week, then a month, then at most six months.

## Remaining limitations, mocked and untested
- **MOCKED:**
  - Yardman (manual "Already in Yardman" only; no CSV schema invented).
  - Email inbox (webhook exists, no provider connected).
- **Untested on real data:**
  - All AI accuracy.
  - Real WhatsApp export variants (iOS and Android formats are both parsed; other locales and 12-hour formats have only been tested with samples).
  - Reply relationships: WhatsApp text exports don't include them, so they aren't reconstructed.
- **Not interpreted:**
  - Video.
  - HEIC photos.
  - Scanned PDFs on a server without `pdftoppm`.
- **Ordering:** dependencies are judged from horse names and timing, not full understanding. A message referring to a horse only by a nickname not in the register, or a late reply hours later in another group, may run in parallel; the ledger's retrospective consolidation then links it. Within one group, a burst of messages naming no horse is processed one at a time (about 5–10 s each).
- **Scheduled backups:** the cron runs only after the scheduler picks up `crons.yml`. In production, `mongodump` must exist in the runtime image; this has not been verified.
- **Billed cost:** not available from the provider; costs are calculated from list prices.
- **Mobile walkthrough:** screenshots were taken on this build. A real-device session on staff phones is still to do.
