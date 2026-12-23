# YardApp — PRD, architecture and standing rules
Last updated: 2026-12-23 (final corrections). Dated history: memory/CHANGELOG.md. Backlog: memory/ROADMAP.md.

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
- Inactive (departed/archived/merged) horses get no new work; history stays.
- Soft deletion only; never drop production data. Credentials never in source, reports, screenshots or logs.

## MOCKED / not live
- Yardman: MOCK adapter only. Email mailbox: webhook only, no provider connector. Real-device push untested. MFA not enabled.

## Runbook
- Isolated tests: `python audit/audit_env.py setup && python audit/audit_env.py start && python audit/audit_env.py test` (local `yardapp_audit` DB only).
- Real-model AI check on fictional data: `audit/intel_eval.py` (isolated DB; costs about $0.06).
- Preview and production are separate; production checks go through the deployer.
