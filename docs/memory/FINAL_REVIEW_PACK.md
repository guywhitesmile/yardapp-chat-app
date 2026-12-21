# YardApp: final development review and preparation for the first genuine replay (2026-12-04)

**Status:**
- No real historical data has been imported.
- Real-data imports stay **blocked in code** until you sign off the security checkpoint with a real sign-in.
- Nothing was deployed.
- Yardman and the email inbox are still **MOCKED** (not connected).

---

## A. Decisions that need your approval before any real data

Emergent's support team answered our data-protection questions on 2026-12-04. The answers change the risk picture, so please decide on items A1–A3 explicitly.

| # | Fact established | What it means | Options |
|---|---|---|---|
| A1 | Emergent support says Emergent is **not yet GDPR compliant**. It has **no published data-processing agreement (DPA)** and **no published retention terms for AI prompts** sent through the universal key. | Every AI call goes through Emergent's integration proxy before reaching Anthropic (text and photos) or OpenAI (voice transcription). We cannot currently show a GDPR basis for that step. | **(a)** Ask support@emergent.sh for a DPA and retention confirmation before real data, *(recommended)*. **(b)** Use the yard's own Anthropic and OpenAI API keys under the yard's own agreements with those providers. This is a small configuration change. **(c)** Proceed with your documented acceptance of the risk. |
| A2 | Emergent support says the **preview environment's database is for development only**. Real personal data belongs in a deployed app or the yard's own MongoDB. | The replay database currently sits next to the preview demo. Access to it needs a real sign-in, but the hosting is not intended for production data. | **(a)** Point the app at a MongoDB the yard controls, then run the replay *(recommended)*. **(b)** Use a separately deployed, private replay instance. This needs your deployment approval and a small change, because the live build deliberately disables the environment switch. **(c)** Accept the preview with documented risk. |
| A3 | **Files can't be deleted from object storage** (the storage service refuses deletion with HTTP 405, which Emergent confirms). | Photos, voice notes and backups from an import can't be physically erased by the app. "Delete all historical data" removes every database record. The stored files are then unreachable from the app, and their list is kept so the platform can remove them on request. | **(a)** First replay as **text only**, with photos, voice and documents switched off, so no media is stored except within the export upload itself. **(b)** Accept, and request deletion from Emergent when needed. **(c)** Use the yard's own storage. That would need building and is not done. |
| A4 | Retention has not been agreed. | | Suggested: delete replay data within **90 days** of the review. Keep backups for **30 days**, subject to A3. |
| A5 | Persistent sign-in has not been confirmed on staff phones. | Sessions are managed by Emergent-managed Clerk and stay signed in, but this hasn't been checked on a real device. | Sign in on your own phone, close the app, reopen it tomorrow and confirm you are still signed in. |
| A6 | AI context review is not yet accepted. | See section D3. | Accept, or ask for restrictions. |

---

## B. Audit materials

| Item | Where |
|---|---|
| Source-code audit ZIP (no `.env` files, data, backups or credentials) | `/app/audit_package/yardapp_source_audit_2026-12-04.zip`. A GitHub commit is also available through **Save to GitHub** in the chat input. |
| Phase 6/7 report | `/app/memory/PHASE6_7_REPORT.md`, plus this pack |
| Full automated test results, including skipped tests and reasons | `/app/test_reports/final_suite_run7.log` and `run8.log`. The skip reasons are in section F. |
| Security checkpoint checklist | Section D below. It is also live under **You → Historical replay → Security checkpoint**. |
| Known issues and limitations | Section G |
| Screenshots of the replay screen | `/app/audit_package/screenshots/` (also inside the ZIP) |
| Benchmark methodology | `/app/memory/BENCHMARK_METHODOLOGY.md` |
| AI costs | Section H |

---

## C. Technical clarifications

### C1. The 30-minute window does not restrict operational matching. Confirmed.
- **The window only controls processing order.** It applies to *live* processing, and only decides whether a new message waits for an earlier, still-unfinished one before being interpreted.
- **Matching has no time limit.** When a message is interpreted, YardApp looks up **every open activity, of any age**: those in the same group, from the same author, or naming the same horse in any non-confidential group (`activities.open_activities`). Open service requests are matched the same way (`ai.commit`).
- **Example:** a clip instructed in Work at 07:00 on Saturday was linked to "clipped" reported in Horses for clipping on Monday. That is one operation with evidence from two groups (end-to-end benchmark).
- **During a replay the window doesn't apply.** Messages are interpreted strictly one at a time in time order, so every earlier message is always fully processed first.
- **One edge case remains, live only.** If a morning message fails permanently and is retried hours later, the afternoon completion may be interpreted first. The ledger's later consolidation links the two, and the admin screen lists permanent failures.

### C2. Chronological replay with no future information. Confirmed and tested.
- **One timeline.** All seven groups are merged into one list ordered by original time, then group, then export line. Items are replayed one at a time on a simulated clock set to each message's original Europe/Dublin time.
- **Only earlier information is visible.** Open activities are restricted to those reported at or before the message being interpreted. Ask YardApp and Dailies "as of" a date show only what was known by then (tested: Copper Tide's Monday clip is invisible as of Saturday).
- **Runs can't start earlier than the replay clock.** A period earlier than what has already been replayed is refused until you reset.
- **Retrying a failed message** reprocesses it at its original time, but anything recorded later already exists. This is shown in the run results as a failed item, so you can choose to reset and replay cleanly instead.

### C3. HEIC iPhone photos are now read. Built and tested.
- When a HEIC photo needs reading, a JPEG copy is made in memory (rotated correctly, at most 2048 px) and sent to the existing vision step.
- **The original HEIC is stored unchanged.** The copy is never stored.
- This applies to live chat photos and to replay.
- **Tested:** a fictional iPhone HEIC temperature sheet in the replay sample was read as 3 temperature readings, each held as a question for verification. A unit test confirms the conversion and that the original bytes are unchanged.
- **Video is still kept but not interpreted.**

### C4. Status of previously identified issues

| Issue | Status | Evidence |
|---|---|---|
| Worker lease ownership | Fixed | Each claim gets an attempt token, and completion is conditional on it. An expired worker's result is discarded. Processing test harness passes 13/13. |
| Retry limits | Fixed | At most 5 attempts, then a permanent failure that admins can see. A lease that keeps expiring stops after 5. |
| Recovery beyond 72 hours | Fixed | Recovery covers messages of any age and runs every 5 minutes. Each run is logged in Admin. |
| Original identity on recovery | Fixed | Recovery uses the identity snapshot taken when the message was posted. A missing snapshot is flagged, never silently substituted. |
| Benchmark scoring | Fixed | One-to-one matching, exact horse sets, normalised medication, date and time scored separately, both kinds of clarification, end-to-end mode. See the benchmark methodology. |
| Permissions (groups, horses, money, confidential, attachments) | Addressed and tested | Server-side tests cover the following: other barn's horse refused; redaction on multi-horse operations; query parameters can't widen scope; money endpoints need accounts permission; confidential records hidden and preserved through merges; attachment links need group membership; tampered or expired links refused; non-admin refused the replay. A flaky test was found and fixed (see G). |
| Unnecessary clarification by the advanced model | **Open** | The fictional benchmark shows 4 unnecessary questions. Only independently reviewed genuine data can settle this. |

---

## D. Security checkpoint: evidence

| Requirement | Evidence | Status |
|---|---|---|
| Real-data sign-in implemented and tested | Emergent-managed Clerk. With the real-data header, a real Clerk session token reaches the replay database. Tested on 2026-12-04: a non-admin real account lands as **pending** and gets **403** on the replay screen. An admin account reached Chats, Dailies, Horses and Ask on the replay data. Only the email(s) in `ADMIN_EMAIL` become admin automatically. | ✓ (your own sign-in still to be confirmed, A5) |
| Secure persistent sign-in | Clerk sessions persist on the device, and the app refreshes tokens automatically. | Confirm on a device (A5) |
| Preview auto-login only for the fictional demo | Auto-login is refused for the replay database: no token gives **401** (tested). The sign-in page is shown in replay view. Once the replay database holds any non-fictional import or reference, preview auto-login can't even see counts or names (**403**, tested). Sign-off itself refuses auto-login. | ✓ |
| Real data isolated from demo and tests | Three separate databases: demo `test_database`, tests `test_database_autotest` (session lock; refuses anything else), replay `test_database_replay`. Replay view is **read-only** (every write other than replay controls and Ask returns **403**, tested). Nothing in replay notifies anyone or writes externally. | ✓ |
| Attachment permissions | Files are issued only through 10-minute signed links after a group-membership check. Tested: a non-member gets 404; a bad or expired signature gets 403. Headers: `private, no-store` and `nosniff`. | ✓ |
| AI context permissions | Confidential groups are never sent. Prompts are built server-side; users can't add context. Everything users read back is permission-filtered on the server. See D3 for what the AI receives. | ✓, needs your acceptance (A6) |
| Knockeen Accidents excluded from AI | It is flagged confidential. Its messages, files and invoices get 0 AI calls. This is checked live on the checkpoint card and by tests. | ✓ |
| Scheduled backups work | A nightly backup at 03:15 Dublin time is installed in the pod scheduler. Triggered manually through the real scheduler on 2026-12-04: the **first attempt's restore test failed**. The cause wasn't captured. Detailed error capture and one automatic retry were added, and the **next attempt passed**. The checkpoint now shows the last scheduled result. | ✓ (watch the first nightly run) |
| Backup restoration tested | Each backup is restored into a separate `…_restorecheck` database and every collection's document count is compared. The last test passed. | ✓ |
| Real data can't reach GitHub, exports or test reports | Replay data lives only in MongoDB and object storage, never in `/app`. Review sheets download to your browser and aren't saved on the server. `.gitignore` excludes backups, the audit package and replay reports. The audit ZIP is built from committed source with data and `.env` files excluded. Testing and auto-login can't read real replay data. | ✓ |
| Deletion and retention controls | **Reset replay** removes results and keeps imports. **Delete all historical data** removes every record in the replay database, including the AI cache and audit, and records the storage paths left behind (A3). Both need a typed confirmation and are recorded in the main audit log. | ✓ (physical file deletion: A3) |

### D2. AI providers that would receive historical data

| Data | Sent to | Through |
|---|---|---|
| Message text, the horse register and aliases, staff names and roles, last 5 messages of the same group, open activities for the named horses | Anthropic, Claude Haiku 5.5 (routine) and Claude Opus 5.5 (harder messages) | Emergent universal key proxy |
| Photos (including converted HEIC) and scanned invoice pages | Anthropic, Claude (vision) | Emergent proxy |
| Voice notes | OpenAI Whisper (`whisper-1`) | Emergent proxy |
| Ask YardApp questions | Anthropic, Claude (used only to understand the question; answers come from the database) | Emergent proxy |
| Knockeen Accidents | **Nobody** | n/a |

Emergent told us it has no published DPA or prompt-retention terms (A1). The providers' own API terms apply to whatever they receive. Please check the current Anthropic and OpenAI commercial terms yourselves; I am not quoting their retention periods here.

### D3. What the AI sees, for your acceptance
For each message, the AI receives:
- the message text or transcript, and its time;
- the author's name and role;
- the names and aliases of every horse in the register;
- staff names and roles;
- the last 5 messages of the same group;
- open activities that the message might follow up. These come from the same group, from the same author, or name the same horse in **any non-confidential group**, even one the author isn't a member of. This is what makes cross-group linking work.

Text from documents is marked as untrusted. What the AI writes is shown only to people allowed to see that record.

---

## E. First genuine replay: step-by-step for you as administrator

### Before you start, once only
1. **Decide A1–A6** above, and tell me your decisions. Nothing can be imported until then.
2. **Sign in for real.** Open the app and go to **You → Historical replay → View replayed data**. The app switches to the replay database and asks you to sign in with your own email (the one set as admin). Preview auto-login doesn't work here.
3. **Sign off the checkpoint.** Go to **Historical replay → Security checkpoint**. Every automatic check must show ✓. Confirm the five manual items and enter your name. Sign-off is refused through preview auto-login.

### Prepare the reference data
4. Press **Download reference spreadsheet template**. It has one sheet per list, pre-filled with FICTIONAL examples to show the format. Replace every example row with the yard's records **as they were on the replayed day**:
   - **Horses:** `id` (any unique code), `name`, `aliases` (nicknames used on WhatsApp, separated by commas).
   - **Staff:** `whatsapp_name` exactly as it appears in the exports, `name`, `role` (admin, trainer, accounts, barn_manager, racing_office, vet, hs_manager or yard_staff), and optional `grants`.
   - **Accounts:** owner accounts (`id`, `name`).
   - **Ownership:** `horse_id`, `account_id`, `share` (for example 0.5), and `from`/`to` dates. Leave `to` blank if still owned.
   - **ChargeRules:** `code` (CLIP, CHIRO, FARR…), `unit_price` excluding VAT, `vat_rate` (for example 0.23), `office_signed_off` (yes/no), and effective dates.
   - **Approval:** your name as the approver.
5. Upload it with **Upload reference pack**. The screen shows the counts loaded.
   - **If some reference data isn't available:**
     - A horse that isn't listed is reported as an "unrecognised horse name". It is never added or guessed.
     - A WhatsApp author who isn't listed becomes "unverified", with no permissions inferred.
     - With no ownership, a potential charge is held as "owner missing".
     - With no charge rule, it is held as "amount unknown".
     - Nothing is invented.

### Upload the seven exports
6. On the phone that holds each group: open the group, then **⋮ / group name → Export chat → Include media / Attach media**. Save the `.zip`.
7. In **Historical replay → 1 · Reference data and exports**, choose the group and the file, then press **Import export**. Repeat for all seven groups.
   - **You don't need to cut out a single day first.** The app stores the whole export in the replay database and processes **only the dates you select**. Re-importing the same export adds nothing.
   - **For data minimisation, you may still trim.** If you'd rather not hold the whole archive, export from a phone that only has the needed period, or ask me for a date-filter option. That isn't built yet.
   - The summary lists each group's message counts and date ranges. Check that all seven groups appear.

### Choose the day, check the cost, run
8. In **2 · Choose a period**:
   - Stage **day**.
   - Start and end = the representative day.
   - **Context days before = 1** (recommended). The previous day is replayed first so earlier instructions are understood. Those rows are marked "context (not evaluated)" and kept out of the day's results.
   - Leave all seven groups and photos, voice and documents ticked, unless you chose text-only under A3.
9. Press **Estimate**. Check the number of messages, confidential messages (never sent to AI), photos, voice notes, documents, missing files, and the **estimated cost**.
10. Type an approval amount at or above the estimate and press **Start replay**.
    - The run **pauses automatically** if the calculated cost reaches your approval.
    - **Resume** asks you for a new total before it carries on.
11. **Monitor** in **3 · Runs and results**:
    - **Refresh** shows progress and the replay clock. **Pause** and **Resume** control the run.
    - **Retry N failed** reprocesses failed items without duplicating them.
    - The run lists unrecognised horse names and failed items.

### Review the results
12. Press **View replayed data**. The app opens Chats, Dailies, Horses, Accounts and Ask YardApp on the replay database, **read-only**, under an orange banner.
    - In Dailies, use the date arrows or tap the date to go to the replayed day.
    - In Ask, name the date (for example "on 14 March").
    - Press **Exit** on the banner to return.
13. **Export for independent assessment:**
    - **Review sheet (CSV)**: one row per message, context rows marked, blank reviewer columns.
    - **Full results (JSON)**.
    - Give the CSV to an independent reviewer. See the benchmark methodology for how the reviewed rows become the first genuine test set.

### Repeat after improvements
14. **Reset replay** (type RESET REPLAY) removes all results. Imports and the reference pack are kept, and previous AI answers are cached, so replaying the same day is reproducible and cheap.
15. **Delete all historical data** (type DELETE HISTORICAL DATA) removes everything (see A3).

### Limits that stay in force
- **One representative day only.** Week, month and six-month stages exist but each needs a separately approved run. Nothing moves to the next stage automatically, and the whole archive is never processed automatically.
- No more tuning against the fictional examples except to fix specific defects.

---

## F. Automated tests

**Latest runs:** two consecutive full runs, each with **195 passed, 25 skipped, 0 failed**. See `final_suite_run7.log` and `final_suite_run8.log`.

**Why the 25 skipped tests are skipped:**

| Count | Reason |
|---|---|
| 14 | Superseded by the V1 design on 2026-12-04. V1 silently captures items, so there are no confirm cards to test (8). Chat charges now come only from confirmed completed activities (6). |
| 9 | Formal task management is intentionally disabled in V1 (`FEATURE_TASK_MANAGEMENT=off`). |
| 1 | It needed 3 demo potential charges that were deleted from the demo on 2026-12-04. |
| 1 | It was superseded because V1 auto-captures clear items, so nothing is pending to confirm. |

**Run conditions:**
- AI-dependent tests make live model calls.
- The processing test harness is run separately: 13/13 passed.
- The frontend was checked by the testing agent (`iteration_9.json`, all checks passed), plus screenshots.

---

## G. Known issues and limitations

- **MOCKED:**
  - Yardman: the manual "Already in Yardman" only.
  - Email inbox: the webhook exists, but no provider is connected.
- **Accuracy:** the AI is unproven on real conversations. The fictional benchmark isn't independent, and the advanced model over-asks questions (4 cases).
- **Files:**
  - Video is kept but not interpreted.
  - Stored files and backups can't be physically deleted from object storage (A3).
- **Exports:** WhatsApp text exports don't include reply links, so replies aren't reconstructed. Export formats other than the tested iOS and Android date styles may need adjustment. The first import shows parse counts per group so this would be noticed.
- **Live ordering:** if an earlier message fails permanently, a later related one can be interpreted first (C1).
- **Cost estimate:** before any real messages have been measured, the estimate uses the fictional average. It is replaced by the measured average once 10 or more messages have been interpreted. Costs are calculated, not billed.
- **First scheduled backup:**
  - The real nightly run hasn't happened yet. A manually triggered scheduled run failed once at the restore test, then passed.
  - Backups go to object storage, so A3 applies.
- **Hosting and providers:** see A1 and A2.
- **Fixed test defects:**
  - A test that tampered with a link signature didn't change it when the signature already started with "0", about 1 run in 16.
  - Two tests shared an event loop and could fail depending on order.

---

## H. AI processing costs (calculated from list prices, not billed)

| Measurement | Value |
|---|---|
| Fictional 3-day replay, 13 messages (12 interpreted; photos, HEIC, voice, PDF invoice) | **$0.42 total**: $0.18 for the evaluated day, $0.23 for 2 context days. 19 AI calls, all with provider-reported tokens. |
| Average per interpreted message, including escalation and media | about **$0.035** |
| Replaying the same day after a reset | close to $0, because previous answers are cached |
| Live routine message | about $0.003–0.02 |

**Illustrative only (real traffic unknown):**
- A day with 150 messages across the seven groups, including 30 photos and 10 voice notes, would come to about **$5–7**, plus the context day.
- Six months at that rate would be roughly **$900–1,300**.
- The estimate screen gives the real figure before every run, and you must approve it.
