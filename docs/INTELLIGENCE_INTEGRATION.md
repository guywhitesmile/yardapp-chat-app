# Intelligence integration (updated 2026-12-22)

Reference used: `guywhitesmile/yardapp` at commit `29a2ad0d9e6db3a64dc5b9401b5b3435a791c80f`. From it we adapted `backend/contextual_accounts.py` (the contextual extraction prompt, horse-identity checks, media citation checks, quantity checks, separate-occasion handling) and `backend/intelligence_budget.py` (the spending ledger). We did **not** import its separate Intelligence frontend, WAHA connector, WhatsApp group bridge or separate-deployment identity checks.

## One coordinated system
| Part | File | Role |
|---|---|---|
| Contextual review (the only AI extraction pipeline) | `backend/intelligence.py` | Runs once per configured period. It reads a bounded window of ordinary native chat messages, compares the findings with YardApp's records and keeps source-linked **suggestions** only. |
| Packet builder, provider, validation | `backend/intelligence_context.py` | Builds the exact provider request from messages, photos, vet boards, PDFs, Word files and voice-note transcripts. It removes confidential material before building, re-checks the finished request, and validates every returned item against its cited evidence. |
| Spending ledger | `backend/intelligence_budget.py` | Atomic reservation before each request, counting all in-flight reservations. Settlement afterwards uses the provider-reported usage. Overruns and interrupted requests put spending on hold. |
| Per-message extractor (older Chat App AI, `ai.py` via `jobs.py`) | `backend/jobs.py` `claim()` | Pauses automatically whenever the contextual review is switched on, so the two never compete. Both are off by default. |
| Voice transcription and Ask YardApp | `chat.py`, `ask.py` | These support the system and are not extraction pipelines. They stay behind the existing `ai_processing` switch, which is off. |

The engine never creates or changes operational records, administrations, completions, travel, charges, prices, ownership or allocations. Reviewers record anything genuine through the normal structured forms. The suggestions appear on the existing Attention page; there is no new navigation.

## Inputs (native YardApp only)
- **Messages:** ordinary messages in the window from non-confidential chats. Structured messages are excluded because they are already records. Each message carries its id, chat, time, author, text, reply link and edited flag.
- **Voice notes:** the transcript is sent as `voice_transcript`, and resulting suggestions are marked "reported speech".
- **Photos and vet boards:** sent as numbered image blocks (HEIC is converted). Citations from an image must name the region they came from. Limits: 16 images, 12 MB.
- **PDFs:** text per page (pypdf). A scanned PDF with no text layer is flagged "could not be read" and never interpreted. Rendering scanned pages to images is not included.
- **Word (.docx):** text per paragraph. Document citations must quote text that actually appears in the document.
- **Roster:** stable YardApp horse ids, names and aliases only. Ownership, HRI owner data and prices are never sent.
- **Prior items:** open suggestions from non-confidential chats, so that later messages can complete, cancel or correct them.
- **YardApp's existing records are NOT sent to the model.** The comparison is done locally and deterministically, after the reply comes back.

## Comparison logic (`records_for`, `covering`, `fingerprint`)
- **Existing evidence** comes from: plans and service requests, medication courses, actual administrations, Vet/Farrier/Clipping portal ticks, lorry-portal travel ticks, temperature and weight readings, and structured form entries. Anything sourced from a confidential chat is excluded.
- **When a finding counts as already recorded:** only when all of these match:
  - the same horse, resolved to a stable id;
  - the same category;
  - the **same specific product or procedure**. Peptizole is not Antepsin. A stomach scope is not an x-ray, and an examination is not bloods. Procedures are matched through a synonym table, and medications by their product words;
  - a **compatible status**:
    - a plan is covered by a plan or a completion;
    - a completion only by a completion, such as an actual administration or a portal tick;
    - a cancellation only by a cancellation;
  - an overlapping date (±1 day, or anywhere within a medication course).
- **Fingerprint** = horse + category + specific procedure or product + occurrence day + any explicit separate-occasion quote. Status and sources are left out on purpose:
  - Several procedures in one message give separate suggestions.
  - Repeated reports of the same activity merge into one suggestion, with all their sources.
  - A later completion updates the same suggestion.
- **Later changes:**
  - A later completion or cancellation links to the earlier suggestion through the model's `prior_id`. If that is missing, it links deterministically to the same horse and procedure within 14 days.
  - A cancellation with nothing recorded closes the suggestion as `invalidated`.
  - A horse correction ("not Bob, it was Tom") closes the old suggestion and opens one for the right horse.
  - On every run, open suggestions are checked again. They close as `covered_by_record` once YardApp records the activity, as `invalidated` if their source messages are deleted, and as `withdrawn_confidential` if their chat becomes confidential.
- **Items that fail validation are dropped one by one and counted as `rejected`; the engine never guesses a fix.** Failures include: unknown sources, invalid dates, an empty subject, a fabricated attachment citation, or an unknown prior item.

## Confidentiality (applied before any request is built)
`restricted_scope()` collects every confidential or restricted chat (including Knockeen Accidents), its messages, its attachments and its wording. The following are excluded before the packet is built:
- the messages themselves;
- their attachments;
- ordinary-chat messages that quote, forward or reply to them;
- prior suggestions that cite them;
- every record derived from them, in the local comparison as well.

`assert_clean()` then checks the finished request. If any confidential chat id, message id, attachment id or wording appears, nothing is sent and the run is logged as `blocked_confidential`. Test `test_confidential_material_never_enters_the_outgoing_packet` creates fictional confidential content (a message, a PDF, a structured entry, a medication course, a forwarded quote and a prior suggestion) and checks the **complete captured outgoing request**.

## Spending
- **Reservation:** `reservation_usd` is a conservative estimate (characters/3 input tokens, plus 1,600 per image, plus the full `max_output_tokens` ceiling, plus 20%). It is reserved atomically with a versioned compare-and-set, counting every pending reservation, against the daily and monthly limits.
- **Duplicate windows:** each window has an attempt key, so the same window is never re-sent after an unclear failure until an admin releases the hold.
- **Settlement:** uses the provider-reported input and output tokens multiplied by the configured prices. Unknown usage is charged at the full reservation. An overrun, or a reservation left in flight for more than 20 minutes, holds spending (`POST /api/admin/intelligence/release-hold` releases it).
- **Requests are bounded:** `max_output_tokens` (at most 32,000), a 500 KB input ceiling (larger windows are split), a 300-second timeout and no retries.

## Provider, credentials and switches
- **Anthropic:** `send_anthropic()` calls the Anthropic Messages API directly with `ANTHROPIC_API_KEY`. The key can be replaced through the secrets panel and is never stored in code. The model and prices can be changed in `PUT /api/admin/intelligence`; the defaults are `claude-sonnet-4-5`, 3 / 15 USD per million tokens and `max_output_tokens` 16,000.
- **Paid AI stays off.** A real request needs **all** of:
  - `INTELLIGENCE_PAID_AI_APPROVED=1` in the environment;
  - an Anthropic key;
  - `enabled: true`;
  - `provider: "anthropic"`;
  - daily and monthly limits above 0.

  None of these is set, and the default limits are 0. No genuine provider request has been made.
- **Tests:** `INTELLIGENCE_SIMULATED=1` (isolated environments only) adds the `simulated` provider. It goes through the same packet, guard, reservation, settlement and validation path, but **captures** the request in `intelligence_captured_requests` instead of sending it.

## Not yet verified (needs approval and real use)
- The quality of real model output (whether real extractions are accurate, and how often items are rejected) is unmeasured.
- Rendering scanned PDF pages to images is not included.
- The real provider error and usage behaviour, and the exact real cost against the configured prices, are unchecked.
