# YardApp – Production Readiness Report (2026-12-23, stage 3)

Baseline: the independent audit `audit/independent-acceptance-2026-12-23` (127/127 regression; 235/239 workflow; 0/15 adversarial; shared-network stress FAIL).
All write and destructive tests used the isolated fictional database (`yardapp_audit`) or TEST_ records that were deleted afterwards. Nothing was published. Paid AI is unchanged (off).

Status key: **Implemented and tested** · **Implemented, not fully tested** · **Not done**

## 1. Confirmed defects and corrections
| # | Defect (independent audit) | Root cause | Correction | Status |
|---|---|---|---|---|
| P0/P1-1 | A completed, cancelled or postponed post closed a different open activity (Bloods closed X-ray; Farrier Front shoes vs Replace shoe; Clipping Full vs Trace) | The open request was matched by horse and category only, latest first | A completion or cancellation only closes an open request for the **same work**: vet procedure (+ X-ray detail), farrier activity (+ feet) or clip type. New requests store this identity; older ones are matched by their procedure name. If two identical requests are open, the post is refused (409, "has 2 open X requests — complete or cancel the right one in the portal") and nothing changes. A race after the check leaves the report as a chat entry and logs `structured.ambiguous`. | Implemented and tested |
| P0/P1-2 | Result-required vet work could be completed from Chats with no findings; Stomach scope "Result pending" completed the request | The Chats route did not apply the portal's results rule | The same rule now applies on every route. Completed for Stomach scope, Bloods, X-ray, Tracheal wash, Xray back, Xray + treat back or Scope needs findings in Details (422 otherwise), and the findings become the result. "Result pending" leaves the request open in the Vet portal. | Implemented and tested (each procedure individually) |
| P1-3 | Departed or archived horses could receive new instructions through the server | Only the UI filtered them out | The server refuses departed, left, archived or merged horses (422) on structured posts, `/treatments`, `/measurements`, `/measurements/batch` and custom trips. Horse records and history stay readable; historical imports are unaffected. | Implemented and tested |
| P1-4 | 59 staff on one Wi-Fi: 285 of 885 refreshes and 3 messages refused (429) | A global limit of 600 requests a minute per internet address | Limits now count per **verified** person (600 reads and 240 sends a minute, counted separately so refreshes never use up the room for messages). There is a 20,000-a-minute flood ceiling per address, and unverified or forged tokens count against the address, never a named person. The app retries a 429 with jitter, and sends keep their client id. | Implemented and tested |
| Found in testing | Work completed in Chats (no portal tick) was missing from Accounts-by-day | Accounts read only portal tick records | Accounts now also lists activities reported done in Chats, once each. They are marked "Reported done in Chats — check before charging", with the price still "rule to agree". Farrier is still excluded. | Implemented and tested |
| Found in testing | Horse record listed a Chats activity twice (raw chat row plus activity row) | The chat row was hidden only when a portal job existed | A chat entry that became an activity shows once, as that activity | Implemented; checked in code and on one record, no full browser retest |
| Found in testing | Temperatures and weights on a long-history horse showed the **oldest** 200 | Sorted oldest-first with a limit | The latest 400 are shown, oldest-first for the graphs | Implemented, not browser-tested |
| Found in testing | Long horse histories were capped at 200 activities | There was no paging | "Show earlier records" pages back by date, including the boundary day, with repeats removed | Implemented, partly tested (boundary fix not re-run in the browser) |

Regression tests: `audit/test_phase7.py` (new). The one existing assertion that expected Bloods to complete without findings now supplies findings, because that is the agreed rule.

## 2. Tests
- Isolated audit suite: **141 passed**, 0 failed (was 127). It includes test_phase6 and test_phase7.
- Browser (iteration_51, 390×844 and 360×740): all four audit fixes **passed in the UI**, the custom-trip search works, and no horizontal scroll was found on 21 screens.
- The independent branch's own scripts were **not** re-run here, because they live on the audit branch. Please re-run them against this commit after saving.

## 3. Concurrent users (one shared address, real limits, isolated DB, single backend process)
Mixed load per person, every 2.5–4.5 s: chats list ×2, open chat, horse register, medication day, Dailies, plus message sends (35%) and structured temperatures (10%). Only 14 distinct identities were available, repeated to make up the user counts.

| Users | Reads | 429s | Read errors | Read p50 / p95 | Sends | Lost / duplicate | Send p50 / p95 | Structured failed | Throughput |
|---|---|---|---|---|---|---|---|---|---|
| 59 | 2,238 | 0 | 0 | 405 / 1,910 ms | 131 | 0 / 0 | 335 / 665 ms | 0 | 56 req/s |
| 100 | 2,358 | 0 | 0 | 882 / 4,087 ms | 115 | 0 / 0 | 655 / 1,247 ms | 0 | 59 req/s |
| 200 | 2,514 | 0 | 0 | 2,665 / 10,596 ms | 159 | 0 / 0 | 1,806 / 4,005 ms | 0 | 63 req/s |

Before the fix: 285 of 885 refused. After: nothing refused or lost at any size.
**Limitation:** one backend process tops out at about 60 heavy requests a second (Dailies is about 70 ms and 174 KB per call). At 100–200 heavy users, waits grow. This load is heavier than the real app, where Dailies refreshes every 10 s only while open and the horse register is cached. Recommended: run 2–4 backend workers in production. The limiter is per process, so the allowance then multiplies.
Polling: the chat-list refresh is every 4 s on the chats list and every 12 s elsewhere (it was every 4 s everywhere). An event-driven channel (server-sent events) was considered. It would cut most refresh traffic, but needs sticky connections through the platform's proxy and changes every screen's update path, so it is **not implemented**. It is recommended as the next step if staff numbers grow past about 100 active at once.
New indexes: plans (horse, status, date), operations (date, day keys, history time).

## 4. Performance
- **Production, before these changes** (sign-in page, cold): app shell painted at 416 ms. The Clerk sign-in scripts loaded one after another until about 3.7 s.
- **Changes:** the two Clerk scripts are now preloaded in parallel on the published app; the Google font no longer blocks rendering; pages were already split into separate bundles.
- **Preview (development build), iteration_51, median of 5:**
  - reload to chat list 411 ms
  - open chat 143 ms
  - sent message on screen 88 ms
  - horse search 13 ms
  - section switch 69 ms
  - cached horse profile 81 ms
- **Not measured:** production timings after the change. They need publishing first; measure the cold launch and p95 on the published app then.

## 5. Not done in this stage (honest list)
- **Visual consistency:** 21 screens show no overflow at 360 and 390 px. Still open:
  - the Details label does not say it is required when Completed is chosen for a result procedure
  - error toasts can cover the sheet title
  - footer buttons are truncated at 360 px
  - the custom trip still uses the native date field
  - small portal and admin header differences
- **Large history:** three-year fictional profiles with hundreds of records were not built. Paging was tested with 252 records.
- **Offline and reconnection:** the full matrix (photos, voice, PDF, app close and reopen offline, backend restart) was not re-run this stage. The earlier offline results (iteration_45–48) stand.
- **Monitoring and backup:** not re-verified this stage. The backup and restore-check fix is verified in preview; production needs a published run.
- **Physical devices:** iPhone and Android checks still needed (keyboard, push, SMS sign-up, storage eviction).

## 6. Recommendation
The four release-blocking findings and the Accounts gap found in testing are fixed and covered by regression tests. **Ready for a controlled pilot** (Henry plus a few staff and one or two professionals) after publishing and confirming the production backup, cron and launch timings. **Not yet recommended for all 59 staff and professionals** until the backend has more than one worker (or a load test on the published app passes at 100), the physical-device checks pass, and the remaining UI items above are closed.
