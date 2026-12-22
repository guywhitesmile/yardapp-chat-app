# Intelligence integration (2026-12-21)

Reference inspected: `guywhitesmile/yardapp` at `29a2ad0d9e6db3a64dc5b9401b5b3435a791c80f`. Files read:
- `backend/intelligence.py`, `intelligence_budget.py`, `contextual_worker.py`, `contextual_accounts.py` and `conversation.py`
- `docs/INTELLIGENCE_PRODUCT.md` and `docs/INTELLIGENCE_PRODUCTION_READINESS.md`

## What was reused, and what was not
| Reference capability | In the Chat App |
|---|---|
| Windowed contextual worker: Mongo lease, persisted checkpoint, settle delay, empty windows skipped | Reused as `backend/intelligence.py` → `run_once` / `loop`. Window = checkpoint → now − settle minutes, at most `max_messages`. |
| Budget with daily and monthly ceilings, reserved before the call and settled after | Reused in a simpler form: `reserve` / `settle` on `intelligence_spend`, with caps in settings. A reached cap means the run is skipped and recorded; the app carries on normally. |
| Horse resolution against the register, aliases and HRI reference | Reused as `resolve()`. A horse is matched only when exactly one register horse fits its name, stable name, alias or HRI id; otherwise it stays unresolved. |
| Reconcile against prior records, stable fingerprints, no duplicates | Reused as `covered()` and `fingerprint()`, with a unique index on `intelligence_suggestions.fp`. |
| Separate frontend, WAHA and WhatsApp connector, relay, separate deployment, Accounts-first records with amounts | **Not imported**: native YardApp chats are the source. |
| Claude model prompts (`contextual_accounts.SYSTEM`) | **Not activated.** No provider is installed in this phase, so `PROVIDERS` is empty in production. A provider is a single function `packet → (findings, cost)`, added after approval. |

## One engine, not two
The earlier per-message engine (`ai.py`, run through the `jobs.py` queue) is **kept but reconciled**:
- It can no longer record anything by itself. `tier()` never returns "auto", so every item it reads is a suggestion awaiting an authorised person.
- It no longer creates charges: `flag_charges` was removed.
- It is off by default (`ai_processing.enabled` defaults to `False`). Voice transcription and the Ask YardApp question parser follow the same switch.

The only scheduled engine is the reconciliation in `intelligence.py`. Neither engine creates operational or financial records on its own.

## How it works
- **Reads:**
  - ordinary messages, meaning everything except structured ones, from chats that are neither confidential nor restricted
  - text, voice-note transcript, reply target, edit flag and attachment metadata (id, type, name)
  - Image and PDF bytes are **not** sent in this phase. Reading photographs and vet boards remains the existing `ai.py` image path, which is off.
- **Context:**
  - the horse register (names, aliases, stable names, HRI ids)
  - structured records from the last 14 days
  - the ids of structured messages, which are never reinterpreted
- **Follow-ups and corrections:** a finding may cite several messages and replies. A correction becomes a suggestion with `kind` and `category` "correction"; it never edits a record.
- **Comparison:** a finding is dropped as already recorded when a structured record exists for the same horse and category within ±1 day (`COVERS` map).
- **Duplicates:** a fingerprint of category + horse + date + source messages, with a unique index. Replaying the same window adds nothing (tested).
- **Output:** `intelligence_suggestions` only, with source message and chat ids and a resolved or unresolved horse.
  - Shown on the existing Attention page ("From conversations — not yet recorded") to people with `meds.manage`, and only when they belong to every source chat.
  - Also answered by Ask YardApp: "Is there significant information … not captured?"
  - The reviewer records the activity through the normal structured form, then marks the suggestion "Recorded with the form" or "Not needed".
- **Never does:**
  - authorise or amend medication, confirm an administration, complete a service or confirm travel
  - override a staff confirmation
  - create a charge (farrier or otherwise), or invent a price, an ownership share or an allocation
  - This is tested: record counts are unchanged after a run.

## Settings (`PUT /api/admin/intelligence`, admin only)
- Fields: `enabled` (false), `provider` ("none"), `frequency_hours` (24: once daily), `settle_minutes` (30), `lookback_hours` (48), `max_messages` (400), `daily_cap_eur` and `monthly_cap_eur` (0).
- It cannot be switched on without an installed provider.
- Provider credentials will come from the platform secret store when a provider is approved.

## Confidentiality
Confidential and restricted chats (e.g. Knockeen Accidents) are excluded from:
- message interpretation: `jobs.enqueue` and the guard in `ai.py`
- voice transcription: `chat._transcribe_voice`
- attachment and photo interpretation (same path)
- the reconciliation window: `eligible_channels`

Ask YardApp sends only the question text to a model, and only when AI is on. Answers are built from permission-filtered queries, so AI cannot reveal records the user cannot already see.

## Tested vs not tested
- **Tested** with a simulated provider in an isolated database (`audit/test_phase2.py`):
  - already-recorded findings are dropped
  - a new farrier mention is kept
  - an ambiguous horse stays unresolved
  - confidential and structured messages are excluded
  - replaying a window adds no duplicates
  - no records are created
  - permissions are enforced
- **Not tested:** any real model call, real image or vet-board reading, or the quality of real extractions. These need approval, a provider and a spending cap.
