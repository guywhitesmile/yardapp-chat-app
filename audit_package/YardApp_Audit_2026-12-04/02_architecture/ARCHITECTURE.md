# Application architecture

## 1. Technologies
| Layer | Technology (versions from lock files) |
|---|---|
| Frontend | React 19.0, React Router 7, Tailwind CSS 3.4, shadcn/ui (Radix) components, lucide-react icons, sonner toasts. A PWA with `public/manifest.json` and service worker `public/sw.js`. Font: Plus Jakarta Sans. |
| Auth | Emergent-managed Clerk (email + password). Backend verification is in `backend/clerk_auth.py`. **Preview auto-login bypass** is described in §6. |
| Backend | Python 3.11, FastAPI 0.110, Uvicorn, Motor 3.7 (async MongoDB), Pydantic 2 (request bodies only) |
| Database | MongoDB (standalone in preview: **no replica set, so no multi-document transactions**) |
| AI | Anthropic **Claude Opus 5.5** (`claude-opus-5-5`, env `AI_MODEL`) through `emergentintegrations` 0.2.2 using the Emergent universal key. OpenAI **whisper-1** handles speech-to-text. |
| File storage | Emergent object storage (`backend/storage.py`), served through HMAC-signed, expiring URLs (`/api/files/{aid}`) |
| Push | Web Push with VAPID (`pywebpush`). Currently **switched off** in preview (`NOTIFICATIONS_OFF=on`). |
| Documents | `pypdf` (PDF text) and `openpyxl` (XLSX) for invoices |
| Hosting | Emergent Kubernetes preview. Supervisor runs the backend on :8001 and the frontend on :3000; ingress routes `/api/*` to the backend. |

## 2. Folder structure
See `FILE_TREE.txt`. Backend modules (all in `backend/`; about 5,200 lines):

| Module | Responsibility |
|---|---|
| `server.py` | App assembly, CORS, router mounting, startup (indexes, config seeding, background worker) |
| `core.py` | DB client, time helpers (UTC storage, Europe/Dublin display), roles and permissions (`ROLES`, `PERMS`, `has_perm`, `require_perm`), user resolution and auth, horse scope, **horse identification** (`resolve_horse`), events, audit, outbox, optimistic versioning, feature flag `tasks_enabled()` |
| `clerk_auth.py` | Clerk JWT verification, preview auto-login switch, Clerk config endpoint |
| `chat.py` | Channels, memberships, messages, attachments, voice transcription, signed file links; **starts AI processing for each message** |
| `ai.py` | **Message intelligence**: extraction prompt, validation, risk tiering, auto-capture, commit to modules, clarification engine, group-chat answer matching, legacy confirm/retry endpoints |
| `activities.py` | V1 "silent" activity records (stored in `plans`, subtype `activity`): status model, categories, verification, the Needs Attention list |
| `treatments.py` | Medication instructions (draft → active), administrations, measurements, clinical records |
| `ops.py` | Clipping, farrier and chiropractor service requests; racing; travel and movements; incidents; staff |
| `accounts.py` | Charge candidates, rate catalogue, duplicate checks, decisions, exports, **MOCK Yardman adapter**, reconciliation, reports |
| `invoices.py` | Supplier invoice intake: parsing, AI extraction, arithmetic checks, matching, duplicate detection, inbound email webhook |
| `dailies.py` | The Dailies (per-day diary) aggregation |
| `ask.py` | Ask YardApp: the AI classifies the question, and the answer comes from deterministic, permission-scoped DB queries |
| `horses.py` | Horse register, timeline, merge requests |
| `tasks.py` | Formal task engine (**disabled in V1**; the router returns 404) |
| `notify.py` | Job worker, notifications, Web Push, inbox |
| `admin.py` | Users and roles, configuration, audit log, job health |
| `storage.py` | Object storage client |
| `seed.py` | Legacy synthetic demo seeding (not used since the 2026-12-04 reset) |

Scripts (`scripts/`): `whatsapp_replay.py` (historical replay), `reset_operational.py` (demo-data wipe), `migrate_activities.py`, `cleanup_test_chat.py`, `demo_token.py`.

## 3. Database architecture
- 49 collections (see `DATABASE_COLLECTIONS.md`). Documents are plain dicts with a UUID `id`, `yard_id`, `created_at`/`updated_at` (ISO UTC strings), `created_by` and `version`. **There are no Pydantic/ODM models for stored documents.** Shapes are defined implicitly in each module, so there is no central schema validation.
- Idempotency comes from unique indexes (e.g. message `(author_id, client_id)`, charge `idempotency_key`, invoice file hash, job dedupe key).
- Concurrency control is optimistic (`version` + `update_versioned`, returning 409). Per-item locks on proposals use `find_one_and_update`.
- No transactions are used. A multi-step write (e.g. commit item → create record → create event → flag charge) can partially fail and leave inconsistent state.
- `events` is the cross-module horse timeline. `audit` records writes and privileged reads. `outbox`/`jobs` hold asynchronous work.
- Key operational collections: `messages`, `proposals` (AI output per message), `plans` (activities and instructions), `observations`, `measurements`, `treatment_instructions`, `administrations`, `service_requests`, `charge_candidates`, `invoices`/`invoice_lines`, `horses`, `users`, `channels`, `memberships`.

## 4. Information flow: message → intelligence → modules
```
Chat message (text | voice → whisper transcript | photo)
  └─ chat.post_message ─ stores message ─ asyncio.create_task(ai.process_message)   [in-process background task; lost if the server restarts mid-run]
        1. Skip: empty text, or trivial text matched by QUICK_SKIP regex ("ok", "thanks", "👍"…), already processed, confidential channel
        2. match_open_questions: if this channel has open clarifications (last 7 days) → LLM (MATCH_SYS) decides whether this message answers one
              → apply_answer() merges the answer into the original item and may commit it; if only_answer → stop
        3. Build prompt: MESSAGE_TIME (Dublin), AUTHOR, full HORSES register with aliases, STAFF names, OPEN_ACTIVITIES (open plans in this channel or by this author),
           RECENT_THREAD (last 5 messages, context only), REPLYING_TO
        4. LLM extraction (system_prompt(), Claude Opus 5.5) → JSON {classification, items[]}
        5. validate_item() per item: deterministic horse resolution, permission-filtered candidates, dose/value must appear in source text,
           required-field check, task_ref must be a real open activity, billable forced false except activity_completed
        6. Items saved to `proposals` (one document per message)
        7. auto_handle(): tier() each item
              auto                → commit_item() as the author (source-reported) → module record + timeline event (+ potential charge if billable completed activity)
              needs_clarification → listed in Needs Attention (missing fields, unresolved/ambiguous horse, flags, confidence < 0.6)
              needs_verification  → listed in Needs Attention for authorised staff (all medication items; items the author lacks permission for)
commit_item() routes by type:
  instruction / exercise_plan / feed_change / movement  → activities.create_activity  (plans, status planned)
  instruction_update / instruction_cancel               → activities.change_activity (rescheduled / cancelled)
  activity_completed                                     → change_activity(complete) on the linked activity, or a new completed activity
  treatment_instruction                                  → treatments.create_instruction  (ALWAYS draft; activation is a separate authorised step)
  administration                                         → refused (must be recorded against a scheduled occurrence in Treatments)
  measurement                                            → treatments.add_measurement
  service_request / service_completed                    → ops service requests / completion (clipping, farrier, chiropractor)
  observation / equipment_request                        → observations / requests collections + event
  note                                                   → event only
Read side: Dailies (dailies.py), Horse page timeline (horses.py + events + plans), Ask YardApp (ask.py), Accounts (charge_candidates), Needs Attention (activities.attention)
```

## 5. How records, corrections, cancellations and completions connect
- **Source link:** every AI-created record carries `source` = {message_id, proposal_id, channel_id, at, text (first 300 chars), model, prompt_version, auto}. Clarified records also carry `clarified_by` and `clarification`, plus `reply_message_id` when the answer came from a group-chat message.
- **Activities (`plans`, subtype `activity`):** `status` ∈ planned, rescheduled, cancelled, reported_completed, verified_completed. `completion_unconfirmed` is *computed* when a planned date or time has passed with no report. `history[]` holds each status change with its time and source. `completion_source` records who reported completion and from which message. `verification` is source_reported or verified (`/api/activities/{id}/verify`; medical categories need `treat.authorise`).
- **Corrections / reschedules / cancellations:** the AI must reference an existing open activity id (`task_ref`), which is validated against OPEN_ACTIVITIES. An invalid reference is removed and the item goes to clarification. The original record is updated in place, with history appended. No new record is created.
- **Completions:** linked to the open activity by `task_ref` when the AI finds one; otherwise a new completed activity is created. Service completions mark the matching open `service_requests` row done, or create and complete one.
- **Timeline events** are written at each step (`events`). Known weakness: earlier events (e.g. "Farrier requested · planned") are **not updated** when the request is later completed, so the horse timeline can show a stale "planned" line beside the completion (see screenshot `d_08`).
- **Charges:** only `activity_completed` items with `billable=true`, and service completions under signed-off rules, create `charge_candidates` (status `potential`), keyed idempotently by proposal/item/horse/owner. When the real service completion arrives, `reconcile_flagged` converts the flag. Duplicate checks run against other candidates and the (mock) Yardman snapshot.
- **Medication:** chat → `treatment_instructions` status `draft` → an authorised person activates it in Treatments (all clinical fields required) → `administrations` occurrences → each administration is recorded with actual dose, route and time.

## 6. Authentication and environment
- `core.resolve_user`: a request carrying a Clerk token or session is verified with Clerk. A request with **no token**, when `PREVIEW_AUTO_LOGIN_EMAIL` is set **and** the Clerk publishable key starts with `pk_test_`, is resolved to the owner account. The owner then acts with their `preview_role`, which defaults to `trainer` (switchable via "View app as" on the You page).
- With a live Clerk key (`pk_live_`), the bypass is inactive by construction. This has **not been verified in a live deployment**.
- New Clerk users get role `pending` (no access) unless their verified email is in `ADMIN_EMAIL`.
