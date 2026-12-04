# YardApp: Independent Audit Package
Prepared 4 December 2026 from the preview environment (git HEAD `35115a5`). No application code was changed to produce this package.

This package describes the application **as it is now**. It does not describe what the app is intended to become. Defects, partial work and mocked functionality are reported openly. Where something was not tested, the package says so.

## Contents
| Folder / file | What it covers (brief sections) |
|---|---|
| `01_source/` | Complete source: backend (FastAPI), frontend (React), scripts (replay, reset, migration), automated tests, `memory/PRD.md` and `memory/REPLAY_RUNBOOK.md`. `.env` files are replaced by `*.keys.txt`, which list key names only. |
| `02_architecture/` | `ARCHITECTURE.md` (stack, data flow, record linkage), `API_ENDPOINTS.md` (all 132 routes, generated from code), `DATABASE_COLLECTIONS.md` (all 49 collections, field names and indexes, generated from the database, no values), `FILE_TREE.txt` |
| `03_FEATURE_STATUS.md` | Every feature classified as: fully implemented & tested / implemented, not fully tested / partial / mocked / not implemented / disabled |
| `04_ai_intelligence/` | `AI_INTELLIGENCE.md` and `prompts/` (the exact system prompts, extracted from the running code) |
| `05_user_interface/` | Screenshots (mobile 390px and desktop 1440px) and `UI_AND_NAVIGATION.md` |
| `06_testing/` | `TESTING_REPORT.md` (latest full run, known bugs, replay method and results, incorrect AI interpretations, security and permissions); raw logs; all testing-agent reports (`iteration_1..6.json`); replay reports |
| `07_OUTSTANDING_WORK.md` | External integrations, technical limitations, architectural weaknesses, further development |

## Redactions and exclusions
- Excluded: all `.env` values (API keys, Clerk keys, VAPID private key, signing secrets, DB URL), `memory/test_credentials.md`, `node_modules`, build output and database contents.
- Redacted in copied files: the owner's email address is shown as `[owner-email-redacted]`, and the demo seed password as `[redacted]`.
- Included: database structure only (collection names, field names, indexes, document counts).
- Staff and horse names in the replay sample and the screenshots are **synthetic test names** written for the sample WhatsApp export. Some are real public racehorse-style names; none of it comes from a real yard export. No real WhatsApp export has been processed.

## The most important facts for a reviewer
1. **Not deployed.** The app has never been published to production. Everything here describes the preview environment.
2. **Login is disabled in preview by design.** Owner-requested preview auto-login means anyone who has the preview URL is treated as the owner (Trainer view). Production authentication (Clerk) exists in code but has never been exercised in a live deployment.
3. **Data in preview.** Earlier fictional demo data was deleted on 2026-12-04. Preview now holds one synthetic 11-message replay day (2 Dec 2026, "Work" group only) plus a few residual test records.
4. **Mocked:** Yardman (mock adapter only), mailbox ingestion (webhook exists, no provider), WhatsApp (offline text-export replay only, no live connection). Push notifications are switched off (`NOTIFICATIONS_OFF=on`).
5. **Disabled:** formal staff task management (`FEATURE_TASK_MANAGEMENT=off`). The code is retained.
6. **Latest full automated run (2026-12-04): 102 passed, 2 failed, 27 skipped.** The 2 failures are genuine open defects in historical-replay date handling (see `06_testing/TESTING_REPORT.md` §2).
7. **AI accuracy has only been measured on a synthetic sample.** That sample was written and labelled by the build agent, so it is not an independent measurement. Real-world accuracy is unknown.
