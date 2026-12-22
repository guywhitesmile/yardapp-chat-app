# YardApp Chat App: targeted corrections after the independent review (2026-12-22)

**Base:** `dev/hardening-2026-12-21` @ `c5555529f3f90a5670d91dd07f0c7da792db3160`. **Scope:** only the seven corrections requested. There is no redesign, no new navigation and no change to the agreed business rules. Nothing has been deployed, paid AI has not been activated, and live HRI has not been accessed.

## 1. Operational data integrity: interrupted confirmations
**Finding:** a portal tick could be saved while its source activity or horse history was not, and a repeated request then answered "success" without repairing anything.

**Fix:** every confirmation now records the follow-on writes it still owes *in the same database write as the tick itself*, and clears that marker only after all of them succeed. Each follow-on write is idempotent, so it can be safely repeated.

| Path | Marker written with the tick | Idempotent follow-on | Repaired by |
|---|---|---|---|
| Vet / Farrier / Clipping tick and untick (`portals._tick`) | `effects` token on the tick | horse-history event (unique `idem_key`); source plan status plus operation re-sync, which also re-syncs when the status had already moved | the repeated request, `ledger.recover()` at start-up, every 3 minutes, and `POST /api/admin/recover` |
| Lorry portal travel / weight (`portals.transport_tick`) | `pending[]` entry on the trip | `transport.travelled` / `not_travelled` event; racing-weight measurement upsert by `client_id`; weight event (unique) | the same |
| Medication confirmation (`meds.confirm`) | `effects: "pending"` on the administration | administration event (unique), operation link and history (written only once), audit entry (only once) | the same `client_id` retry, and recovery |

New horse-history entries: `transport.travelled` and `transport.not_travelled`. These record the lorry tick the driver already makes, so the horse record now matches Transport and Accounts.

**Concurrent cancellation vs administration:** a dose is now *claimed on the course record itself*, atomically and only while the course is scheduled (`course.claims.<day>`). A cancellation is a write to the same record, so the two are strictly ordered:
- A dose claimed before the cancellation is genuine history and is kept.
- Any confirmation arriving after the cancellation is refused with 409.
- A claim left behind by a lost request is released by recovery after 60 seconds. The same phone's retry completes it immediately.
- A correction releases the claim so the day can be ticked again.

Historic administrations and completed work are never removed.

## 2 and 3. Intelligence integration finished, and comparison corrected
See `docs/INTELLIGENCE_INTEGRATION.md` for the full design. In short:
- **One engine.** The contextual review is the only extraction pipeline. The per-message extractor pauses automatically while the review is on. Both are off by default.
- **Inputs:** native chats, photographs, vet boards, PDFs, Word documents and voice-note transcripts. The extraction prompt and evidence checks were adapted from the reference engine. There is no WAHA, WhatsApp bridge or separate frontend.
- **The once-daily review** compares findings with structured entries, medication courses, actual administrations, Vet/Farrier/Clipping and lorry-portal confirmations, readings and plans, which together make up the horse history.
- **`covered()` replaced.** A finding is "already recorded" only when the horse, category, **specific product or procedure**, **compatible status** and date all match:
  - A Peptizole record does not suppress Antepsin.
  - An examination or bloods record does not suppress an x-ray.
  - A plan does not suppress its completion or its cancellation.
- **Fingerprint** = horse + category + procedure or product + day (+ an explicit separate-occasion quote). Several procedures in one message stay separate. Repeats consolidate. A later completion updates the same suggestion. A cancellation with nothing recorded invalidates it. A horse correction closes the old suggestion and opens the right one. Each run also closes suggestions that YardApp now records, or whose sources were deleted.

## 4. Confidentiality
- **Before the request is built:** confidential or restricted chats are excluded together with their messages, attachments and wording. So are messages quoting, forwarding or replying to them, prior suggestions citing them, and every record derived from them.
- **Existing records are no longer sent to the provider at all.** Comparison is local.
- **Final check:** a last guard on the finished request blocks the run if anything confidential is still present.
- **Verified** against a fictional confidential message, PDF, structured entry, medication course, forwarded quote and prior suggestion, by inspecting the **complete captured outgoing request**.

## 5. AI spending
- **Reservation:** the reference engine's reservation-and-settlement ledger was ported. Each request is reserved atomically before sending, counting all in-flight reservations, against configurable daily and monthly USD limits.
- **Settlement:** uses the provider-reported usage. Unknown usage is charged at the full reservation. An overrun or an interrupted request holds spending until an admin releases it.
- **Bounded requests:** output-token ceiling, input ceiling with splitting, timeout and no retries.
- **Anthropic credentials** come from `ANTHROPIC_API_KEY` and can be replaced through the secrets panel.
- **Paid AI is disabled.** It needs `INTELLIGENCE_PAID_AI_APPROVED=1`, a key, the switch on and limits above 0, and none of these is set. **No genuine provider request was made.**

## 6. Accounts
Unchanged and as agreed:
- Accounts-by-day is the only Accounts system.
- Farrier work is never charged.
- Racing needs a horse's travel to be confirmed in the lorry portal.
- No formulas, prices, percentages or allocations were invented.
- No production data was migrated.

## 7. Verification (isolated fictional databases only)
| Suite | Result | Evidence |
|---|---|---|
| Audit suite (journeys, original audit findings, adversarial, phase 2, phase 3) | **95 passed, 0 skipped** (two consecutive clean runs) | `audit/RESULTS_audit_suite.txt` |
| Ask YardApp test that was previously skipped, run on its own | **1 passed** | `audit/RESULTS_ask_independent.txt` |
| Older isolated suites: reliability 13, portals/accounts 11, HRI declarations 12, antibiotics/leavers/tubes 7, medication/Dailies 12 | **55 passed** | `audit/RESULTS_older_suites.txt` |

**New regressions (`audit/test_phase3.py`, 29 tests):**
- **Interrupted confirmations:**
  - interrupted Vet, Farrier and Clipping ticks, repaired by the repeated request and, separately, with no repeat;
  - an interrupted untick;
  - an interrupted lorry travel and weight tick;
  - an interrupted administration, repaired by the retry and by recovery;
  - a claim left by a lost request.
- **Concurrent cancellation and administration:** four rounds, four horses each.
- **Comparison logic:**
  - Peptizole vs Antepsin, and bloods vs x-ray;
  - two procedures in one message, and repeats consolidating;
  - a plan vs its completion or cancellation;
  - completion updates and cancellation invalidation;
  - a horse correction, and later recording closing the suggestion;
  - rejection of unsupported items.
- **Media and confidentiality:**
  - photo, PDF, Word and voice inputs reaching the packet;
  - the complete-packet confidentiality check, and the final guard;
  - cap refusal before any request.
- **Spending:**
  - settlement from actual usage, and concurrent reservations never exceeding the cap;
  - an overrun hold, and unknown usage charged in full;
  - no paid provider without approval and a key;
  - per-message extraction pausing while the review is on.

**Changes made only to the test harness (no app behaviour changed):**
- The audit client now spreads its requests across addresses so it does not hit the app's own 600-requests-a-minute limit. This limit is what caused the earlier Ask skip.
- The local standalone test MongoDB connection uses `retryWrites=false`.
- One older phase-2 test was moved to the new finding format, with equivalent assertions.

**Known environmental flake:** the first request after a fresh test database is created sometimes gets "connection closed" from the local MongoDB. Waiting a few seconds before the first test avoids it.

## Verified vs still unverified
- **Verified (deterministic, fictional data):** everything listed in section 7.
- **Not verified, needing physical devices or live integrations:**
  - interrupted confirmations on real phones with real signal loss;
  - the offline outbox on real devices;
  - the quality and cost of real Anthropic extraction (paid AI is off);
  - live HRI declarations and results;
  - real email delivery;
  - scanned-PDF page rendering (not built).

## Still waiting on Henry
- the racing transport formula;
- prices for vet work, clipping, other medication and supplies;
- historic ownership and Yardman allocation rules;
- the AI provider approval and spending limits;
- the policy for correcting or reversing completed work.
