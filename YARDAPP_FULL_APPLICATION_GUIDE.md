> **Update 2026-12-21/22 (branch `dev/hardening-2026-12-21`). This supersedes the sections below wherever they differ.**
> - **Corrections 2026-12-22:**
>   - Interrupted portal and medication confirmations are now repaired automatically (repeat request, start-up and 3-minute recovery).
>   - Doses are claimed on the course record, so a cancellation and a confirmation sent at the same moment are strictly ordered.
>   - The intelligence engine is complete (one engine; photos, PDFs, Word and voice) and compares the specific product or procedure, status and date.
>   - Confidential material is removed before any request is built.
>   - The spending ledger is atomic (reserve, then settle).
>   - See `audit/DEVELOPMENT_REPORT_2026-12-22.md` and `docs/INTELLIGENCE_INTEGRATION.md`.

> - **Accounts:** the legacy Accounts & Billing system has been removed.
>   - Gone: `/accounts`, `/dailies/accounts`, `/dailies/charges/:id`, `/invoices`, `charge_candidates` generation, the invoice inbox and mock Yardman.
>   - You → Accounts (`/accounts/day`) is the only Accounts system. Its rules are in `docs/ACCOUNTS_BUSINESS_RULES.md`.
>   - Peptizole and Antepsin are charged on confirmed tubes. Farrier work is never charged.
>   - Racing / Transport appears only once a horse is confirmed as travelled; separate lorries are supported, and there are no staff-only trips.
>   - Each Accounts horse row shows the owners on the activity date and an allocation status.
> - **Medication:** only admin, trainer, vet, barn manager and yard staff may confirm a dose.
> - **AI and intelligence:**
>   - Paid AI (per-message reading, voice transcription, the Ask parser) is off by default.
>   - The per-message engine never records anything on its own.
>   - The once-daily reconciliation (`backend/intelligence.py`, `docs/INTELLIGENCE_INTEGRATION.md`) only creates source-linked suggestions, shown on the Attention page.
> - **Ask YardApp** also answers racing questions and "what was not captured".
> - **Report:** `audit/DEVELOPMENT_REPORT_2026-12-21.md`.


# YardApp: full application guide (audit handover)

**Prepared:** 2026-12-21, from the code on the `main` branch of the Emergent workspace (the commit published with this file).
**Purpose:** let an independent agent (ChatGPT, Codex) understand, inspect and test YardApp as it works today.
**Status of this document:** it describes the code, not the intention. Wherever intention and code differ, both are stated (see §14).
Nothing in the application was changed to produce it. The only additions are documentation and test tooling in `audit/`.

Companion files:

| File | Contents |
|---|---|
| `audit/REFERENCE_GENERATED.md` | Generated from the code: every role, every permission, all 200+ API routes with the permission each needs, every structured form field and option, medication courses and prices, Dailies group mapping, database indexes. Re-run `python audit/generate_reference.py`. |
| `audit/README.md` | How to run the isolated test environment (fictional data, no AI, no notifications, no live HRI). |
| `audit/test_journeys.py` | Executable end-to-end journeys that match §11. |
| `audit/TEST_RESULTS.md` | Latest results of every test suite, with the commands used. |
| `docs/memory/PRD.md` | The development history, in the order the user asked for features. It is the record of intent. |

Conventions used below:
- `collection.field` is a MongoDB record.
- "Dailies" is the Dailies tab. "Accounts-by-day" is You → Accounts (`/accounts/day`). "Accounts & billing" is the older You → Accounts & billing (`/accounts`).
- **[VERIFIED]** means checked by an automated test in this exercise. **[CODE]** means read from the code but not exercised. **[NOT TRACED]** means not followed in detail.

---

## 1. What the application is

YardApp is a mobile-first, WhatsApp-style messaging app for Henry de Bromhead Racing (yard id `knockeen`). Its principle is that staff enter information once, in a chat:
- **Chats** carry normal messages and **structured instructions**, entered through "Add instruction or horse data".
- **Dailies** shows what is due or done on a given day, and the confirmations of what was administered.
- **Horse profiles** keep the history.
- **Portals** give visiting professionals (vet, farrier, clipper, lorry driver) a single day list to tick.
- **Accounts** shows potential chargeable items.

### 1.1 Architecture
- **Frontend:** React (CRA + craco, Tailwind, shadcn/ui), mobile-first PWA, in `frontend/src`. Pages are in `frontend/src/pages`, shared components in `frontend/src/components`, offline outbox and caching in `frontend/src/lib/api.js`, uploads in `lib/uploads.js`.
- **Backend:** FastAPI (`backend/server.py`) with one router per module. Every route is under `/api`.
- **Database:** MongoDB (Motor). The database name comes from `DB_NAME`. Collections are created on demand; unique indexes and validators are declared in `server.py` (`INDEXES`, `VALIDATORS`) and built at startup in a background task (see known issue K2).
- **Sign-in:** Emergent-managed Clerk (`backend/clerk_auth.py`), using email + password, email code or phone. New people become `pending` until an administrator approves them with a role (Admin → Users). Preview builds can auto-sign-in one configured administrator (`PREVIEW_AUTO_LOGIN_EMAIL`), who can "view as" any role (`POST /api/preview-role`).
- **Environments within one deployment:** `core.ENVS`, selected with the `X-Yard-Env` header and only where `env_switch_allowed()`, i.e. not in production.

  | Env | Database | Use |
  |---|---|---|
  | `main` | `DB_NAME` | The app |
  | `autotest` | `DB_NAME_autotest` | pytest |
  | `replay` | `DB_NAME_replay` | Historical WhatsApp replay. Read-only except replay controls and Ask |
  | `fictional` | `DB_NAME_fictionaltest` | Independent fictional test route. Read-only except test controls and Ask |

- **Production:** `https://yardapp-stage.emergent.host` (Emergent hosting). `ENV` is `live` when the Clerk key is `pk_live_…`, otherwise `preview`. Scheduled jobs (`.emergent/crons.yml`) only act in `live`, except the backup job.

### 1.2 Background processes started by `server.py` [CODE]
| Process | File | What it does |
|---|---|---|
| Message-processing workers | `jobs.py` | `PROCESSING_WORKERS` (default **4**) per environment. They claim `processing_jobs` and run the AI reader (`ai.process_message`). |
| Recovery scan | `jobs.py` | Every `PROCESSING_RECOVERY_S` (300 s). Creates jobs for stored messages that have none. |
| Ledger recovery | `ledger.recover()` | At startup. Re-runs follow-on updates interrupted mid-write (`write_journal`). |
| Reliability monitor | `reliability.py` | Every minute. Finishes interrupted structured messages and pushes, runs checks, and emails the administrator about unrecovered failures (`reliability_alerts`). |
| Notification worker | `notify.run_worker` | Sends web pushes from the `jobs` queue (dose reminders, task reminders, message pushes). Quiet hours are in config `notifications`. |
| HRI horse sync scheduler | `hri_routes.startup` | Off until an admin enables automation. |
| Scheduled endpoints (`.emergent/crons.yml`) | | `hri-morning-sync`, `hri-declarations` (11:00 Dublin), `hri-results` (21:30 Dublin), `wheniwork-sync`, `backup` |

---

## 2. Screens

Routes are in `frontend/src/App.js`. Bottom tabs: **Chats, Dailies, Horses, You**. Portal users see only their portal (`PortalApp` in `pages/Portal.jsx`).

| Route | Screen | Purpose | Who |
|---|---|---|---|
| `/` | Chats | WhatsApp-style list of group chats and direct messages; unread counts; archive/pin | `chat.use` |
| `/chat/:id` | Chat thread | Messages, voice notes, photos/files, replies, reactions, edit (15 min), delete (me / everyone), star, pin, forward, info, search. "Add instruction or horse data" opens the structured categories (2-column icon buttons, 4 visible plus "View all categories") | members of the chat |
| `/dailies` | Dailies landing | One row per group with a count for the chosen day; date picker; "Needs attention"; waiting medication ticks | approved staff |
| `/dailies/c/:group[/:sub]` | Dailies category | `treatments` = medication tick lists (`MedChecklist`); `monitoring` = Horse Monitoring cards; `services` = Farrier and Clipping cards plus other services; `racing_movements` = Racing / Transport trip cards; `veterinary`, `exercise_feeding`, `other` = activity rows | approved staff |
| `/dailies/accounts` | Accounts in Dailies (older) | Financial summary (`finance.py`) | `accounts.view` |
| `/dailies/charges/:id` | Charge detail | One `charge_candidates` record with history and decision | `accounts.view` |
| `/dailies/attention` | Needs attention | AI readings that need clarification or verification | approved staff |
| `/horses`, `/horses/:id` | Horses / horse profile | Register; per-horse record sections (treatments, readings, observations, services, racing, history, structured entries); owners hidden without permission | `horses.read_all` or the person's barns |
| `/you` | You | Profile, settings, links to the screens below, View-as (preview only) | everyone |
| `/treatments` | Treatments, monitoring & vet | Treatment instructions, administrations, measurements | approved staff |
| `/services` | Clipping, farrier & chiropractor | `service_requests` (older service model) | approved staff |
| `/racing` | Racing, gallops & entries | `races`, `race_entries` (older model) | `racing.read` |
| (retired 2026-12-22) | Travel & movements: removed from navigation; `/api/trips` records kept as history. Non-racing trips are now created in the Transport portal | `trips` (history only) | — |
| `/incidents` | Health & safety incidents | Confidential incidents | `incidents.report` / `incidents.manage` |
| `/accounts/day` | **Accounts-by-day** | Potential chargeables for one day: Treatments & Medication, Veterinary, Farrier, Clipping, Racing / Transport; racecourse distances | `accounts.daily` (accounts, admin, trainer) |
| `/accounts` | **Accounts & billing** (older) | `charge_candidates` list, approve/reject, rules, Yardman (mock) export and reconcile | `accounts.view` (accounts, trainer; **not admin**) |
| `/invoices` | Invoice inbox | Supplier invoices (upload / email / chat attachment) parsed and matched to charges | `accounts.view` |
| `/portal/vet`, `/portal/farrier`, `/portal/clipping`, `/portal/transport` | Portals | See §5 | the portal permission |
| `/admin` | Administration | Users and roles approval, processing status, reliability, HRI and When I Work status and sync, backups, security checkpoint | `users.manage` |
| `/imports` | Roster import | Horse register CSV dry-run and commit | `import.roster` |
| `/replay` | Historical replay | WhatsApp export replay and the fictional test route (preview only) | `users.manage` |
| `/tasks` | Tasks | Formal task management. **Disabled** (`FEATURE_TASK_MANAGEMENT` off; redirects to `/`) | — |
| `/horse-dailies-demo` | Horse Dailies demo | An early prototype page; kept, not linked in the main navigation [NOT TRACED] | — |
| `/sign-in`, `/sign-up`, `/phone` | Sign-in | Clerk | public |

---

## 3. Roles and permissions

The source of truth is `backend/core.py` (`ROLES`, `ROLE_LABELS`, `PERMS`, `PORTAL_ROLES`, `PORTAL_PATHS`). The full matrix is in `audit/REFERENCE_GENERATED.md`.

| Role | Meaning | Key abilities |
|---|---|---|
| `admin` | System administrator | users.manage (approve/role/revoke), all chats, Accounts-by-day; **no** `accounts.view` (cannot open Accounts & billing) |
| `trainer` | Henry | Everything operational; meds.manage; accounts.view/decide/daily; all portals (to view) |
| `accounts` | Accounts office | accounts.view/decide/manage/daily; rates |
| `barn_manager` | Barn manager | meds.manage; horses.manage; vet/farrier/clipping portals (view) |
| `racing_office` | Racing office | racing; horses.manage; roster import; transport portal (view) |
| `vet` | Veterinary-authorised staff member | meds.manage; clinical records |
| `hs_manager` | Health & safety | incidents.manage |
| `yard_staff` | Yard staff | chat, monitoring, meds.confirm. Note: `horses.read_all` **includes yard_staff**, so barn scoping does not restrict them in practice |
| `visiting_vet` | Vet (portal) | Only the Vet portal |
| `farrier` | Farrier (portal) | Only the Farrier portal |
| `clipper` | Clipper (portal) | Only the Clipping portal |
| `driver` | Lorry driver | Only the Transport portal |
| `pending` | Awaiting approval | Nothing (403 on every route except `/api/me`) |

How enforcement works:
- `core.active_member` refuses `pending` users. It also refuses portal roles on any path that is not in `PORTAL_EXACT` (`/api/me`, `/api/presence`) or under `PORTAL_PATHS`.
- `require_perm(...)` then checks the named permissions. Several permissions (`meds.confirm`, `chat.use`, `incidents.report`) list the portal roles too, but the path restriction blocks them. [VERIFIED: portal users get 403 on chats, Dailies, Accounts and meds]
- Horse visibility uses `allowed_horse_ids(member)`: everyone with `horses.read_all` sees all horses, others only horses in their `barn_ids`.
- Confidential chat: "Knockeen Accidents" (`restricted: true`) only has the restricted member list, and is never sent to AI (replay rules).

Approval flow: a new sign-in creates `users{role:"pending"}` and pushes to administrators. An admin sets the role in Admin → Users. A user whose email is in `ADMIN_EMAIL` becomes `admin` automatically on first sign-in. Revoked users (`active:false`) get 403.

---

## 4. Structured chat input categories

Posting: `POST /api/channels/{cid}/structured {client_id, type, entries[]}` (`backend/structured.py`).
- Each entry names a horse **picked from the register**: typed names never become horses, and the horse must be visible to the sender.
- Each message has 1 to 60 horses, with no horse twice.
- The message text is generated by the server. The message is stored with `analyse:false`, so **structured messages are never read by the AI**.
- The horse records are written by `complete_structured`, exactly once (see §9).

| Category (`type`) | Fields (required marked *) | Records written | Dailies home | Portal | Accounts |
|---|---|---|---|---|---|
| Peptizole (`peptizole`) | horse*, start*, last* or **Race Date** mode (race date + 12/16/custom 1–16 days, last = race − 4 days); optional linked Antepsin (starts Peptizole start + 3, ends race − 1, or Peptizole last + 3 without a race date); note | `treatment_instructions` (+`course` when the sender has meds.manage), `charge_candidates` MED "potential" per owner (older Accounts), `structured_entries`, `events`, `operations` | Treatments & Medication → Peptizole card (Starters / Continuers / Finishers); tick "Given 1/2 tubes" | — | Accounts-by-day per **administration**: €18 × tubes |
| Antepsin (`antepsin`) | as Peptizole without race mode | same | Antepsin card | — | €6.25 × tubes |
| Antibiotics (`antibiotics`) | horse*, product* (Doxivet / Wondercef / Baytril; the internal key for Baytril is `demo3`), start*, last*, note | same as Peptizole | own card per antibiotic; tick, **no tubes** | — | listed, price "to be set" |
| Other Medication (`other_medication`) | product*, start*, last, dose, frequency, status* (Instructed/Started/Given/Finished/On hold/Stopped) | `treatment_instructions` (status recorded as reported, never as an administration). If status is Instructed/Started/Given, **and** last is set, **and** the sender has meds.manage: `course` type `other`, doses/day parsed from frequency (twice / bd / q12h / every 12 hours → 2; tds / 8 hourly → 3; qid / 6 hourly → 4; otherwise 1) | Other Medication card, one tick per dose | — | each dose given, price "to be set" |
| Temperatures (`temperatures`) | horse*, temperature* 30–45 °C, note | `measurements{type:"temperature"}` | Horse Monitoring → Temperatures card (flagged at or above config `thresholds.temperature_c`, default 38.5) | — | no |
| Leavers (`leavers`) | horse*, amount left* (1/2, 1, 2, 3 scoops), temperature, note | `observations{category:"feeding"}` + a temperature `measurements` record if given | Leavers card **and** Temperatures card | — | no |
| Left their oats behind (`oats_left`) | horse*, note | `observations{category:"feeding", text:"Left their oats behind…"}` | Left their oats behind card | — | no |
| Weights (`weights`) | mode* (Request weights / Record weight), kg* (Record), date* | Record: `measurements{type:"weight"}`. Request: `events` + `structured_entries` only | Weights card. A request shows "Requested" until that horse has a weight the same day; racing weights from the Transport portal show "Racing weight · course" | — | no |
| Bandages / Poultices (`bandages`) | type*, location, when, frequency, start*, last, status* | `events`, `structured_entries` | Bandages / Poultices card on every day from start to last (or start only) | — | no |
| Trot-up (`trot_up`) | mode* (Instruction / Result), when, time, result*, date* | `events`, `structured_entries` | Trot-ups card (no tick) | — | no |
| Vet Board (`vet_board`) | procedure*, status* (Requested / Completed), details, date* | `events`, `structured_entries`; when Requested/Completed also a `plans{category:"vet"}` record synced into `operations` | Veterinary | Vet portal | Veterinary, once ticked in the portal (price to be set) |
| Stomach Scope (`stomach_scope`) | mode* (Request scope / Record result), result*, SQ, GL, date* | as Vet Board. A "Record result" with Clear/No ulcers/… is an observation only, with no plan | Veterinary | Vet portal (requests) | Veterinary once ticked |
| Farrier / Feet (`farrier`) | activity*, feet, status* (Requested / Completed / Observed / Postponed / Cancelled), date* | Requested/Completed → `plans{category:"farriery"}` + `operations` | Horse Services → Farrier card | Farrier portal | Farrier once ticked |
| Clipping (`clipping`) | status* (Needs clipping / Clipped / Postponed / Cancelled), clip, sedation, date* | Needs clipping/Clipped → `plans{category:"clipping"}` + `operations` | Horse Services → Clipping card | Clipping portal | Clipping once ticked |
| Going Racing (`going_racing`) | race date*, racecourse* (from HRI declarations for that date), horses* (**only those HRI shows declared** at that course and date), staff (YardApp users and When I Work staff), note. One meeting per message | `events{type:"structured.going_racing"}`, `structured_entries` (the trip is derived from these) | Racing / Transport trip card on the race day | Transport portal on the race day | Racing / Transport once the driver ticks horses/staff that went |

**Postponed / Cancelled / On hold / Stopped** statuses give `kind:"update"`. They are recorded as events only and do **not** cancel an earlier plan or course (see K5).

The category picker orders the four most-used categories first, per person; the defaults are Peptizole, Antepsin, Left their oats behind and Temperatures (`/api/structured/types`).

---

## 5. Portals

The common code is `backend/portals.py` and `frontend/src/pages/Portal.jsx`. A portal user who signs in sees only their portal, with a day picker. Staff with the portal permission (trainer, admin, barn manager or racing office, depending on the portal) can open portals from You.

### 5.1 Vet / Farrier / Clipping (`JOBS` table)
| Portal | Rows shown | Tick stored in |
|---|---|---|
| Vet | Dailies group `veterinary` (all vet rows of the day, including AI-read vet activities) | `vet_jobs` |
| Farrier | Dailies group `services`, category `farriery` | `farrier_jobs` |
| Clipping | Dailies group `services`, category `clipping` (includes older `service_requests` for clipping, e.g. from AI reading or seed data) | `clipping_jobs` |

- `GET /api/portal/{kind}?date=` returns the rows.
- `POST /api/portal/{kind}/done {date,row_id,done}` ticks a row: it upserts `{date,row_id,op_id,title,horses,done,done_by,done_at}` and records `events{type:"<kind>.done"}`.
- Ticking twice returns `repeat`. Future days are refused. Unticking keeps the record with `done:false`.
- The tick does **not** change the plan or operation state. Dailies overlays "Done by vet / farrier / clipper".

### 5.2 Transport (`/portal/transport`)
- `trips(day)` builds one trip per racecourse from that day's Going Racing entries (horses, staff, notes), merged with `transport_trips` (driver ticks).
- The driver ticks each horse and staff member Went / Didn't go and records a racing weight in kg: `POST /api/portal/transport/tick`. A weight also writes a `measurements{type:"weight", source.transport_trip, source.racecourse}` record.
- The driver is the person who last ticked.
- Distances come from config `racecourse_miles`, set in Accounts-by-day; the return trip is 2× the one-way distance.
- Each horse shows its HRI result (§6.2).

---

## 6. External connections

### 6.1 HRI (Horse Racing Ireland, read-only)
The client is `backend/hri_client.py`. It logs in through the web form with a headless browser and then **only issues GET requests**.
- **Each login ends any other session on that HRI account.**

Credentials come from env `HRI_ACCOUNT_NUMBER/PIN/PASSWORD`, or encrypted in `hri_secure_config`. One lock serialises all HRI work.

| Feature | Module | Schedule | Writes |
|---|---|---|---|
| Horse and owner sync | `hri_routes.py`, `hri_sync.py`, `hri_matching.py` | off until an admin enables it; manual from Admin | `hri_horses`, `hri_sync_runs`, `hri_settings` |
| Declarations | `hri_declarations.py` | 11:00 Dublin (live only), or manual `POST /api/portal/declarations/refresh` | `hri_declarations{date,racecourse,race,off_time,horse_name,horse_id,active}` |
| Results | `hri_results.py` (`GetPastRaces`, `GetRaceResultDetail`) | 21:30 Dublin for today and yesterday (live only), or manual `POST /api/portal/results/refresh` | `hri_results` (yard horses or trainer "Bromhead" only), `hri_result_meetings{complete}` |

### 6.2 How HRI results are used
- A horse shows **Ran · place** when it is in the results.
- It shows **Did not run** when it is a non-runner, or when it is missing from a meeting whose results are complete.
- Nothing is shown when HRI has no complete result for that meeting yet.
- Matching is **by horse name** (country suffix ignored).

### 6.3 When I Work (read-only)
`backend/wiw.py`, credentials `WIW_EMAIL/WIW_PASSWORD`. It syncs the active staff daily and on demand into `staff_directory`, linked to YardApp users by email or phone. These staff can be picked for Going Racing.

### 6.4 Other connections
| Connection | Status |
|---|---|
| Yardman (accounts system) | **Mocked**: `yardman_mock_transactions`, `/api/yardman/mock/*`. The planned "Approve to Yardman" button does not exist |
| AI | Emergent Universal Key, model `claude-opus-5-5` (`AI_MODEL`), routing `advanced_only` (see §8). Also used for voice transcription (`whisper-1`), invoice parsing and Ask YardApp |
| Email | Emergent-managed email: administrator alerts, approvals |
| Web push | VAPID |
| File storage | Emergent object storage, or `LOCAL_STORAGE_DIR` |

---

## 7. How the sections connect

```
Chat (structured) ─► structured_entries ─► measurements / observations / treatment_instructions / plans / events
        │                                        │                     │
        │                                        │                     └─► operations (ledger) ─► Dailies groups ─► portals (vet/farrier/clipping)
        │                                        │                                                         │ tick ─► *_jobs ─► Accounts-by-day
        │                                        └─► Dailies cards (Horse Monitoring) and the horse profile
        ├─► (medication) course ─► Dailies tick list ─► administrations ─► Accounts-by-day (Treatments)
        │                 └─► charge_candidates MED "potential" (older Accounts & billing)
        └─► (going_racing) events ─► trips(day) ─► Dailies Racing / Transport + Transport portal ─► transport_trips ─► Accounts-by-day
                                                         ▲ HRI declarations (allowed horses) and HRI results (Ran / Did not run)
Chat (free text, voice, photo) ─► processing_jobs ─► AI reader ─► proposals ─► auto-commit or Needs attention ─► plans / service_requests /
        treatment_instructions (draft) / measurements / observations ─► operations ─► Dailies;  charge_candidates "potential" ─► Accounts & billing
```

**Horse profile** (`/horses/:id`) reads every one of these collections by `horse_id`, plus `events` (the timeline). Withdrawn records are hidden everywhere through `core.find_all`.

---

## 8. Automatic and manual processing

| Recorded automatically | Requires manual input |
|---|---|
| Message text, author, times (`entered_at` on the phone vs `created_at` on the server), delivery | Every structured entry, picked per horse |
| Structured records, Dailies placement, horse timeline events | Medication ticks (one per horse, per day, per dose) |
| Daily medication schedule (from start to last day, inclusive) | Portal ticks (vet, farrier, clipper) |
| Trips from Going Racing | Driver ticks (went / didn't go, racing weight) |
| HRI declarations and results (live only) | Racecourse distances |
| Potential charges: older `charge_candidates` from AI readings and medication instructions | Prices other than Peptizole / Antepsin; charge decisions in Accounts & billing |
| AI reading of every normal text, voice note and photo message (see below) | Answers to Needs Attention questions; verification of medication reported in free text |

### The AI reader is switched on
- **Free-text messages are read by AI.** `chat.post_message` enqueues every message whose `analyse` is not false, and the frontend sends `analyse:true` by default. This covers text messages, voice notes (transcribed), photos and files.
- **It is active in preview and production.** Workers run unless `PROCESSING_WORKERS=0`.
- **Evidence in the preview database (2026-12-21):** 38 `processing_jobs` done, 912 `ai_usage` records, the last one on 2026-12-18.
- **What a reading does.** The model (`ai.extract`, prompt `extract-v1.9`) returns items. `ai.tier` then classifies each one:
  - `auto`: committed straight to records.
  - `needs_clarification`: missing horse or fields, flags, or confidence below 0.6.
  - `needs_verification`: any medication, or the sender lacks the permission.

  The last two go to Needs attention (`proposals`, `activities.attention`).
- **Charges from readings.** `ai.flag_charges` creates `charge_candidates{status:"potential"}` with a service code: VET, FARR, CLIP, CHIRO, MED, TRANS and so on. RACE is only created when billing rule `race_entry_fees` is on; it is off by default.
- **To switch it off:** set `PROCESSING_WORKERS=0`, or send messages with `analyse:false`. Messages stay queued and are not lost.
- **In the audit environment,** workers are 0 and every AI key is blank. [VERIFIED: a free-text message is stored and left `queued`]

---

## 9. Database effects of each action

| Action | Created | Updated | Removed |
|---|---|---|---|
| Send text message | `messages`, `message_identity` (sender authority at posting), `processing_jobs`, push `jobs`/`notifications` | `memberships.last_read_at` | — |
| Send structured message | `messages{kind:"structured", structured_pending}` then `structured_entries{id:"<msg>:<i>"}` + the records in §4 + `events` (+ `operations`, `charge_candidates`, `audit`) | `messages.structured`; `treatment_instructions.course` | — |
| Edit text message (author, 15 min) | new `processing_jobs` (re-read) | `messages.text`, `edit_history` | records from the old wording are **withdrawn** (`withdrawn:true`) |
| Delete for me | — | `messages.hidden_for` | — |
| Delete for everyone (author within 2 days, or admin) | `message_deletions` (original kept, restricted), `audit` | `messages{deleted, text:""}` | all records in `WITHDRAWABLE` linked to the message are withdrawn: events, measurements, observations, treatment_instructions, charge_candidates, plans, service_requests, operations, activities, structured_entries; open proposals withdrawn; queued jobs cancelled |
| Medication tick | `administrations{med_key, client_id, tubes, dose, status:"given"/"omitted"}`, `events`, `audit` | `operations.links/history` | — |
| Correct a tick | `events` | `administrations.status="corrected"`, `med_key` moved to `med_key_void` | — |
| Amend course (meds.manage) | `events`, `audit` | `treatment_instructions` dates, version, `course.history` | — |
| Cancel course (meds.manage) | `events`, `audit` | `course.status="cancelled"`, `status="cancelled"` | future days drop from Dailies; given days stay |
| Portal tick (vet/farrier/clipping) | `<kind>_jobs`, `events` | — | untick: `done:false` (kept) |
| Driver tick | `measurements` (weight) | `transport_trips` | — |
| Set racecourse distance | — | config `racecourse_miles` | — |
| HRI declarations / results refresh | `hri_declarations`, `hri_results`, `hri_result_meetings` | status configs | declarations no longer listed by HRI become `active:false` [CODE] |
| Charge decision (Accounts & billing) | `audit` | `charge_candidates.status`, `history` | — |

---

## 10. Accounts

There are **two independent Accounts views**, and they are not reconciled with each other (K3).

### 10.1 Accounts-by-day (`GET /api/accounts/day`, You → Accounts) [VERIFIED]
- **How it works.** It is **calculated live from operational records**. Nothing is stored and nothing is approved or sent anywhere.
- **Sections:**
  - **Treatments & Medication:** each `administrations{status:"given"}` that day for a course medication, grouped by horse.
    - Peptizole and Antepsin are priced at €18 and €6.25 per tube × tubes. The prices are in `portals.PRICES`, overridable by config `price_list`.
    - Antibiotics and Other Medication show "price to be set". Other Medication appears once per dose.
  - **Veterinary / Farrier / Clipping:** one item per portal tick (`<kind>_jobs{done:true}`), price "to be set".
  - **Racing / Transport:** one item per trip with at least one horse or staff member ticked as went. It shows racecourse, return mileage (or "distance not set"), driver, horses with weight and HRI result, and staff. Price "to be set".
- **Owner attribution: none.** Items are per horse only. Owner shares are not applied, and no account is named.
- **Not built:** approve, send to Yardman, the other price lists, and persistence. A day's view changes if underlying records change, for example after unticking or correcting.

### 10.2 Accounts & billing (`/accounts`, `charge_candidates`) [CODE; MED potential VERIFIED]
- **Sources:**
  - AI readings (`ai.flag_charges`).
  - Structured Peptizole / Antepsin / antibiotic messages: one MED potential charge per course, dated the start date, created when the instruction is posted and **before any dose is given**.
  - Seed data.
- **Owner attribution** (`accounts.potential_charges`):
  - For each horse, the owners on the service date come from `horse_owners{from,to,share}`, and there is **one candidate per owner with its share**.
  - With no owner, `account_id` is null.
  - The price comes from the first active `charge_rules` record for the service code on that date. An owner-specific rule (`account_ids`) wins over a general one.
  - An amount is only estimated when the rule is `office_signed_off`; otherwise the amount is unknown.
- **Idempotency:** `idempotency_key = potential|<ref>|<horse>|<account>` is unique, plus a duplicate check against similar candidates (`dup_check`).
- **Lifecycle:**
  - potential → approved / rejected (accounts.decide), then export batch → Yardman (**mock**) → posted → reconciled.
  - "Already in Yardman" is manual.
  - Locked statuses cannot be changed (`ledger.LOCKED`).
- **Notifications:** trainer and accounts users get a push "Possible charge from chat".

### 10.3 Charging rules: implemented vs agreed
| Rule in code | Agreed with Henry? |
|---|---|
| Peptizole €18 per tube; Antepsin €6.25 per tube; charged per confirmed administration | Yes (user message) |
| Antibiotics are not tubes | Yes (user message); price not given |
| Vet / farrier / clipping chargeable once ticked in the portal | Yes (user message); prices not given |
| Racing / Transport chargeable per trip (course, mileage, staff, driver) | Yes as an idea; the formula (per mile, per staff member, per horse split) is **not agreed** |
| Other Medication per dose, price to be set | User chose "price to be set"; prices not agreed |
| Race entry fees not charged unless the `race_entry_fees` billing rule is on | Agreed 2026-12-05 |
| Owner split by `horse_owners.share` (older Accounts only) | **Not confirmed** for Accounts-by-day; owner data is not yet loaded from a real source |
| Synthetic seed rules (CLIP €45, FARR €80, CHIRO €60, MED-ADMIN unsigned) | **Fictional**, demo data only |
| MED potential charge created at instruction time (older Accounts) | **Not agreed**; this conflicts with "charge when administered" |
| Supplements, vet services, transport, farrier and clipping price lists | **Not provided** |

---

## 11. Example journeys

The fictional users are listed in `audit/fixture_summary.json` after setup: `demo_trainer`, `demo_barn_a`, `demo_staff_a`, `demo_vet`, `demo_racing`, `demo_accounts`, `demo_admin_demo`, `audit_visiting_vet`, `audit_farrier`, `audit_clipper`, `audit_driver` and `audit_pending`. Each journey below is automated in `audit/test_journeys.py`.

### J1 Peptizole and Antepsin [VERIFIED]
1. **Entered.** The trainer posts Peptizole for horse X (yesterday to day+2) and Antepsin (today to day+2) in Work.
   - Records: `messages`, then `structured_entries ×1` each.
   - `treatment_instructions` (status draft) with `course{type,status:"scheduled",issued_by}`.
   - `operations` and `events`.
   - `charge_candidates{service_code:"MED",status:"potential"}` per owner (older Accounts).
2. **Dailies today.** Treatments & Medication shows the Peptizole card with X under **Continuers** ("Due today · Giving 1 tube") and the Antepsin card with X under **Starters**. Accounts-by-day is empty for X.
3. **Completed.** Staff tick Peptizole with 2 tubes: `administrations{tubes:2, med_key:"<ins>:<date>", client_id}` and an `events` record "Peptizole given (2 tubes) — confirmed by …". The row shows "Given 2 tubes". Accounts-by-day shows Peptizole qty 2 = €36. Antepsin ticked gives €6.25.
4. **Submitted twice.**
   - The same tick re-sent with the same `client_id` (offline retry) returns `repeat:true`, with one record.
   - A different person ticking the same horse and day gets **409** "Already recorded by …". This depends on the unique index (K2).
   - A future day gets 422.
5. **Corrected.** The ticker or a meds.manage user posts a reason. The record becomes `corrected` and is kept, and the item leaves Accounts-by-day.
6. **Amended.** meds.manage changes the dates. Version and history are recorded and the Dailies days are recalculated.
7. **Cancelled.**
   - Future days disappear; given days stay.
   - Yard staff get 403.
   - The older MED potential charge is **not** withdrawn by cancellation [CODE].
8. **Race Date mode.** The server re-checks last = race − 4, the duration, and the linked Antepsin dates; inconsistent dates get 422.
9. **Sent by yard staff.** The message and records are saved, but there is **no tick list**: only trainer, vet or barn manager instructions are scheduled.

### J2 Vet instruction, visit and outcome [VERIFIED for request → tick → Accounts]
1. A barn manager posts Vet Board "Bloods, Requested, today" for horse Y. This creates `structured_entries`, `events{status:"planned"}`, `plans{category:"vet", status:"planned"}` and `operations{group:"veterinary"}`.
2. Dailies → Veterinary shows it as Planned. The Vet portal lists it. Accounts-by-day has nothing yet.
3. The visiting vet ticks it. `vet_jobs{done:true}` and an `events` "Vet work done" record are written. Dailies shows "done by vet · name". Accounts → Veterinary shows the item (price to be set).
4. Untick: `done:false`, and the item leaves Accounts. A repeated tick returns `repeat`.
5. **Outcome.** There is no outcome field on the vet tick.
   - Results are recorded by posting again: Vet Board "Completed" with details, or Stomach Scope "Record result" with SQ/GL. Each is a separate entry.
   - A "Completed" post creates a **second** plan, already `reported_completed`. It is not linked to the request (K5).
6. **Cancelled.** Posting "Postponed/Cancelled" for farrier or clipping, or deleting the message, withdraws the plan. A portal tick already made stays (K1).

### J3 Farrier request and completed shoeing [VERIFIED]
Farrier / Feet "Front shoes, Requested, today" creates `plans{category:"farriery"}`. It appears in the Horse Services → Farrier card and the Farrier portal. The farrier's tick writes `farrier_jobs`; the Dailies card then shows "Done by farrier · name time" and Accounts → Farrier shows the item. Posting "Completed" directly, without a portal tick, creates a `reported_completed` plan, which shows as done in Dailies but is **not** in Accounts (Accounts only counts portal ticks).

### J4 Transport and racing [VERIFIED]
1. **Declarations.** Declarations come from HRI (in the audit environment, the fixture `hri_declarations` for today: Leopardstown races 3 and 5, Navan race 2).
2. **Entered.** The racing office posts Going Racing: date, then Leopardstown, then the declared horses, then staff.
   - An undeclared horse gets 422.
   - Two meetings in one message get 422.
   - It creates `events{type:"structured.going_racing"}` and `structured_entries` per horse.
3. **Displayed.** On the race date, Dailies → Racing / Transport shows a trip card for Leopardstown with horses ("Going"), staff, distance and driver ("not recorded yet"), and HRI badges once results exist. The Transport portal shows the same trip.
4. **Completed.** The driver ticks each horse "Went" and records a weight (512 kg).
   - This writes `transport_trips` and a `measurements` weight record. The weight appears in the Horse Monitoring → Weights card as "Racing weight · Leopardstown".
   - It also writes the staff ticks.
   - Accounts → Racing / Transport then shows Leopardstown with 240 miles return (fixture 120 one way), the driver, horses with weights and results, and staff.
5. **HRI results** (fixture): one horse "Ran · 2nd", one "Did not run" (non-runner).
6. **Amended or cancelled.** There is no edit for a Going Racing message. Deleting it withdraws its entries, so the trip loses those horses. Driver ticks stay in `transport_trips` (K1).

### J5 Clipping [VERIFIED]
Clipping "Needs clipping, Hunter, today" creates `plans{category:"clipping"}` titled "Hunter clip". It appears in the Horse Services → Clipping card and the Clipping portal. The clipper's tick writes `clipping_jobs`; Dailies then shows "Done by clipper" and Accounts → Clipping shows the item. The Clipping portal also lists older `service_requests` for clipping (for example AI-read or seed data) for the same day.

### J6 Temperatures, weights, poultices, trot-ups, leavers, oats [VERIFIED]
Each lands on its own Horse Monitoring dropdown card for the day (§4). None reaches Accounts. Recorded temperatures, weights and oats are not repeated as plain rows under the cards. A leaver's temperature appears on both the Leavers and Temperatures cards. Measurements can be corrected (`treatments.correct_measurement`, history kept) [CODE].

### J7 Other Medication [VERIFIED]
1. "AUDIT_Bute, today to tomorrow, 2g, every 12 hours, Instructed" from the trainer becomes `course{type:"other", doses:2}`.
2. Dailies → Other Medication card shows dose 1 of 2 and dose 2 of 2, each tickable on its own, with no tubes.
3. Each dose given is a separate `administrations` record (`med_key` suffix `#2`) and a separate Accounts item.

### J8 Normal chat message through the AI reader [CODE; not run in the audit environment]
1. "Farrier replaced Lantern's front shoe after second lot" in Work is stored, and a `processing_jobs` record is queued.
2. The worker calls the model and creates `proposals`.
   - If the item is clear, it is committed automatically: `plans`/`service_requests` (completed farriery), `operations` (Dailies → Horse Services), and `charge_candidates` FARR "potential" per owner (Accounts & billing). It is also listed in the Farrier portal for that day (category farriery).
   - If it is unclear or concerns medication, it goes to Needs attention for an answer or verification.
3. **Editing** the message re-reads it and withdraws the old records. **Deleting** withdraws them.

### J9 Accounts entries by origin (summary)
| Origin | Accounts-by-day | Accounts & billing |
|---|---|---|
| Peptizole/Antepsin tick | yes, priced | — |
| Peptizole/Antepsin/antibiotic instruction | — | MED potential per owner (at instruction) |
| Antibiotic / Other Medication tick | yes, unpriced | — |
| Vet / farrier / clipping portal tick | yes, unpriced | — |
| Driver ticks (trip) | yes, unpriced | — |
| AI-read service or vet message | — | potential per owner (rule price if signed off) |

---

## 12. Corrections, cancellations, rescheduling and duplicates

- **Duplicate submissions.**
  - Every client write carries a `client_id`.
  - Messages are unique on `(author_id, client_id)`; a repeat returns the original with `duplicate:true` [VERIFIED].
  - Structured entries use the deterministic id `<message>:<i>`, and each record has a `_already()` check on `source.message_id+item_idx`.
  - Medication ticks are unique on `client_id` and `med_key`.
  - Charge candidates are unique on `idempotency_key`.
  - Portal ticks upsert on `(date,row_id)`.
- **Corrections.**
  - Medication ticks are corrected with a reason and kept.
  - Measurements are corrected with history.
  - Text messages can be edited for 15 minutes; the edit re-reads the message and withdraws earlier records.
  - **Structured messages cannot be edited**: the only route is delete-for-everyone and resend.
- **Cancellations.**
  - Medication courses are cancelled through the API or UI (meds.manage); a status in a new message does not cancel them.
  - Plans and services posted as Postponed/Cancelled create update events only.
  - Activities read by the AI can be changed with `activities.change_activity` [NOT TRACED in detail].
- **Rescheduling.** Courses use amend (dates). Activities read by the AI become `rescheduled` [CODE]. There is no reschedule for structured vet, farrier or clipping plans: post a new entry with the new date.
- **Withdrawal model.** Records are withdrawn, never deleted (`withdrawn:true`). `find_all` hides them everywhere. Deleted message contents are kept in `message_deletions`.

## 13. Offline operation, reconnection and interrupted processing

- **Frontend outbox** (`lib/api.js`). Messages, structured posts and medication ticks are stored first in `localStorage` (`ya_outbox`) and shown as pending. `flush()` sends them in order.
  - Retryable failures (network, 401/408/425/429, 5xx) back off and retry automatically, and again when the app comes back online or visible.
  - Refusals (4xx) are kept and shown as failed with the reason, never dropped silently.
  - The `client_id` makes retries safe.
- **Uploads** (`lib/uploads.js`). Photos, files and voice are queued in IndexedDB, uploaded in chunks with exponential retry (up to 30 s), and kept in chat order.
- **Read caching.** Dailies and lists are cached in `localStorage` (`ya_cache:*`) and shown immediately offline, then refreshed.
- **Server-side.**
  - A structured message stores its entries inside the message (`structured_pending`) before any record is written. `complete_structured` claims it (`st_claim`, 60 s) and finishes it exactly once. The reliability monitor finishes any left unfinished after a crash [tests exist: `test_reliability_isolated.py`; see TEST_RESULTS for their current state].
  - AI jobs use leases (240 s), attempt tokens, up to 5 attempts with backoff (10 s / 30 s / 2 min / 10 min), and same-chat ordering. Jobs are recovered after restart.
  - Ledger follow-on writes are journaled and re-run (`write_journal`, `ledger.recover`).
  - Push sends are repaired (`push_pending`).
  - Backups are taken daily by cron with restore tests (`security.py`).

## 13a. Professional portals and custom transport (phase 4, 2026-12-22)

Portal-only roles: visiting vet, farrier, clipper, lorry driver, chiropractor, physio. Each role sees only its own portal at `/portal`: no chats, no Accounts and no other professions' work.
- **Vet**: procedures show one per row. Stomach Scope, Bloods, X-ray and Tracheal Wash need a result before they can be ticked. "Performed — results pending" is a separate state, and the result completes it later. A read-only Treatments & Medications tab is fed by `meds.py`.
- **Farrier / Clipping**: the original instruction, an optional completion note and a tick for each horse. Farrier never reaches Accounts.
- **Chiropractor / Physio**: structured categories in Chats with multi-horse input and "last seen", which counts only completed or imported visits. The portal shows findings and completion. Historical visits can be imported from CSV or Excel (Imports → Historical visits). Imports are idempotent and create no appointments or charges.
- **Transport**: racing trips plus driver-created non-racing trips (date, destination, horses, optional staff, actual miles, notes). Travel counts only for horses ticked as having gone.
- Every confirmation updates the same underlying activity, which then shows in Dailies, horse history and Accounts evidence. Unagreed charges are marked "rule to be agreed".

Full detail: `audit/DEVELOPMENT_REPORT_PHASE4_2026-12-22.md`.

## 13b. Verification status (22 Dec 2026)

The whole application was verified on 22 Dec 2026: live HRI, When I Work and race results (read-only), and every workflow run by separate users in an isolated browser environment. Results, measured delays, defects and decisions are in `audit/VERIFICATION_REPORT_2026-12-22.md`. To rerun the multi-user browser environment, use `python audit/audit_ui.py setup|start|stop|teardown` (fictional database only).


## 14. Feature status: intended vs actual

| Area | Intended (user requests) | Actual code |
|---|---|---|
| Structured categories → Dailies cards | Every category has a Dailies home | Done (§4) |
| Medication ticks, tubes, Continuers | Done as specified | Done |
| Vet / Farrier / Clipping / Transport portals with own logins | Done | Done. Ticks do not change plan state, and are not withdrawn when the source message is deleted |
| Accounts-by-day, Henry/admin/accounts only | Base built; prices later; "Approve to Yardman" later | Read-only calculated view; no approval, no persistence, no owner split; only Peptizole/Antepsin priced |
| Racing / Transport charge | Racecourse, mileage, staff, driver, for Henry to work out a charge | Shown; no formula; distances are manual |
| HRI declarations → Going Racing | Live declared horses per day and course | Done (live: 11:00 cron; preview: manual) |
| HRI results → ran / did not run | Done | Done (live 21:30; matching by name); never yet run by the schedule on live |
| Racecourse distances from Google Maps or HRI | Asked as a question | Not built; set manually |
| Staff from Sage | Later | Not built; When I Work + YardApp users |
| Intelligence layer | The user said on 2026-12-21: "we don't currently have super intelligence layer installed" | **It is installed and on** (§8) |
| Formal tasks | Removed from V1 | Disabled by flag; code still present (`tasks.py`) |
| Yardman integration | Future | Mock only |
| Historical replay and fictional route | Testing infrastructure | Active in preview only |
| Invoice inbox | Built earlier | Active; uses AI to parse [NOT TRACED] |
| Ask YardApp | Built earlier | Active; AI interprets the question only; answers from records |

## 15. Known bugs, gaps and limitations (found during this exercise; none fixed)

| # | Issue | Evidence |
|---|---|---|
| K1 | Deleting or withdrawing a chat message does **not** withdraw portal ticks (`vet_jobs`, `farrier_jobs`, `clipping_jobs`), driver ticks (`transport_trips`) or medication `administrations`. A ticked job stays in Accounts-by-day after its message is deleted | `audit/test_journeys.py::test_deleted_message_leaves_portal_charge` (xfail, strict) [VERIFIED] |
| K2 | Unique indexes (`administrations.med_key`, `messages(author_id,client_id)`, `charge_candidates.idempotency_key`…) are built in a background task after the server starts accepting requests, and failures are only logged. On a fresh or partly indexed database, duplicate-protection is absent for that window | Observed in the audit environment: two different people both recorded the same horse/day Peptizole tick; index build then failed with E11000. Fixed for the test environment only, by building indexes in `audit/fixtures.py` |
| K3 | Two Accounts views count medication differently: the older Accounts gets a MED potential charge per owner when an instruction is posted; Accounts-by-day charges per administration. Neither knows the other. Cancelling a course does not withdraw the MED potential charge | [VERIFIED] MED potential created at instruction; [CODE] cancel |
| K4 | Accounts-by-day has no owner attribution, no persistence and no approval | [VERIFIED] |
| K5 | A status sent later (Completed / Postponed / Cancelled / Stopped / Removed) does not update or close the earlier plan, course or bandage entry; it creates a separate record. A Completed vet entry is a second plan, not the outcome of the request | [CODE] `structured._record_form` |
| K6 | Structured messages cannot be edited; correction is delete-for-everyone (author within 2 days, or admin) and resend | [CODE] |
| K7 | A Farrier / Vet / Clipping item posted as "Completed" with no portal tick is not in Accounts-by-day | [CODE] |
| K8 | The Clipping portal also shows older `service_requests` with category clipping (from AI reading or seed data), which may duplicate structured clipping entries for the same horse | Observed in the audit run |
| K9 | Other Medication becomes a tick list only with a last day, status Instructed/Started/Given and a meds.manage sender; doses per day are guessed from free-text frequency | [VERIFIED] |
| K10 | The AI reader runs on every normal message in preview and production (cost and data exposure); the user believed it was not installed | §8 |
| K11 | `yard_staff` has `horses.read_all`, so barn scoping does not limit yard staff | `core.PERMS` |
| K12 | `admin` lacks `accounts.view` (cannot open Accounts & billing) but has Accounts-by-day | `core.PERMS` |
| K13 | Portal list and tick each recompute the whole Dailies for the day (`job_rows` → `dailies2`): slow on busy days | testing agent iteration 40 |
| K14 | HRI matching is by horse name; HRI sessions are exclusive (each sync logs out other users of the HRI account) | [CODE] |
| K15 | Racing weight's racecourse was previously parsed from the note text; it is now stored in `source.racecourse` (older records still rely on the note) | [CODE] |
| K16 | Several older isolated test files are stale: a hard-coded chat id, old payload formats, old Accounts section names | `audit/TEST_RESULTS.md` |
| K17 | The UI cannot be run outside Emergent without Clerk development keys; the audit environment is API-level | `audit/README.md` |
| K18 | Routes without a permission dependency (`/api/files/{aid}`, `/api/invoices/inbound`, `/api/cron/*`, `/api/preview-login`, `/api/push/public-key`, `/api/clerk/*`) rely on their own checks (signed URLs, bearer secret, environment); worth an audit | `audit/REFERENCE_GENERATED.md` |
| K19 | The `hri-results` and `hri-declarations` schedules have never been observed running on live; the first real declarations were expected after 23 Dec | PRD |
| K20 | A temperature entered with a Leaver is shown on two cards (Leavers and Temperatures) | [VERIFIED] |
