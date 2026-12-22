# YardApp phase 4: professional portals, historical visits, custom transport (2026-12-22)

Built on reference commit `7e1b5b16cb06e1d2a3cb67250a6b90ec2d951a06` and the accepted gap analysis (`audit/GAP_ANALYSIS_2026-12-22.md`).
Not deployed. Paid AI is still off. Live HRI was not contacted. Production data was not changed. All tests ran against separate fictional databases (`yardapp_audit` and `*_isolated`), which were torn down afterwards.

## What was built
| Area | Behaviour | Main files |
|---|---|---|
| Vet portal | Each procedure shows as its own row, with the original instruction. Stomach Scope, Bloods, X-ray and Tracheal Wash need a result before they can be marked done, and the backend enforces this (422 if no result is given). More categories can be added to the results-required list. "Performed — results pending" is saved as its own state with optional notes. It never counts as done. Entering a result later completes the same activity. A result entered from the structured Vet Board in Chats updates the same activity, so it is never duplicated. | `backend/portals.py`, `backend/ledger.py`, `frontend/src/pages/Portal.jsx` |
| Visiting vet treatments | The visiting vet gets a read-only Treatments & Medications tab. It reads directly from `meds.py` (Starters / Continuers / Finishers). It has no confirm, amend or prescribe controls, and the backend gives the role no meds write permission. | `portals.py` (`/portal/vet/meds`), `Portal.jsx` |
| Farrier / Clipping | Each horse is ticked on its own. An optional completion note sits beside the original instruction. Farrier is never in Accounts. Clipping appears as evidence only. | `portals.py`, `Portal.jsx`, `DailyCategory.jsx` |
| Chiropractor / Physio | New portal-only roles (`chiropractor`, `physio`) with their own structured categories in Chats. Several horses can go in one message. The horse picker shows "last seen" for each horse. This date comes only from completed visits and imported history; requested and cancelled visits are ignored, and the two roles are kept separate. Each portal shows the day's work, findings and completion. Whether a result is required can be configured. Each portal user sees only their own portal: no chats, no Accounts and no other professions' records. | `core.py`, `structured_forms.py`, `structured.py`, `portals.py`, `StructuredInput.jsx`, `Portal.jsx` |
| Historical visit import | Imports page → Historical visits. Accepts CSV or Excel files. You preview the file, map its columns and confirm any ambiguous horse matches. Each import keeps the original dates and its provenance, and it is idempotent, so re-importing the same file adds nothing. It creates no appointments, no Dailies rows and no charges. | `backend/visit_import.py`, `frontend/src/components/VisitImport.jsx`, `Imports.jsx` |
| Custom transport | Inside the Transport portal, the driver can add a non-racing trip with a date, destination, horses, optional staff, actual total miles and notes. Travel is confirmed only by ticking each horse that went. A trip cannot be completed with no horses ticked, or before its date. The trip uses the same `transport_trips` and effects-pending recovery as racing trips. Racing trips keep the standard racecourse distance beside the miles the driver records. | `portals.py`, `Portal.jsx` |
| Legacy Travel & movements | Removed from the You tab and the router. The `/api/trips` endpoints and their stored records are untouched, so history is kept and nothing was deleted. | `You.jsx`, `App.js` |
| Dailies / Accounts | Dailies show results, results pending, notes, who confirmed and mileage. They now include Chiropractor and Physio cards. Accounts-by-day adds Chiropractor and Physio evidence sections marked "rule to be agreed". No prices were invented. | `ledger.py`, `DailyCategory.jsx`, `AccountsDay.jsx` |
| Intelligence | Ordinary-chat reconciliation now covers chiropractor, physio and custom-trip records. The checkpoint re-reads older messages that were edited or arrived late. Confidentiality exclusions and the spend reservation are unchanged. The paid provider is still disabled. | `intelligence.py`, `intelligence_context.py` |
| Medication concurrency | A course amendment and a dose confirmation for the same course are ordered by a guarded update. A dose can never be recorded against dates that an amendment has just removed. | `meds.py` |

## Verification
- `audit/test_phase4.py`: 14 new end-to-end journeys. The full audit suite gave **109 passed** (`audit/RESULTS_audit_suite.txt`).
- Older isolated suites all pass (`audit/RESULTS_older_suites.txt`): reliability 13, portals/accounts 11, HRI declarations 12, antibiotics/leavers/tubes 7, meds/dailies 12.
- Expectations changed on purpose, because the agreed rules changed: older vet-tick tests now supply a result for Bloods, Stomach Scope and X-ray. The Accounts section list now includes chiropractor and physio.
- Frontend test pass: `test_reports/iteration_43.json`, all 9 flows passing.
  - It found an Accounts-by-day crash: icons were missing for the new sections. Fixed.
  - Fixed after the pass: notes on a results-pending row now show; the custom trip has a date field; completing a trip dated in the future is blocked.
- Known minor issues, not fixed:
  - Text typed into a portal row while the cached screen is being swapped for live data can be lost.
  - Switching preview "View as" roles can produce a harmless 403 from a stale fetch.

## Still waiting on business decisions
Vet, clipping, chiropractor, physio and other product prices; transport pricing and formulas; ownership percentages and allocations. Accounts shows evidence only for these.
