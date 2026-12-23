# Independent YardApp acceptance audit — 23 December 2026

## Decision
**Core structured-input-to-portal workflows are sound in isolated tests. Full staff rollout is not recommended until the confirmed data-integrity and shared-network failures below are corrected and the physical device / deployment checks completed.** This is an independent audit, not a feature implementation or approval to deploy.

Exact source: `23rd-dec`, commit `6cc29386a19aa9d0bcbf7af6b9590ad55da01907`. Audit branch contains only test scripts, GitHub Actions workflows and this report. Nothing changed in the production application, real horse/owner/staff records, or existing application branches.

## Evidence and how to reproduce
All write tests used an isolated MongoDB with fictional records and a separate identity per staff member, trainer, admin, vet, farrier, clipper, chiropractor, physio and driver. Browser tests ran the built app in 390×844 mobile Chromium against the real backend and test database. Clerk was replaced only in the throwaway runner by a test-auth adapter (X-Audit-User); Emergent optional development packages were omitted in the runner. These are not real SMS logins or actual iPhones. Production and live preview were not used for write tests. No paid inference, real alerts, or live external sync was executed by these runners. No claim is made that the actual deployed host uses precisely this commit.

| Test layer | Result | Run |
| --- | --- | --- |
| Existing audit regression suite | 127/127 passed | [51372727779](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51372727779) |
| Independent API workflow matrix | 235/239 passed; 4 failures below | [51372727779](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51372727779) |
| Additional adversarial state and active-horse tests | 0/15 passed; 15 reproductions of failures | [51373689370](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51373689370) |
| Independent shared-IP staff load | 0/1 passed | [51374628903](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51374628903) |
| Mobile browser structured entries and racing/custom transport | 63/66 first run, remaining three passed on fresh-run recheck; 66/66 eventually | [51372916819](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51372916819), [51374794345](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51374794345) |
| Standalone validation permutations with actual extracted validator and mocked DB/reference calls | 14,309 input cases; 14,308 expected outcomes, one inactive-horse mismatch confirmed by full API tests | `audit/independent_validation_permutations.py` |
| Admin/main screen browser checks | 24/24 focused recheck passed (3 input rechecks, 8 tabs, 3 staff actions and 10 main views). Bulk approval, secondary role and revoke/restore passed. | [51374794345](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51374794345), [51375806249](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51375806249) |
| Current-version multi-user live Dailies, horse profile and Daily Accounts | 15/15 passed. 5 suppliers × 3 confirmation checks. | [51376513933](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51376513933) |
| Additional legacy browser-sync scripts | 117/127 explicit recorded PASS/FAIL checks passed. 10 failed assertions (8 stale medication-form cascade, 1 stale offline form selector, 1 last-seen format comparison) and an additional secondary performance script aborted on missing :3011 dev/test server. Raw results preserved. | [51374280232](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51374280232) |

Backend/regression count: 362 passed, 20 failed of 382 tests (including one network stress test). Failures group into causes, not 20 unrelated defects. The original matrix run had harness errors reading the projected Dailies name field and Leavers container; these were corrected in the audit scripts, not product code. The corrected run is the reported result. The test scripts use distinct identities, not an admin impersonation toggle; the provider auth mechanism itself is substituted.

The revised current-version medication completion and offline first-open recheck is [51377931250](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51377931250). It is still running at this report cutoff and not counted as passed. The previous confirmed API and UI-entry results stand independently.

## Coverage by form
| Structured category | Real API workflow coverage | Mobile input coverage |
| --- | --- | --- |
| Vet Board | 20 normal procedures passed; wrong completion target and missing required results fail advanced tests | 20/20 primary procedures passed |
| Farrier | 80 normal activity + feet choices passed; advanced status mis-targeting fails | 10/10 activities eventually passed |
| Clipping | 54 normal clip/sedation/omission choices passed; advanced status mis-targeting fails | 8/8 clip types |
| Chiropractor | 1 normal supplier journey and multi-horse tests; completion dates / last seen | 1/1 |
| Physio | 1 normal supplier journey and multi-horse tests; completion dates / last seen | 1/1 |
| Stomach Scope | 1 normal supplier journey; pending-results report incorrectly completes | 1/1 default request |
| Peptizole, Antepsin, Antibiotics | 6 dated-course cases; existing medication tests including concurrent confirmations; visiting vet view-only | 1 Peptizole, 1 Antepsin, 3 antibiotic choices |
| Other Medication | 6 statuses, no invented administration or charge | 1 |
| Bandages / Dressings | 35 type × status cases | 7 types |
| Trot-up | 9 instruction/result cases | 1 default |
| Weights | 4 request/measurement cases | 2 numeric examples |
| Leavers | 8 quantity/temperature cases | 4 amounts |
| Temperatures | 3 bounded measurements | 2 examples eventually passed |
| Left oats behind | 1 | 1 |
| Going Racing | Existing regression tests; fictional HRI declaration through actual Racing form and driver ticks | 1 complete racing scenario |
| Multi-horse | 6 additional supplier cases, completion of one does not tick or charge others | individual UI cases + prior read-only picker inspection |

17 actual structured categories (Going Racing included). The standalone validator exercises selectable enumerations, optional omissions, conditional fields, bounds and representative dates/text; this is not 14,309 end-to-end UI/database journeys and does not exhaust infinite text/date combinations. Full API matrix verifies actual persistence, projected Dailies for both authorised viewers, horse work record, and Accounts. Each normal supplier test checks a different supplier cannot access/tick another's portal; required results are required in normal portal path; duplicate tick idempotency; author, result and notes; manual prices remain unresolved; farrier is never charged. 157 normal supplier cases passed (20+1+80+54+1+1). The six multi-horse cases passed. Current UI cases post through Chats and tick through separate supplier browser sessions. For the race trip, driver selects declaration-linked horses and records weight. Custom driver trip creates a destination, 64 miles, staff and horses, records 498 kg, marks one horse travelled and completes; both Dailies API and horse history agree, Accounts includes only travelled horse. No real HRI declaration or travel occurred.

## Current-version multi-user visible-screen test
Six isolated browser pages per test: Henry Chats, Henry Dailies, staff Dailies, assigned professional portal, Henry individual horse and Daily Accounts. The instruction was posted through actual Chats; supplier entered findings/notes as appropriate and clicked the actual portal tick. The horse section and Accounts were verified on screen (not just API). The browser run captured screenshots in its artifact.

| Portal | Henry Dailies delay | Staff Dailies delay | Horse section | Accounts |
| --- | ---: | ---: | --- | --- |
| Vet | 0.18 s | 10.31 s | Pass, result and notes | Pass |
| Farrier | 9.81 s | 10.31 s | Pass, notes | Pass, excluded |
| Clipping | 9.81 s | 9.81 s | Pass, notes | Pass |
| Chiropractor | 9.81 s | 9.81 s | Pass, result and notes | Pass |
| Physio | 9.81 s | 9.81 s | Pass, result and notes | Pass |

Delay measured after portal POST returned, on already-open Dailies without manual refresh. 15/15 checks passed. These small isolated measurements are not production latency guarantees. Racing and custom transport were submitted/completed through separate mobile interfaces in the 66-case run, and both Dailies/horse/Accounts API responses were checked as described above; this particular additional live-screen run focused on five professional portals.

## Additional existing multi-user browser scripts (separate replay; no double counting)
117 of 127 recorded PASS/FAIL checks passed. All five job portal workflows (including pending results and correction ticks), both racing and custom transport, standard text/replies/edits/deletions/photo/PDF, voice upload API, direct message, three-horse independent completion, access matrix, historical visit imports and concurrent unsaved input tests confirmed appropriate behavior. Racing weight and Went updates on Henry and staff were observed in 9.3–9.7 s. Custom trip creation, completion, cancellation, future trip rejection and no-charge-on-cancellation passed; completion reached both open Dailies in 9.3 s. Historical import preview/ambiguity, import-once, last-seen and no appointment or charge passed. The assertion for last-seen picker expected an older date format but the actual text was 'Ardmore Ladlast seen 15/11/2026' — the correct date, with a potential formatting/readability concern, not data loss.

The raw legacy run has 8 medication failures because an old button 'structured-add-to-list' was removed with the new bottom sheet, then no courses had been created for downstream assertions; plus an offline structured entry test using the same obsolete selector. Two normal text messages queued offline arrived once each in order. All current-version medication input cases and API confirmation cases pass independently; current-version UI tick and offline structured entry should be rechecked with updated selectors. The second performance script tried a server at :3011 that this test workflow did not start, so its aborted run is not an application failure. The first admin script incorrectly checked membership in the channel document instead of membership collection; corrected administration run passed.

Observed single-run browser speed, not production/device guarantee: initial empty-storage open 7.414 s, cached cold reopen 594 ms, warm resume content visible immediately (0 ms), open chat 363 ms (target 200), sent message visible 445 ms (target 100), category search 115 ms (target 100), switching sections 166–245 ms (target 300), horse search 59–67 ms (target 100). Cold offline launch with cache did not render within 15 s in the simulated runner; investigate on actual PWA/phone rather than certify offline startup. Initial portal opening ~7.3 s (empty cache); cached portal reopen 487–528 ms. First-launch and offline-launch measurements are confounded by test authentication and local build/hosting, but they do not prove the user's instant-open goal. The app's immediate warm reopen is promising. These timings are separate from automatic data propagation.

## Release-blocking findings

### P0/P1-1 — Advanced chat status can close the wrong work
Reproduce: same horse, earlier Bloods request, today's X-ray request, post today's Bloods as Completed. Actual persisted records: Bloods remains planned, X-ray becomes reported_completed. Other procedure order also fails, plus Farrier front shoes vs replacement shoe and Clipping Full vs Trace with cancellation/postponement/completion. Total nine failures. Root logic reconciles by insufficiently specific identifiers. Even if the earlier date is ambiguous, unrelated procedures must never change. 
Acceptance: attach correction to a specific existing activity or safely require clarification. Exact horse, category, procedure/type and service occurrence must agree; preserve other work unchanged. Test separate visits, same day vs across dates, repeated status and multi-horse entries. This is a risk for Dailies, provider portal, horse history and Accounts, not a cosmetic defect.

### P0/P1-2 — Required vet findings can be bypassed via Chat
Normal vet portal completion correctly rejects missing results. However posting advanced Completed directly from Chat marks each of seven result-required procedures complete without findings: Stomach scope, Bloods, X-ray, Tracheal wash, Xray back, Xray + treat back, Scope. The separate Stomach Scope Record result / Result pending path also writes done instead of pending. Total eight failures. 
Acceptance: backend invariants apply whichever route submits work; pending stays pending, only real results mark required jobs complete, no chargeable completion when result is pending. Keep the existing straightforward request-by-default interaction.

### P1-3 — Inactive horses can be instructed through the server
Fresh instructions for horses marked departed and archived were accepted and appeared in today's vet portal. Two API reproductions; isolated validator likewise accepts a left horse. Existing UI filters are not a server guarantee.
Acceptance: current operational requests for inactive/merged horses are forbidden; historical records retained; explicit approved historical-entry path only if intended. Honor real HRI identifier and status; don't delete or arbitrarily merge existing history.

### P1-4 — Ordinary shared-network use can prevent sending messages
59 distinct authorised fixture staff shared one source IP, issuing one GET /channels per staff per 4 seconds for 15 rounds (885 calls). 600 passed (200), 285 were rejected (429); three attempted chat messages at the cap were also rejected (429). This matches the global per-IP 600/60s server limiter and the foreground refresh cadence. Actual production effect depends on gateway/proxy source-address handling. Even at isolated lower traffic, the first long mobile browser run saw two temperature scenarios interrupted around a 429; both worked on a fresh recheck. Initial browser evidence includes a Rate limit exceeded opening screen; the Hind shoes attempt showed only the seven basic category buttons even after Show more, suggesting the extended form list failed to load on that attempt. All three passed on a fresh session; no conclusion that the transient was fixed. 
Acceptance: design appropriate authenticated-user/route protection and reduce wasteful polling; preserve abuse protection. Repeat test with all 59 users, normal foreground Dailies/chat/horses, message posting under load. No denied normal operation, no lost/duplicated sends; report actual latency and error rates.

## Mobile usability and other limits
- Visual review of 25 fictional cross-screen screenshots confirms the tested new entries show matching completion, names, notes/findings, correct section and no obvious clipping on 390×844. Several pre-seeded older demonstration items show 'Done' in Dailies yet unticked in the professional portal (e.g. fictional earlier clipping/chiropractor reports). Those are not the newly created test entries; the fixture setup may have inserted records without the canonical tick. Check legacy records separately; not scored as a newly reproduced structured-work defect.
- Read-only live preview: all forms accessible; horse suggestions hide the footer during horse selection, restore it afterwards; actual mobile Chromium assertions for the structured browser journeys verify this. Actual iOS soft keyboard and viewport still need physical-device verification.
- Custom trip has a long list of horse/staff option chips without a search, awkward for a ~158-horse/59-person yard. This is a usability finding, not a failed trip record. Some native browser date fields display mm/dd/yyyy in the audit screenshot; localized actual iPhone display not verified.
- Eight Admin tabs loaded, permissions table displayed, bulk approval and Work membership saved, secondary role assigned, revoke refused server requests, and restore succeeded. Initial checkbox assertion measured before the controlled UI's asynchronous server response; the corrected audit-only test awaited the actual PATCH and passed. Do not infer real onboarding or SMS from fixtures.
- Genuine HRI roster, declarations, When I Work connection, scheduled backup restore, push/email delivery, real shared-device storage eviction and iOS offline queue and current production config are not independently validated by these isolated test runs. Previous Emergent live checks are separate evidence and not substitutes for this audit. Actual business prices, allocation and Yardman mapping remain intentionally unresolved.
- Paid AI was off. No genuine model accuracy, spending or confidentiality of the deployed provider request was measured in this audit.
- This is not exhaustive proof of all application functionality. It is finite reproducible coverage with an explicit untested list. No application changes were made to hide failures.

## Handover
Fix the confirmed failures, preserve existing workflows, do not redesign, rerun these exact tests on the corrected commit, and run a phased physical-device and deployment check before staff rollout. Require a clear report of any failing or untested case; do not mark it as passed. No feature expansion is necessary to address these results.
