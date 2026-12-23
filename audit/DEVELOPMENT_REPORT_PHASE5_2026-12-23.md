# YardApp – Phase 5 consolidated completion report (2026-12-23)

Status: production-ready candidate in preview. NOT deployed. Paid AI still off. No prices or charging formulas added.

## Defects fixed
| Defect | Fix | Evidence |
|---|---|---|
| Nightly backup failing on live (no `mongodump`) | Backup and restore check now use pure Python (BSON + gzip). The restore check writes only to the throwaway `<db>_restorecheck` copy, and that copy is emptied collection by collection (no database drop). | audit/test_phase5.py backup test with no Mongo tools on PATH; manual backup + restore check passed (56 collections, no differences) |
| Offline queued work sent under another account | Queued messages and uploads carry their owner; the server refuses a queued item whose owner is not the signed-in user (`X-Queued-By`); the item stays for its owner | iteration_45 UI test (account switch while offline) |
| Revoked users still seeing cached screens | Revocation clears snapshots, caches, drafts and `ya_me` and shows "access revoked" | iteration_45 |
| Back-dated medication got today's time | `administered_on` (actual day) and `recorded_at` stored separately; no time is invented; a time after the dose day is refused | iteration_45, test_phase5 |
| Vet findings lost if the instruction is withdrawn at the same moment | A completed professional result is kept (`vet.findings_kept` event) and never overwritten | test_phase5 |
| Horse record incomplete / duplicated | Horse record uses Dailies terms (Treatments & Medication, Veterinary, Horse Monitoring, Exercise & Feeding, Horse Services, Racing / Transport). Professional work and journeys come from the same portal and trip records and show once. | iteration_45/46 |
| Intelligence windows skipped above the cap | The window stops at the cap and the next run continues from there | test_phase5 |
| HRI 05:15 sync off | The daily 05:15 Europe/Dublin horse and owner sync always runs when HRI access is authorised. The admin shows "Always on". | cron declared in .emergent/crons.yml; test_phase5 |

## Personnel management
- Filters: Everyone / Awaiting approval / Active / Revoked. Approve or set roles one at a time or in bulk, give several roles, add chat groups, revoke (history kept).
- Role permissions matrix (trainer or system admin can edit). Portal-only roles are locked to their own portal. System admin stays admin-only.
- Enforced on the server: no self-escalation, nobody can change their own access, at least one admin is always kept, bulk chat groups must be existing group chats, input validated.

## Tests (final, after the last change)
- Isolated audit suite (fresh fictional DB): **120 passed**, 1 warning
- backend/tests/test_iter45_personnel_security.py + test_iter46_retest.py: **30 passed**
- Testing agent iteration_45 (full) and iteration_46 (retest): all action items resolved; frontend 100% on retest

## Still needs action outside the code
- Deploy this candidate, then confirm the next 03:15 backup and its restore check succeed on live.
- Optional hardening: clear `PREVIEW_AUTO_LOGIN_EMAIL` in the live secure settings (not active with the live sign-in key).
- When I Work: 1 of 59 staff linked to an app account. People must register and be approved before they can be linked.
- Prices, ownership shares and Yardman allocations still have to be agreed with Henry.
- Saving to a new GitHub branch uses "Save to GitHub" in the chat input.
