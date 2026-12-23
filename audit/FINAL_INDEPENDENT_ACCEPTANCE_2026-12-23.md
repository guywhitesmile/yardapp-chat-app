# Independent acceptance — 23 December 2026

Application source pinned: `32d3f81d7cdd11bb41b18c705dc0745f5d039015` (`23rd-dec`). Only the audit branch contains new scripts, CI workflows and this report. Nothing deployed; no live data, credentials, actual SMS, HRI, WIW, push, email or paid AI used. All mutations used fictional isolated Mongo databases and a test-only identity adapter. Browser tests use phone-sized Chromium, not physical phones. Tests overlap; do not sum them as unique requirements or claim exhaustive permutations.

## Results
| Suite | Outcome | Run |
|---|---|---|
| Existing regression | 148/148 | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913282) |
| Independent API matrix | 238/239; pending scope status issue | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913282) |
| Advanced correction/state/validation | 15/15 | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913214) |
| Phone form choices, supplier completions, racing | 65/66; custom trip test used obsolete unsearched picker | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913376) |
| Focused phone recheck & administration | 24/24 | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913290) |
| Supplier portals -> open Henry/staff Dailies -> horse history -> Accounts | 15/15 | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913346) |
| Medication and offline | Passed including two offline cases | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913485) |
| Shared Wi-Fi 59 users | 885/885 refreshes, 3/3 sends | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913293) |
| Distinct 100 and 200 user burst, real rate limits | 100/100 and 200/200 unique messages; duplicate retries did not create duplicates | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51410891569) |
| New AI reconciliation requirements, simulated provider | 4/9; five product defects | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51410520205) |
| Multi-user/administration extended screen run | See run for terminal result | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51409913267) |
| Updated searchable custom trip phone test | Rerun started after fixing audit selector, see run for result | [CI](https://github.com/guywhitesmile/yardapp-chat-app/actions/runs/51411807727) |

The first new AI cursor test had a fixture error (missing distinct client IDs); corrected only audit fixture and reran. The custom trip phone test originally expected all picker items visible by default; current implementation requires searching first. Audit script corrected; do not count as a product defect unless corrected test reproduces failure.

## Proven behaviour
All tested structured forms post to chat and persist; portal completions flow to open trainer/staff Dailies in ~9–10 seconds in supplier tests and populate matching horse sections and Accounts; vet results required for designated procedures; completion/cancellation procedure matching; no new work on inactive horses; notes, results, clip type and last-seen data retained. Farrier excluded from owner charges. Confirmed medication doses only, correct day/course, concurrent confirmations one entry. Imported work/planned/cancelled work not charged under tested rules. Transport only confirmed horses, distinct trips. Focused admin browser passes included views, bulk approval, group membership, secondary roles, revoke/restore. No actual Clerk SMS tested. Phone offline horse picker works on first open and queued test entries sync exactly once in simulation.

## Reproducible product defects — fix before broad rollout
A. Scope Result pending submitted in Chats is not completed (correct), but Vet portal pending flag is null. Test `test_scope_result_pending_is_not_completed` in independent matrix. Propagate actual pending state on same activity; preserve findings and avoid charge before appropriate confirmed work.

B. New AI tests `audit/test_independent_intelligence_final.py`:
1. `test_yesterday_medication_does_not_cover_todays_distinct_dose`: +/- one day match falsely suppresses today's distinct dose from yesterday's administration. Exact actual day/event for dose; no inferred administration.
2. `test_full_clip_does_not_cover_trace_clip`: full clip matches trace clip. Match specific type.
3. `test_distinct_anatomical_xrays_do_not_cover_each_other`: back x-ray matches left fore x-ray. Match anatomical site/laterality where known; ambiguous remains open.
4. `test_already_recorded_button_requires_record`: UI/API Recorded with form closes finding without matching persisted record. Verify against actual record before closing, allow a separate explicit reasoned dismissal if appropriate.
5. `test_same_status_amendment_retains_new_dates`: same-status course amendment from Jan 2 to Jan 4 retains stale end date. Preserve new supported dates, evidence and prior versions even when status unchanged.
Four passes: actual structured record auto resolves; pending vet result does not falsely close, actual completion does; day-scoped suggestion; 421 tied timestamps not dropped. These are comparison logic tests, not actual model extraction accuracy.

## Agreed requirements still missing/not demonstrated
- Dailies Requires Attention: current Dailies.jsx yellow link to Attention, not compact red-outline expandable same-day exception list. Include deterministic overdue/unconfirmed operational rows and authorised outstanding medication rows, plus separately labelled AI suggestions. Keep on original date; no automatic rollover or inferred completion. Past dates must retain unresolved historical facts. Click issue to exact original activity and appropriate permitted action.
- Portal unfinished lifecycle: ordinary supplier portals expose completion/pending, not a consistent reasoned reschedule/cancel/not-performed workflow. Add appropriate permission-controlled actions against same underlying job; reschedule retains original date/reason and linked destination date; cancellation preserves audit; no ghost due work; no charges for unperformed service. Medication missed/held history must be distinct from administration, no automatic dose rollover. Use explicit authorised human action, do not bypass medication rules.
- Targeted supplier notification when request created/changed, reminder for results or incomplete due work, appropriate role-based/assigned staff end-of-day digest; no blast to everyone; no repeated reminder after completion/cancellation; link to exact row; optional configurable schedule and deduplication. Generic chat/task messaging does not establish these supplier notifications. Test device receipt and permissions.
- AI scheduler: cursor is lossless in tested boundary, but run_once handles capped window; prove backlog draining within review window subject to budget; 16:30 and 21:30 Dublin slots independently monitored (current coarse 30h freshness cannot guarantee missed individual slot detection). AI remains advisory, never confirms dose/job/charge. Verify existing key/caps/model and actual review without disclosing secrets.
- Keep existing HRI, declaration/results, When I Work integrations, no redesign or blanket disabling. Confirm on production after deployment.
- No new charge rates or Yardman mappings without Henry; leave unknown as review.

## Performance
Real rate limits in isolated load test. 100 users p95 ms: channels 468, Dailies 1346, meds 468, sends 920. 200 users: channels 1254, Dailies 3630, meds 1279, sends 2627. Every request 200; duplicate client IDs retry safely. Burst test not a sustained production test. Open views still poll; not instant event push. Profile production cold start, cached first render, optimistic sending and Dailies/horse query latency with real-size history; preserve auth and queued identity. Measure on physical devices, not just development runner.

## Visual review
Reviewed 24 supplied fictional screenshots of professional portal, Henry/staff Dailies, horse history, and Accounts. Current green/cream style consistent; headers and card patterns readable, matching service labels, result/note/original evidence accessible. Horse entries are somewhat small and compact; check larger histories, long names, dates, narrow screens and real iOS keyboard. No blanket redesign. Not a complete all-screen/all-device visual certification. Further test screenshots in CI artifacts.

## Release gate
Core operational flows are promising. Not unconditional full staff rollout. Resolve A/B and finish agreed incomplete-work lifecycle plus notifications. Run targeted failing checks then regression. Establish real deployment SHA, verify successful 03:15 backup & restore, 05:15 HRI horse/owner sync and configured other schedules, real HRI declarations when available, WIW linking, real SMS sign-in, physical iOS/Android offline keyboard/push and actual email alerts/recovery. Run limited representative pilot before all 59 staff; do not require another broad feature rebuild. No real records modified in this independent audit.
