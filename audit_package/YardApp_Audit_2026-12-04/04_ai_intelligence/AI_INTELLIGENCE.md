# AI intelligence: how it actually works

The exact prompt texts are in `prompts/`; they were extracted from the running code, not paraphrased. All code references point to `01_source/backend/`.

## 1. Models
| Use | Model | Where |
|---|---|---|
| Message extraction (text and photos) | Anthropic Claude Opus 5.5 (`claude-opus-5-5`, env `AI_MODEL`) via `emergentintegrations.LlmChat` | `ai.llm_json`, `ai.process_message` |
| Clarification reply interpretation | same | `ai.apply_answer` (CLARIFY_SYS) |
| Group-chat answer matching | same | `ai.match_open_questions` (MATCH_SYS) |
| Ask YardApp question classification | same | `ask.ask` (ASK_SYSTEM); it only classifies, and answers come from DB queries |
| Invoice extraction (PDF text / image vision) | same | `invoices.extract` (INV_SYSTEM) |
| Replay horse discovery | same | `scripts/whatsapp_replay.discover_horses` |
| Speech-to-text | OpenAI `whisper-1` (language `en`) | `chat.py` `/api/transcribe` and voice messages |

Every call is a fresh, stateless session; there is no conversation memory in the model. Each call is logged to `ai_usage` (kind, ok/error, model, prompt length). Output must be JSON; the first `{…}` block is parsed (`ai._json`), and a parse failure counts as an AI failure. No temperature or seed is set, so **outputs are non-deterministic**. The same message can be read differently on different runs (observed in iteration_6).

Prompt version: `extract-v1.5` (`ai.PROMPT_VERSION`). It is stored on every proposal and every record created from it.

## 2. Message classification
- **Pre-filter (no AI):** empty messages and messages matching `QUICK_SKIP` (ok, okay, thanks, grand, great, cheers, yes, no, 👍, lol, nice, sound) are skipped. Messages in channels flagged `confidential` are skipped. *No channel is currently flagged confidential. "Knockeen Accidents" is `restricted`, so it **is** processed.*
- **AI classification:** one of conversation, instruction, question, observation, scheduled_event, completed_event, correction, cancellation, plus zero or more **items**.
- **V1 item types** (`TYPES_V1`): instruction, instruction_update, instruction_cancel, activity_completed, treatment_instruction, administration, measurement, observation, service_request, service_completed, movement, exercise_plan, feed_change, equipment_request, note. Items of any other type are dropped.
- Each item carries `why` (the quoted reason for its type), `summary` (plain English), `confidence` (0–1), `questions[]`, and type-specific fields (dose, route, start_date, service, due_local, etc.). Activities also get a `category`. `activities.category_for` overrides the AI category with keyword rules: any vet keyword → vet.
- **Context given to the model:** message time (Europe/Dublin); author name and role; the **full horse register with aliases**; all staff names; up to 20 open activities in this channel or by this author; the last 5 messages of the channel (marked context only); the replied-to message.

## 3. Horse identification and matching (`core.resolve_horse`, deterministic)
1. Normalise (lower-case, strip punctuation).
2. **Exact** match against name, stable name, unnamed id or any alias. One hit → `resolved`; several → `ambiguous`.
3. Otherwise fuzzy: `difflib` ratio ≥ 0.72, or a whole-token/substring partial match → `ambiguous`, with up to 5 candidates. **Fuzzy matches are never auto-resolved**; the item goes to clarification ("Which horse is …?").
4. No candidates → `unknown` → clarification.
5. Candidate lists are filtered to horses the acting user may see (`allowed_horse_ids`). However, the **LLM prompt itself always contains the whole register**, so data minimisation is incomplete.
6. Replay discovery creates horses from the chats (`needs_review=True`, `register_source=replay_discovered`). These horses are **immediately usable for matching before anyone reviews them**, and AI-merged nicknames become exact-match aliases. A wrong merge would silently attach records to the wrong horse.

## 4. Cross-message and cross-group intelligence
- **Same channel only:** follow-ups (`instruction_update`, `instruction_cancel`, `activity_completed`) are linked to an open activity through `task_ref`, chosen by the AI from OPEN_ACTIVITIES (open activities in **this channel** or created by **this author**). Server validation: a `task_ref` not in that list is discarded. Updates and cancels then go to clarification; completions become a new, unlinked completed activity.
- Reply-to context: when a message replies to another, activities created from the replied message are offered first.
- **Open clarifications** are matched only within the **same channel**, created in the last 7 days.
- **Cross-group linking is not implemented.** Example: an instruction in "Work" followed by "done" in "Horses for clipping" will not be linked, unless the same person wrote both messages.
- Service completions link to any open `service_requests` row for that horse and service, regardless of channel (`ai.commit_item`).

## 5. Treatment and medication extraction
- `treatment_instruction` requires product, dose, unit, route, frequency and start_date. Any missing field sends it to clarification. `administration` requires product, dose, unit and route, and is **never** committed from chat (HTTP 422: it must be recorded against a scheduled occurrence in Treatments).
- **Anti-hallucination check:** a dose or measurement value must appear literally in the source text (`_num_in_source`); otherwise it is removed and flagged.
- The prompt forbids inventing doses, dates, times, routes and durations. A duration goes into `duration`; `end_date` is computed only when a start is known (`apply_answer`).
- Medication items are always tier `needs_verification`, unless a reply from an authorised user (`treat.record`) supplies the last missing fields. In that case they are committed as **draft** `treatment_instructions`. **Activation (becoming an active schedule) is always a separate step** in Treatments, needing `treat.authorise` (trainer or vet) and all clinical fields, including times and prescriber.
- Known gap: `times_local` and `prescriber` are not asked for in Needs Attention, so a clarified item reaches Treatments as a draft that "cannot activate" (screenshot `d_15`).

## 6. Completion detection
- Past-tense reports → `activity_completed` or `service_completed`. Instructions and plans are never completion. A problem ("lost a shoe") is an `observation`.
- Status on completion is `reported_completed` with `verification=source_reported`. Vet and treatment categories set `needs_verification`, so they appear in Needs Attention for an authorised verifier.
- `completion_unconfirmed` is computed when a planned date has passed (or a timed plan is more than 6 hours past) without a completion report. It is shown in Needs Attention only for vet/treatment categories.

## 7. Clarification logic
- `ai.tier`: an item goes to **clarification** if it has missing required fields, an unresolved horse, any flag (dose not in source, ambiguous date, ambiguous horse) or **confidence < 0.6**. It goes to **verification** if it is medication, or if the author lacks the permission for its type (`PERM_FOR`). Everything else is **auto-captured**.
- What the user sees (`activities.plain` / `ai.still_needed`): horse name, original message, author and time, the AI summary, and only the open questions. Questions come from the AI's own `questions`, plus plain-English questions for any missing field not already covered (keyword overlap).
- Reply flow (`POST /api/attention/{pid}/{idx}/reply`): the LLM (CLARIFY_SYS) returns only the fields explicitly stated; they are merged; resolved horses are kept; validation and tier run again; the item is committed if now safe, otherwise it stays open with new questions. Allowed to reply: the author, managers (`tasks.manage_all`), or an authorised clinician for verification items.
- Group-chat answers: MATCH_SYS decides whether a new message answers an open question. If it does, `apply_answer` runs. Items extracted from the answer message that have the same type and horse as the answered item are dropped, to avoid duplicates.
- Structured editing remains available behind "Edit details (advanced)" for managers and clinicians.

## 8. Invoice and accounts intelligence
- **Chat → charges:** only `activity_completed` items with `billable=true` (forced false for every other type) and completed services flag a `potential` charge (`ai.flag_charges` → `accounts.potential_charges`). The service code is mapped by keyword (vet/scan/scope → VET, shoe/farrier → FARR, etc., otherwise MISC). The amount is taken **only** from a signed-off rate rule; otherwise it is "Unknown". The charge is split by ownership share on the service date. Nothing is exported until approved.
- **Financial evidence in chat** (prices quoted) is extracted as a `note` with `financial_evidence=true`. It is **not** used anywhere downstream.
- **Invoices:** CSV/XLSX are parsed deterministically. PDF text or images go to the LLM (INV_SYSTEM: copy numbers exactly; null if unreadable). The server then checks line arithmetic (qty×price−discount = net, net+VAT = gross, ±€0.02), sums against the header totals, missing fields, duplicate invoice numbers per supplier and credit notes. Lines are classified (owner_rechargeable / yard_overhead / unknown / unknown_horse / credit_adjustment) by keyword and horse resolution. Lines are matched to existing charge candidates (same horse and service, ±3 days). **Matching never creates a charge.**

## 9. Duplicate prevention
| Layer | Mechanism |
|---|---|
| Message re-processing | proposal looked up by `message_id`; unique `(author_id, client_id)` on messages |
| Same item twice in one message | `auto_handle` marks a repeated `(type, task_ref)` as `duplicate` |
| Answer message re-extracted | items matching an answered (type, horse) are dropped (`process_message`) |
| Charges | unique `idempotency_key` (`potential\|proposal\|idx\|horse\|owner`); `dup_check` against other candidates and the Yardman snapshot (exact → `already_in_yardman`, near → `possible_duplicate`); conversion of flagged → real charge (`reconcile_flagged`) |
| Invoices | file hash; supplier + invoice number |
| Replay | report lists duplicate records per message (`whatsapp_replay.duplicates`) |
| **Not covered** | the same event reported by two different people in two different messages (e.g. two staff both say "farrier done"). This creates two completions unless the second links to the same open activity; there is no semantic dedupe across messages. |

## 10. Confidence thresholds
- One threshold: item `confidence < 0.6` → clarification (`ai.tier`). The model's confidence is **self-reported and uncalibrated**.
- After a human clarification, confidence is set to 1.0.
- Fuzzy horse match threshold: 0.72 similarity (only to propose candidates, never to auto-resolve).

## 11. Human verification requirements
| Record | Requirement |
|---|---|
| Medication instruction | draft only; activation needs `treat.authorise` (trainer or vet) and complete clinical fields |
| Medication administration | never from chat; recorded in Treatments against an occurrence |
| Vet / treatment activity reported done | `needs_verification`; verify needs `treat.authorise` |
| Other reported completions | stored as staff-reported; managers may verify; verification is optional |
| Charges | approve, decline, query or defer by trainer/accounts before any export; amounts only from signed-off rules |
| Yardman posting | automatic posting blocked; mock only |
| Regulatory (racing entries, withdrawal periods) | racing entries validated by the racing office in their module; withdrawal information is for human review only |
| Ambiguous horse / missing fields / low confidence | clarification by the author or a manager |

## 12. Prompt-injection posture
Message, question and invoice text is wrapped and labelled as untrusted in every system prompt. This is the **only** mitigation: there is no output policy filter beyond JSON-schema-style validation and the server-side checks above.
