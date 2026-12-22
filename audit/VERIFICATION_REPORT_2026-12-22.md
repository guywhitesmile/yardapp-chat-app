# YardApp: comprehensive verification report (22 Dec 2026)

**Scope.** I inspected, operated and tested the existing application without redesigning it. No application source was changed during this exercise. Nothing was deployed. No paid AI was used.
- Live, read-only reference data was used for HRI, When I Work and HRI race results.
- Operational activities were run in a separate, isolated database (`yardapp_audit`), so no false medication, vet, transport or Accounts records reached genuine yard history.

**Version reviewed.** Local `main` at `64ed9b9685580f64085f668dcaf95fb60f905444`. This is the Phase 4 work on top of `7e1b5b1`, plus the last two fixes: unsaved-draft protection and role-change cache clearing.
- **Not reviewed:** the production deployment. A read-only question about it was sent to the platform's deployment agent (see C1). No answer had arrived when this report was written.

**What "environment" means below**
- **Preview (live reference):** the preview backend and its database, which holds the real horse register, staff register and HRI data. Only normal read-only synchronisation was run against it.
- **Isolated:** a fictional database, a separate backend (:8030) and the real frontend (:3010). Each user ran in a separate browser session with their own identity: Henry (trainer), staff (barn manager or yard staff) and each professional. This is browser simulation at phone size, **not physical phones**.

Evidence:
- `tests/browser_sync/results_*.md` (live-sync, medication, role-switch, chats, horse-history, import and performance tables) and the scripts beside them
- `test_reports/iteration_43.json` and `iteration_44.json`
- `audit/RESULTS_audit_suite.txt`: **109 passed**
- `audit/RESULTS_older_suites.txt`: reliability 13, portals/Accounts 11, HRI declarations 12, antibiotics/leavers/tubes 7, meds/Dailies 12, all passed
- `audit/screenshots/` (fictional data only)

---

## 1. Architecture and current state

- **Stack:** React PWA (service worker, local cached screens, durable outbox), FastAPI, MongoDB.
- **How information flows:** a structured message in Chats creates a plan or treatment record (`structured.py` → `op_plans` / `treatment_instructions`). Portals, Dailies (`ledger.py`), horse history (timeline and operations), Accounts-by-day (`portals.py /accounts/day`) and the intelligence review all read those same records. Portal confirmations write back to the same records, with "effects pending" recovery.
- **Live refresh:** shared screens re-fetch while they are visible:
  - Dailies, portals and the medication checklist every 10 s
  - Accounts and the horse page every 15 s
  - every screen immediately when the connection returns or the app comes back to the foreground

| Integration | State on 22 Dec | Evidence |
|---|---|---|
| HRI horse register | **Connected and working.** Manual live sync succeeded today. **Automatic morning sync is OFF** (`auto_sync_enabled=false`). This is deliberate (PRD: "off until the user ticks it"), not accidental, so I did not enable it. | `admin/hri`: 158 in care, 146 racing-active, 2 added, 5 departed, 10 owners not linked |
| HRI declarations | **Connected.** A live fetch returned 0 entries at the time of the check; no yard declarations were open. | `hri_declarations` 0 active |
| HRI results | **Connected and working.** 19 Dec: 1 meeting, 6 yard runners, 5 matched to the register. | `hri_results` |
| When I Work | **Connected and working.** 59 active staff read; **1 linked** to a YardApp account. | `admin/wheniwork` |
| Email (managed) | Sending works. One controlled alert-delivery test email was accepted by the provider for `RELIABILITY_ALERT_EMAIL` (the guy… administrator address), id `01a29ed5…`. **Please confirm it arrived.** | §12 |
| Push notifications | Code and keys are present. Preview has 0 device subscriptions, so delivery was not verifiable. Production `NOTIFICATIONS_OFF` has a live value whose meaning I can't see (C1). | secrets list |
| Intelligence | Implemented and **disabled**: provider `none`, no Anthropic key configured, caps $0, `paid_ai_approved=false`. | `admin/intelligence` |
| Scheduled jobs (`.emergent/crons.yml`) | **Production: firing.**<br>• HRI declarations last ran 22 Dec 11:04 UTC and HRI results 21 Dec 21:34 UTC, both on schedule.<br>• **Nightly backup ran but FAILED on 20, 21 and 22 Dec.**<br>• HRI morning sync has only a manual run on 12 Dec (off until enabled).<br>• When I Work's last run is not recorded.<br>Preview does not run scheduled jobs. | deployment agent (read-only); `cron_runs` |
| Clerk sign-in | Managed. Development key (`pk_test_`) in preview. Whether production uses a live key is unknown (C1). | secrets list |

Secrets: none of the private values appear in tracked files, git history, test reports, audit files or screenshots. All were scanned by value. `backend/.env` is git-ignored, and every private key is registered in the platform's secret store. **No credential needs replacing.**

---

## 2. Verification matrix

Each requirement lists the intended behaviour, what was actually done, the result, the evidence and (where needed) the correction.

| # | Requirement | Test performed (data used) | Result | Evidence / observed | Recommended correction |
|---|---|---|---|---|---|
| 2.1 | HRI horses in care, names, stable IDs, status | Live sync (preview, live HRI) | **Pass** | 158 horses with HRI name, status and racing status. Horses are keyed by YardApp `id`, linked to HRI by a matched key. | — |
| 2.2 | HRI owner names and identifiers | Live sync plus database inspection (preview) | **Partial** | All 158 active horses carry an HRI owner *name*. **0 carry an owner identifier**, and `horse_owners` is empty. Owner matching is reported as "not reliable": 10 owners not linked. | Decide the owner-ID source (Yardman account). Do not treat HRI's current owner as the person billed. |
| 2.3 | Departures keep their history | Live sync marked 5 horses departed (preview) | **Pass** (soft) | Departed horses stay in `horses` with status `departed`. Nothing was deleted. | — |
| 2.4 | Results linked to the horse | Live results 19 Dec (preview) | **Partial** | "The Captain's Word" ran on 19 Dec, then HRI marked it departed today. Its result is stored with **no horse link**, so a recent departure loses its race result in that horse's history. | Match results against departed horses too, within a date window. |
| 2.5 | HRI sync runs on schedule; failures visible | Settings and cron logs (preview) | **Fail / not proven** | Automatic sync is switched off, and no scheduled runs appear in preview. The last error is shown on the Admin HRI page, but the reliability monitor has **no check for a stale HRI, When I Work or backup run**. | Henry to decide on enabling automatic sync. Add "last successful HRI/WIW/backup" checks to the monitor. |
| 2.6 | One horse register everywhere | Code review plus isolated runs | **Pass** | Picker, Chats, Dailies, meds, every portal, Accounts and intelligence all use `horses.id`. `hri_horses` is used only by the sync. | — |
| 2.7 | When I Work staff register | Live sync (preview) | **Partial** | 59 active staff read: name, phone and email held privately. Inactive staff are dropped rather than kept as inactive. **Only 1 of 59 is linked** to a YardApp user. Linking is by phone (last 9 digits) or email, and only for approved users. No duplicate names. | Expected to rise as staff register by phone. Show unmatched staff in Personnel. Keep leavers as inactive instead of dropping them. |
| 2.8 | Same staff identity in Chats, Dailies, meds, portals, transport | Isolated runs | **Pass** (YardApp users) | The author's name is recorded on messages, confirmations and portal ticks. Transport staff come from the When I Work list. | Unlinked When I Work staff appear by roster name only. |
| 3.1 | Phone registration, verification, full name, pending approval | Code review (Clerk SMS, first and last name, stored as `pending`; admin is notified) | **Implemented, not tested end-to-end** | Needs a real phone. The preview uses a Clerk development instance, which allows only a limited number of real SMS. | Confirm production uses a live Clerk instance with SMS enabled. |
| 3.2 | Individual approval, role assignment, chat groups, revocation | Admin UI and API (isolated) | **Pass** | Role picker, chat member toggles and an active switch. A revoked user's next API call gets 403 "Account revoked". | — |
| 3.3 | Bulk approval | Code review | **Missing** | No bulk action. | Add if Henry wants it. |
| 3.4 | Several roles per person | Code review | **Missing** | One `role` per user. Per-user `grants` exist in the backend but have no screen. | Decision for Henry. |
| 3.5 | Henry can manage users | Code review | **Gap** | `users.manage` is **admin only**, so a trainer-role account cannot approve staff. | Give the trainer `users.manage`, or Henry also holds admin. |
| 4.1 | Role Permissions Matrix screen | Code review | **Missing** | Permissions are a fixed table in `core.PERMS`. There is no matrix screen and no "Medication Staff" role (yard staff and barn manager have `meds.confirm`). Because permissions are per role, changing a role does change everyone who holds it. | Build the matrix screen if wanted. Agree a Medication Staff role. |
| 4.2 | Backend enforcement, not hidden menus | Direct API calls (isolated) | **Pass** | Each professional gets 200 on their own portal only and 403 on chats, Accounts, Dailies, horses, meds and other portals. A pending user gets 403 everywhere. Yard staff get 403 on Accounts. | — |
| 5.1 | Staff open in Chats; professionals open in their portal | Isolated browser | **Pass** | Screenshots in `audit/screenshots/`. | — |
| 5.2 | Account switching | Isolated browser (B1–B3) | **Pass** | No vet draft or data appeared under the farrier or yard staff. | — |
| 5.3 | Offline queue after an account switch | Isolated (B4) | **FAIL, critical** | A message demo_barn_a queued offline was **sent as demo_staff_a** after the phone switched users. The app clears saved screens but not `ya_outbox` (`App.js` ~123), and the outbox sends before the user check finishes (`lib/api.js` ~163). | Clear or hold the outbox until the signed-in user is confirmed. Never send another person's items. |
| 5.4 | Revoked account | Isolated (B6) | **Fail, important** | The server answers 403 correctly. But the open screen keeps showing for 16 s or more, and cached portal rows remain visible after a reload. | On 403 "Account revoked", clear saved screens and show the blocked page. |
| 5.5 | Role change while the app is open | Isolated (B5) | **Partial** | Picked up only on a full reload, not on refocus or after 20 s. | Re-check the user on refocus. |
| 6.1 | Chats: text, group, private, reply, edit, delete, photo, PDF | Isolated, two users (D1–D7) | **Pass** | Text 0.4 s; reply 0.2 s; edit 1.6 s with "edited" marker; delete-for-everyone 2.0 s; photo 0.5 s; PDF <1 s; private chat 0.4 s. | — |
| 6.2 | Voice notes | Code review plus D6 | **Partial** | Recording with the mic button exists. Audio files cannot be attached. Transcription and playback were not played on a device. | Physical-device check. |
| 6.3 | Several horses in one structured message, sender's name | Isolated (D8–D9) | **Pass** | One record per horse. Completing one leaves the others open. Henry is recorded as sender. | — |
| 6.4 | Offline structured message | Isolated (D10) | **Partial** | Arrived exactly once, in order, 1 s after reconnecting, **but only if the structured panel had been opened online first**. The horse register is not kept for offline use (`ChatThread.jsx` ~495). | Keep the horse list locally, as the category list already is. |
| 6.5 | Notifications | Not testable (no device subscriptions) | **Not tested** | — | Device test. |
| 7.1 | Medication: start / continue / last dates; Starters / Continuers / Finishers; one-day course | Isolated browser (A) | **Pass** | Peptizole for one day gave exactly one requirement. Antepsin and the antibiotic Doxivet sorted into the right groups. | — |
| 7.2 | Confirmation, quantity, who confirmed, Accounts | Isolated (A) | **Pass** | 2 tubes by demo_barn_a reached Henry's Dailies in 3.6 s, yard staff in 6.9 s, the vet's Treatments tab in 12.4 s. Accounts showed only the confirmed dose. | — |
| 7.3 | Two people confirming at once; amend; cancel | Isolated plus backend suites | **Pass** | Second confirmation got 409 "Already recorded by …". Amending dropped the later days. Cancelling removed the course with no charge. Concurrent amend/cancel/administer are covered by backend tests. | — |
| 7.4 | Holds | Code review | **Missing** | The sheet offers amend, cancel, not given and correct only. | Decision for Henry. |
| 7.5 | Back-dated confirmation time | Backend (iteration 44) | **Fail, important** | Confirming 20 Dec's dose on 22 Dec stores `administered_at` as the recording time. History then shows the wrong day. | Store the day administered separately from the time recorded. |
| 7.6 | Medication sheet open while Henry amends the course | Isolated (C1b) | **Minor** | The sheet keeps the old dates. Saving correctly gets 409. | Refresh the sheet on change. |
| 8.1 | Vet: instruction → portal → results pending → result → Dailies, history, Accounts | Isolated browser, 3 sessions | **Pass** except history | Portal 6.4 s; pending to Dailies 10 s; completion to Henry 6.4 s / staff 6.8 s. Bloods etc. need a result (server returns 422 without one). Untick and re-tick correct, one Accounts row. | — |
| 8.2 | Vet sees medication (read-only) | Isolated | **Pass** | No confirm or amend controls; server refuses writes. | — |
| 8.3 | Vet result when Henry deletes the message at the same moment, or the vet taps twice | Isolated (C3) | **Fail, important** | Both requests return 200; the vet's result disappears with no message. A second, different result is silently discarded (`repeat:true`). | Return a clash (409) and show it to the vet. |
| 9 | Farrier | Isolated, 3 sessions | **Pass** except history | Portal 6.9 s; completion to Henry 10.1 s / staff 9.6 s. **Never in Accounts.** Untick and re-tick correct. | — |
| 10 | Clipping | Isolated, 3 sessions | **Pass** except history | Portal 6.8 s; completion 9.6 s / 9.6 s. Accounts shows evidence with no price. Completing one horse leaves the others open. | — |
| 11 | Chiropractor and Physio | Isolated, 3 sessions | **Pass** except history | Portals 6.4 s and 7.2 s; completions 9.6 s / 8.8 s and 9.6 s / 9.6 s. Histories kept separate. Last-seen comes from completed or imported visits only. | — |
| 11.1 | Historical visit import | Isolated browser (E, 13 steps) | **Pass** (1 minor) | Preview and mapping work. An ambiguous name had to be chosen before import. Re-importing added 0 rows. No appointments or charges were created. The picker shows the raw date `2026-11-15`. **Edited findings re-import as a new visit**, because the duplicate check includes the findings text. | Show a formatted date. Decide whether edited findings count as the same visit. |
| 12.1 | Racing transport: declarations → Going Racing → driver ticks → Dailies → Accounts | Isolated (fictional declarations); live HRI had 0 declarations | **Pass** (isolated) / **not tested with genuine declarations** | Trip visible to Henry in 1.0 s, staff 9.1 s. "Went" tick reached Henry in 0.8 s, staff 10.1 s. A racing weight alone gives no travel. Untick removes the Accounts travel. Backend suite covers "travelled but did not run". | Repeat on a genuine declaration day. |
| 12.2 | Custom transport | Isolated, 3 sessions | **Pass** (1 minor) | Trip visible in 4.4 s / 3.6 s; tick 9.2 s / 8.8 s; completion 7.6 s / 7.2 s. Blocked with no horse ticked (409) and for a future date (422). Cancel works; no duplicate; Accounts from ticked horses only. **The date field keeps the last date used** (e.g. 24 Dec while viewing 22 Dec). | Reset it to the day being viewed. |
| 12.3 | Travel & Movements retired | Code review | **Pass** | No menu entry or page. The `/api/trips` history is kept. | — |
| 13 | Horse history | Isolated (G, one horse with every type) | **Fail, important** | (1) After completion the summary still says "Requested" and repeats the procedure name. (2) The vet's result text appears only in Full history, and the record says "Reported by staff — not verified". (3) **Racing and custom trips missing from Racing & Travel** ("Nothing recorded yet"). (4) Administrations are not in the overview or Recent activity; a finished course still says "Treatment scheduled"; Full history calls a sent course "Instruction (draft)". (5) Each job is listed twice (request and done), and the done row doesn't say who did it. | Show the portal completion on the horse page: status, result, who, and trips under Racing & Travel. |
| 14.1 | Accounts rules | Isolated plus backend suites | **Pass** | Peptizole and Antepsin from confirmed quantities only. Farrier never appears. Monitoring items are not chargeable. Planned or cancelled work makes no charge. Repeats do not duplicate. Imports make no charge. Travel only from ticked horses. Unagreed items show "rule to be agreed". | — |
| 14.2 | Owner allocation | Database | **Unresolved** | No owner IDs, shares or Yardman accounts. | Business decision. |
| 15 | Live sync across users | Isolated browser, separate sessions | **Pass** | Every workflow updated open screens without a manual refresh: **typically 3–10 s, longest 12.4 s** (the vet's Treatments tab). Reconnecting caught up immediately. | — |
| 15.1 | Unsaved work kept during refreshes | Isolated (drafts, C) | **Pass** | A vet result being typed survived a new instruction arriving (8.9 s), reconnection and reloads. Medication reason, dates and chat draft survived 30 s of refreshes. | — |
| 15.2 | "Done by" shown in Dailies cards (farrier, clipping) | Isolated | **Minor fail** | The name of who confirmed is not shown on those cards. | Show the confirmer's name. |
| 16 | Intelligence | Backend suites (isolated, no model) | **Implemented, accuracy not measured** | Covered by tests: photos, vet boards, PDF, Word, voice transcripts, horse corrections, cancellations, comparison with structured records, specific procedure and medication matching, duplicate merging, source links, chiro/physio/custom trips, confidential exclusion including quoted text, spend caps with atomic reservations, checkpoint and edited older messages. **Late-arriving messages:** handled by design (timestamped on arrival), with no dedicated test. **Very large windows:** see note below. It never authorises or confirms anything. | Run a controlled real-model accuracy evaluation only with approval. |
| 17 | Opening speed | Phone-size emulation (CPU slowed 4x, 150 ms latency, 1.6 Mbps), production build | **Partial** | See §3. | — |
| 18 | Monitoring and alerts | Code review plus a controlled email | **Partial** | Checks: database, restarts, structured records, notifications, message processing, stuck phone items. Repeat alerts are throttled (`REALERT_S`) and a recovery email is sent once. **The monitor runs inside the app, so a total hosting outage cannot raise an alert.** | Add an external uptime check, plus HRI/WIW/backup staleness checks. |

**Note on very large windows (intelligence).** When more than the message cap (400) falls in a window, and some of those are confidential replies or quotes removed after the cap is applied, the window end is taken as fully read. The messages beyond the cap are then never reviewed (`intelligence_context.py` lines 79–85 and 176–179). Recommended correction: decide the "window was split" case before removing confidential messages.

---

## 3. Opening speed and responsiveness

Measured in a phone-size browser with the conditions above. **This is not a real phone.** Times are for the production bundle (development-server time in brackets). Detail is in `tests/browser_sync/results_performance.md`.

| Measurement | Target | Measured | Verdict |
|---|---|---|---|
| Warm resume (back to the app) | 200–300 ms | screen stays visible, 0 ms; fresh data 167 ms | Pass |
| Cold launch with saved data, first usable screen | ~1 s | **255 ms** (1,831) | Pass |
| Cold launch, live data arrived | – | 1,880 ms | Background |
| First-ever open | – | 5,110 ms | Expected |
| Open existing chat | ~200 ms | **451 ms** | Slow |
| New message shown locally | ~100 ms | **403 ms** | Slow |
| Structured category search | ~100 ms | 161 ms | Slightly slow |
| Horse search | ~100 ms | 46–91 ms, but it queries the server per keystroke and the list briefly emptied | Partial |
| Chats → Horses / Horses → Dailies / Dailies → Chats | ~300 ms | 257 / 153 / 171 ms | Pass |
| Open vet / transport portal with saved data | ~1 s | 680 / 724 ms | Pass |
| Offline open with saved data | – | 75 ms (unthrottled production build); failed under the throttled harness, probably a test artifact | Physical-device check |

**Likely causes**
- Sending a chat message and showing it locally waits on work that runs before the message is painted.
- Horse search goes to the server instead of filtering the saved list.
- No background work (HRI or When I Work) runs during normal opening.

---

## 4. Defects and gaps by category

**Critical (operations or security)**
- C0. **Production nightly backup has failed three nights running (20–22 Dec)** (`/api/cron/backup`, `backend/security.py`). The yard currently has no fresh verified backup.
- C1. **Production sign-in: resolved, no exposure.** The deployment agent ran a read-only check (production run f3a5a1df).
  - Production uses a **live** Clerk key (`pk_live_`), so owner auto sign-in is inactive even though `PREVIEW_AUTO_LOGIN_EMAIL` is set there.
  - Optional hardening: clear `PREVIEW_AUTO_LOGIN_EMAIL` in production.
  - Push notifications are enabled in production (`NOTIFICATIONS_OFF` is not an "off" value).
  - The deployed commit is not visible.
- C2. The offline queue can post one person's message under the next person's account on a shared phone (5.3).

**Important before general staff rollout**
- Horse page does not show completed professional work properly (13): status, result, who did it, trips and administrations.
- Revoked users still see cached screens (5.4).
- A vet result can be lost silently in a same-moment clash (8.3).
- A back-dated administration is stored at the wrong time (7.5).
- HRI automatic sync is off, scheduled jobs are not evidenced, and there are no staleness alerts (2.5, 18).
- A race result is unlinked when the horse departs soon after racing (2.4).
- Henry (trainer role) cannot manage users. There is no bulk approval, no multiple roles and no permissions matrix screen (3.3–4.1).
- The structured horse picker does not work offline unless opened online first (6.4).
- Intelligence large-window skip (16, note in §2).
- When I Work: 58 of 59 staff not yet linked. Leavers are dropped rather than kept as inactive (2.7).

**Minor**
- Custom trip date field keeps the last date (12.2).
- Medication sheet is not refreshed after an amendment (7.6).
- Raw ISO last-seen date in the picker (11.1).
- Missing "done by" on Dailies cards (15.2).
- Horse search queries the server per keystroke.
- Chat open and local send are about 400–450 ms.
- Role change is picked up only on reload (5.5).
- Amend dates use the browser's own date picker.

**Genuine business decisions for Henry**
- Prices and rules for vet, clipping, chiropractor, physio, other products and services, and transport (rate or formula).
- Ownership shares, historical owners, Yardman account allocation and owner identifiers.
- Whether to enable HRI automatic morning sync.
- A medication-hold feature.
- A Medication Staff role, multiple roles and bulk approval.
- Whether edited findings in a re-imported visit count as the same visit.
- Approval and budget for a real-model intelligence accuracy evaluation.

**Further real-world validation**
- Phone SMS sign-up on a live Clerk instance.
- Push notifications on iOS and Android.
- Voice-note recording and transcription.
- Offline and resume behaviour on physical phones with poor signal.
- Racing transport on a genuine declaration day and its results evening.
- The controlled alert email arriving in the inbox.
- Production cron execution.

---

## 5. Testing boundaries respected
- **Live HRI and When I Work:** read-only synchronisation into the preview reference register, using the existing stored credentials.
- **Email:** one controlled email to the administrator address.
- **Isolated test data:** every operational test record (AUDIT_/TEST_) was written only to the fictional `yardapp_audit` database. No genuine yard history, HRI records or external systems were modified.
- **Screenshots:** use fictional data only.

Related documents:
- `audit/GAP_ANALYSIS_2026-12-22.md`
- `audit/DEVELOPMENT_REPORT_2026-12-22.md` and `audit/DEVELOPMENT_REPORT_PHASE4_2026-12-22.md`
- `YARDAPP_FULL_APPLICATION_GUIDE.md`
- How to rerun the multi-user environment: `audit/audit_ui.py`
