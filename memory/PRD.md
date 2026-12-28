# YardApp — PRD, architecture and standing rules
Last updated: 2026-12-25 (transport amendment workflow). Dated history: memory/CHANGELOG.md. Backlog: memory/ROADMAP.md.

## Original problem statement
"YardApp — full build specification for Emergent, Version 2.0 | 2 December 2026 | Henry de Bromhead Racing" — a complete, integrated, mobile-first operational platform for a professional Irish racing yard of about 200 horses, replacing operational WhatsApp administration. Chats is the default landing screen (white iOS reference: seven exact groups, Ask YardApp or Search, chips, Archived, floating nav Chats/Tasks/Dailies/Horses/You). Feed with intelligent AI capture → human-confirmed records; intelligent tasks and reminders; horse register and history; Dailies with expandable Accounts; treatments, monitoring, vet, feed and exercise; clipping, farrier and chiropractor; racing; travel; staff, health and safety; accounts and billing; invoice inbox; mandatory duplicate prevention; Yardman adapter and migration; data architecture; roles, security and privacy; offline and reliability; acceptance tests 1–14. (The full specification text is held in the conversation and is authoritative.)

Later requests (in the owner's words, abbreviated): "Activate and Extend the YardApp Super Intelligence Layer" — a supervised, contextual reconciliation of ordinary chats, attachments and voice notes against the structured records, surfaced in each day's Dailies Requires Attention, never making operational decisions itself. Approved choices: "Yes, on the live app"; "My own Anthropic key"; "$5 a day, $50 a month"; "16:30 before reminders, 21:30 final".

User choices (original build): Chats screen from the uploaded reference; email + password login (Emergent-managed Clerk); Whisper voice transcription with an editable transcript; first admin guydebrom@gmail.com.

## Architecture
- FastAPI + React PWA + MongoDB (MONGO_URL / DB_NAME). All routes under /api. Unique indexes give idempotency; `version` fields give optimistic concurrency; durable job worker; audit collection.
- Structured chat input is authoritative. Dailies, professional portals, horse records and Accounts read the same activity records (`structured.py`, `activities.py`, `ledger.py`, `meds.py`, `portals.py`, `horses.py`).
- Supervised AI review: `intelligence.py`, `intelligence_context.py`, `intelligence_budget.py`. Anthropic `claude-sonnet-5-6`; confidential/restricted chats removed before the request is built; output validated against evidence; findings only, never actions. Scheduled by `.emergent/crons.yml` (16:30, 21:30 Dublin) and checked by the reliability monitor.
- Work lifecycle: `outcomes.py` (reschedule / cancel / not done / reopen on the same activity, per horse). Notifications, reminders (16:00), Henry summary (17:30) and the date-only Requires Attention: `notify_ops.py`. Quiet hours 21:00–06:30.
- Times stored UTC, shown Europe/Dublin. Money is EUR Decimal strings.

## Roles
admin, trainer, accounts, barn_manager, racing_office, vet, hs_manager, yard_staff, portal professionals (visiting_vet, farrier, clipper, driver, chiropractor, physio), pending. Permissions enforced on the server (`core.PERMS`), multiple roles supported.

## Standing business rules
- Accounts-by-day is the only Accounts system. Farrier work is never owner-chargeable. Peptizole €18 per confirmed tube, Antepsin €6.25 per confirmed tube. Temperatures, weights, feeding and trot-ups are non-chargeable.
- No invented prices, transport formula, ownership shares, historical allocations or Yardman mappings. Historical imports create neither appointments nor charges.
- Completions bind to the exact source activity; never guess between similar open work. Result-required vet work stays Results Pending.
- Transport (2026-12-25): the office (trainer, admin, racing_office) plans; the driver records and confirms; Accounts shows confirmed travel only. One journey record per trip ID (no numbered lorries; never merged by destination/date/driver). Racing journeys need "Trip completed" from 2026-12-25 (earlier ones count on ticks). Only the assigned/recording driver edits a journey before completion; after completion only the office corrects it (logged as corrections, original confirmation kept). Office: reassign, cancel (reason), reinstate, reschedule (custom only). Going Racing message never edited. Journey IDs are permanent (transport_slots + horse pins); every Driver Portal change carries an operation ID applied exactly once; completion requires every horse and person marked Travelled or Didn't go; lorry-move endpoint retired (410). Undeclared extra horses on racing journeys: out of scope for now.
- Inactive (departed/archived/merged) horses get no new work; history stays.
- Soft deletion only; never drop production data. Credentials never in source, reports, screenshots or logs.

## MOCKED / not live
- Yardman: MOCK adapter only. Email mailbox: webhook only, no provider connector. Real-device push untested. MFA not enabled.

## Runbook
- Isolated tests: `python audit/audit_env.py setup && python audit/audit_env.py start && python audit/audit_env.py test` (local `yardapp_audit` DB only).
- One rendered suite in a fresh isolated DB: `audit/run_fresh.sh <script.py>`; several: `audit/run_batch.sh a.py b.py ...` (one line per suite with its exit status; every audit suite exits 1 if any check fails).

- Real-model AI check on fictional data: `audit/intel_eval.py` (isolated DB; costs about $0.06).
- Preview and production are separate; production checks go through the deployer.
