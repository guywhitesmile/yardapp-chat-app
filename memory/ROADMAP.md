# YardApp — ROADMAP (prioritised backlog; updated 2026-12-23)

## P0 (before a controlled pilot)
- Owner: Save to GitHub on branch 23rd-dec; re-run the independent CI suites (incl. 66 mobile, 15 supplier, 24 admin Playwright) on that commit; then publish.
- After publishing, confirm with production evidence: 03:15 backup (+ restore check), 05:15 HRI, 05:30 WIW, 16:00 reminders, 16:30/21:30 AI, 17:30 summary.
- Physical iPhone/Android: push receipt, offline reopen, keyboard and sheets.
- Decide whether yard staff (who hold meds.confirm) should receive medication reminders.

## P1
- Dailies endpoint speed under 100–200-user bursts (p95 2.3–4.6 s on the test container).
- On-device before/after timings (first launch, cached open, chat open, search).
- Notifications for material amendments re-sent through chat forms; transport request notifications.
- When I Work shift access for roster-aware reminders (only the directory is read today).
- Three-year horse-history volume test.

## P2
- Calendar-style date picker in the reschedule dialog; AI daily summary; per-barn feature flags.
