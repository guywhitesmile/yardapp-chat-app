# Feature implementation status (as of 2026-12-04)

Legend:
- **TESTED**: fully implemented, with automated or testing-agent coverage that passed on its current form.
- **IMPL-NOT-FULLY-TESTED**: implemented, but coverage is partial, old (from before later changes) or limited to the happy path.
- **PARTIAL**: some of the intended behaviour is missing, or there are open defects.
- **MOCKED**: simulated, with no real external system.
- **NOT IMPLEMENTED**
- **DISABLED**: built, but switched off.

"Tested" always means tested in the **preview** environment against synthetic data, using real Claude calls where AI is involved. Nothing has been tested in production, with real yard data, or on a physical phone.

## Chats
| Feature | Status | Notes |
|---|---|---|
| Chats landing page with the 7 named groups | TESTED | iteration_1–6 UI checks |
| Text messages, replies, reactions, read receipts | TESTED | |
| Pin / archive / favourites / unread filter | IMPL-NOT-FULLY-TESTED | covered in iteration_1, not re-tested since |
| Direct messages and new groups | IMPL-NOT-FULLY-TESTED | |
| Voice notes with Whisper transcript, editable, re-analysed on edit | IMPL-NOT-FULLY-TESTED | API path tested; recording only checked in a headless browser, never on a real iPhone or Android |
| Photos, video, documents (object storage, signed links) | IMPL-NOT-FULLY-TESTED | Storage was moved to object storage; a full upload → view → AI-from-photo cycle has not been re-verified since |
| Offline outbox for messages | IMPL-NOT-FULLY-TESTED | Client-side queue (`lib/api.js`); no real offline/airplane-mode test |
| Message acknowledgement ("Ack") | DISABLED in V1 | hidden when tasks are off |
| Routine AI cards / Confirm–Reject in chat | DISABLED in V1 (by request) | the `ProposalCard` component is still used behind "Edit details (advanced)" |
| Search across messages, horses, documents | PARTIAL | plain substring match: a full question such as "Has Knockeen Lantern been shod?" finds nothing (screenshot `m_12`) |

## Silent intelligence (AI)
| Feature | Status | Notes |
|---|---|---|
| Extraction of operational items from text | TESTED (synthetic) | iteration_4/5/6 + replay sample; not measured on real WhatsApp language |
| Extraction from photos (whiteboards, lists) | IMPL-NOT-FULLY-TESTED | prompt supports it; only exercised in early iterations |
| Voice note → transcript → extraction | IMPL-NOT-FULLY-TESTED | |
| Observation vs instruction vs completion vs cancellation vs reschedule | TESTED (synthetic) | lost-shoe example is classified as an observation; see incorrect-interpretation examples in TESTING_REPORT §5 |
| Multi-horse items | TESTED | |
| Date-only items not shown as midnight | TESTED | `time_specified` flag |
| Risk tiering (auto / clarification / verification) | TESTED | |
| Conversational clarification (reply by text in Needs Attention) | TESTED | iteration_6, 6/6 after fixes |
| Reply by voice note in Needs Attention | IMPL-NOT-FULLY-TESTED | button and transcription wired; never used with a real microphone |
| Group-chat answer auto-resolves an open question | TESTED, but non-deterministic | duplicate-item bug seen in 2 of 3 runs before the fix; 1 passing run after the fix, so stability is not proven |
| Cross-group intelligence | PARTIAL | open questions and OPEN_ACTIVITIES are limited to the **same channel** (or the same author). A follow-up in a different group is not linked. |
| Financial evidence (prices quoted in chat) | PARTIAL | the prompt asks for `note` with `financial_evidence`; no downstream use, not shown in Accounts |
| Permission-safe horse identification | PARTIAL | candidate lists are filtered by the user's horse scope, but the **full horse register is sent to the LLM** in every prompt |
| AI failure handling | IMPL-NOT-FULLY-TESTED | proposal set to `failed`; retry endpoint exists; there is no user-visible failure surface in V1 chat |

## Dailies
| Feature | Status | Notes |
|---|---|---|
| Day view with category accordions (closed by default, grey borders, dark-green open state) | TESTED | |
| Categories: Veterinary, Treatments, Exercise, Temperatures, Weights, Clipping, Farriery, Injuries & observations, Movements, Racing & travel, Feed, Exceptions, Accounts | TESTED (rendering) | |
| Historical day view (status as it stood that day) | PARTIAL | **2 failing tests**: replayed service requests leak into today's Dailies; status-as-of uses record time instead of source time for older records |
| Needs Attention (compact, conversational) | TESTED | |
| Accounts section ("Flagged from chats — to check") | TESTED | |
| Barn filter, print, mark reviewed | IMPL-NOT-FULLY-TESTED | the barn filter shows hard-coded Barn A–D chips although the `barns` collection is empty |
| Date picker | PARTIAL | native browser input shows US format (12/04/2026) under an Irish-format heading |

## Horses
| Feature | Status | Notes |
|---|---|---|
| Register, search, aliases, stable names | TESTED | only 4 horses in preview (discovered by the replay) |
| Horse page timeline with filters, source-linked events | PARTIAL | earlier "requested · planned" event is not updated when work is completed; events show "confirmed" for staff-reported items, which conflicts with the reported vs verified distinction (screenshot `d_08`) |
| Reported vs verified distinction | PARTIAL | held on activities (`verification`), but not shown consistently on timeline events |
| Quick record (temperature, observation) | IMPL-NOT-FULLY-TESTED | |
| Horse merge (admin approval) | IMPL-NOT-FULLY-TESTED | |
| Horse page shows technical "Internal ID" | PARTIAL | conflicts with the "no technical fields" principle |

## Treatments, medication and veterinary
| Feature | Status | Notes |
|---|---|---|
| Instruction ≠ administration; chat instructions always draft | TESTED | |
| No assumed dose / route / start; durations captured | TESTED | |
| Activation requires all clinical fields and an authorised role | TESTED (iteration_1–2) | |
| Administration recording (given / partial / omitted / refused / held) | IMPL-NOT-FULLY-TESTED | not re-tested since V1; no administrations exist in preview |
| Dose-due / dose-unrecorded alerts | IMPL-NOT-FULLY-TESTED | jobs scheduled, but notifications are switched off |
| Activation screen wording | PARTIAL | shows raw field names ("missing: times_local, prescriber"), screenshot `d_15` |
| Withdrawal periods | PARTIAL | information stored for human review only; no rules engine |
| Batch temperatures with threshold | IMPL-NOT-FULLY-TESTED | |

## Services, racing, travel, incidents
| Feature | Status | Notes |
|---|---|---|
| Clipping / farrier / chiropractor requests and completion | TESTED | |
| Sedation never inferred | TESTED | |
| Racing calendar, entries, checklists | IMPL-NOT-FULLY-TESTED | demo race data deleted; the related test is skipped |
| Travel and movements (planned vs actual) | IMPL-NOT-FULLY-TESTED | |
| Incidents, confidential boundary | TESTED (iteration_1–2) | **Knockeen Accidents is a "restricted" channel, not "confidential", so its messages ARE sent to the AI** |
| Staff allocations / workload | DISABLED in V1 | part of the task engine |

## Accounts, invoices, Yardman
| Feature | Status | Notes |
|---|---|---|
| Potential charges from completed billable chat activity | TESTED | instructions and requests never create charges |
| Rate catalogue; amount only from signed-off rule, otherwise "Unknown" | TESTED | preview has no rules, so every amount is Unknown |
| Owner split by shares | IMPL-NOT-FULLY-TESTED | no owners in preview |
| Duplicate checks (candidate vs candidate, vs Yardman snapshot) | TESTED (iteration_3, demo data) | the demo-dependent test is now skipped |
| Approve / decline / query / defer / amend / reverse | TESTED (iteration_3) | |
| Export batches (CSV, checksum, idempotent) | IMPL-NOT-FULLY-TESTED | |
| **Yardman integration** | **MOCKED** | mock adapter and mock transactions only; no real API, no real reconciliation |
| Invoice inbox: CSV/XLSX parse, PDF/image AI extraction, totals/VAT checks, duplicate detection, credit notes, matching | IMPL-NOT-FULLY-TESTED | tested in iteration_1–2 with synthetic files; no invoices in preview now |
| Inbound email to invoice inbox | MOCKED / NOT CONNECTED | webhook exists; no mail provider configured |

## Ask YardApp
| Feature | Status | Notes |
|---|---|---|
| AI classification of the question + deterministic DB answer with evidence | PARTIAL | works for activities (screenshot `m_12b`); **does not see service-request completions**: "Has Knockeen Lantern been shod?" answers "Nothing recorded" although a farrier completion exists (screenshot `m_12`) |
| Planned / reported / verified / unknown wording | TESTED | |
| Permission refusals (accounts) | TESTED | |
| Keyword fallback when AI is down | IMPL-NOT-FULLY-TESTED | |

## Platform
| Feature | Status | Notes |
|---|---|---|
| Clerk email + password login | IMPL-NOT-FULLY-TESTED | bypassed in preview since 2026-12-03; never exercised in production |
| Preview auto-login + "View app as" role switch | TESTED | a deliberate security relaxation (see TESTING_REPORT §6) |
| Role-based permissions on the server | TESTED (iteration_1–5) | |
| Formal staff task management | DISABLED | `FEATURE_TASK_MANAGEMENT=off`; `/api/tasks*` returns 404, the nav item is hidden |
| Push notifications | DISABLED in preview (`NOTIFICATIONS_OFF=on`); never tested on a real device | |
| PWA install on iPhone/Android | IMPL-NOT-FULLY-TESTED | manifest and service worker exist; never installed on a physical device |
| Responsive layout | TESTED (screenshots at 320–1440px) | the desktop layout is the mobile column centred, with no desktop-specific design |
| Admin: users, roles, config, audit log, job health | IMPL-NOT-FULLY-TESTED | |
| Roster CSV import | IMPL-NOT-FULLY-TESTED | |
| Historical WhatsApp replay harness | IMPL-NOT-FULLY-TESTED | exercised only on one synthetic text export for one group; multi-group, media and real exports untested |
| Live WhatsApp feed / shadow mode | NOT IMPLEMENTED | |
| MFA / 2FA | NOT IMPLEMENTED | |
| Production deployment | NOT DONE | |
| Backups / restore drill | NOT DONE | |
