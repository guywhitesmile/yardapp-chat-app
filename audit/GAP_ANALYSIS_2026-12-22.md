# YardApp gap analysis: the complete operational model (2026-12-22)

**Basis:** code at commit `7e1b5b16cb06e1d2a3cb67250a6b90ec2d951a06` on `dev/hardening-2026-12-21`. **Method:** code inspection of every portal, structured form, permission, Dailies connection, horse-record connection and Accounts connection, cross-checked against the deterministic isolated-database suites that already pass (`audit/RESULTS_audit_suite.txt`, 95 tests; `audit/RESULTS_older_suites.txt`, 55 tests). No application code was changed, nothing was deployed, no paid AI was used and no live yard data was read.

**Key:** ✅ implemented · 🟡 partially implemented · ❌ missing

## Summary
| # | Requirement | Status | Minimum work |
|---|---|---|---|
| 1 | Chats-first, enter once, one underlying activity | ✅ for Vet / Farrier / Clipping / Racing / medication; 🟡 overall (gaps are the missing portals below) | none for the existing flows |
| 2a | Vet Portal: today's work, tick completion, flows to Dailies / horse / Accounts | ✅ | — |
| 2b | Vet Portal: results entered by the vet per activity; backend-enforced mandatory results | ❌ | results field and rule on the existing vet tick |
| 2c | Vet Portal: read-only Treatments & Medications | ❌ for the external vet (`visiting_vet`); ✅ for the internal `vet` role through the main Dailies | read-only medication view inside the portal |
| 3 | Farrier Portal | ✅; optional notes 🟡 (missing) | an optional note on the tick |
| 4 | Clipping Portal | ✅ | — |
| 5a | Racing transport (HRI, Going Racing, weights, horse/staff ticks, results) | ✅ | — |
| 5b | Driver records mileage | 🟡: the distance is set per racecourse by Accounts, not by the driver | needs a decision (Q4) |
| 5c | Custom non-racing journeys in the driver portal | ❌ (an older, separate "Travel & movements" page exists but is not connected) | add custom trips to the existing lorry-portal trip model |
| 6 | Chiropractor: structured form, portal, Dailies, last-seen date, findings, history import | ❌ (older free-text chiropractor service requests exist only) | a new structured form plus the shared professional-portal pattern, last-seen date, import |
| 7 | Physio | ❌ | the same shared pattern as chiropractor |
| 8 | Dailies as the central consistent record | ✅ for existing flows (single activity, interrupted-write recovery) | extend to the new portals |
| 9 | Accounts-by-day rules | ✅ | add Chiropractor / Physio / custom-trip evidence rows (rule to agree) |
| 10 | Intelligence safeguard | ✅ (secondary, suggestion-only, confidential exclusion, spending ledger, off) | add chiropractor / physio as categories |

## 1. Fundamental architecture
**Status:** ✅ for every flow that exists today.

**Data flow:** structured entry in Chats (`backend/structured.py`, forms in `structured_forms.py`), then the specialist record (`plans` or `treatment_instructions`), then `ledger.sync()` makes **one operation**, and that operation feeds every view:
- Dailies (`ledger.dailies2`, `frontend/src/pages/Dailies.jsx`);
- the portals (`portals.job_rows` reads Dailies itself);
- the horse record (`events` plus `operations`, shown in `pages/HorseDetail.jsx`);
- Accounts-by-day (`portals.accounts_day`, which reads portal ticks, actual administrations and lorry ticks).

A portal tick moves the *same* plan to `reported_completed` and writes one horse-history event. Interrupted ticks are repaired.

**Tested:** `test_portal_journey` (×4), the phase 3 recovery tests, and the medication journeys.

**Discrepancy:** none for the existing flows. The new professions (chiropractor, physio, custom transport) are not yet part of the model.

## 2. Vet Portal
**Screens:** `/portal/vet` (`Portal.jsx` `JobsPortal kind="vet"`). **Backend:** `portals.py` `_day_view` / `_tick`. **Roles:** `visiting_vet` (portal-only login), `vet`, `trainer`, `admin`.

**Today's work:**
- ✅ Every Vet Board and Stomach Scope instruction from Chats appears on its date.
- ✅ Each structured entry is one horse and one procedure, because the procedure is a single choice, so each appears as its own row.
- 🟡 The vet sees the horse and the procedure title, including any "details" text. The instruction's **note is not shown in the portal**.
- ✅ The vet can see earlier confirmations (who ticked it and when), and can change the date to see other days.

**Results:** ❌ The portal has only a completion tick. There is no results or findings field, and no backend rule that results must be entered before completion. Today results can only be entered by staff **in Chats**:
- Stomach Scope has "Record result" with Clear / No ulcers / Ulcers reported / Other findings / Result pending. This links to the open request and marks it completed.
- Vet Board has an optional free-text "Findings or treatment details".

**Which procedure types support results today:**

| Procedure | Result support today | Needs a decision |
|---|---|---|
| Stomach scope | structured result choices (in Chats only) | mandatory? (proposed yes) |
| Bloods, X-ray, Tracheal wash | free text only (in Chats) | mandatory? |
| Vaccination, Injection, Sedation, Duphalyte, Antibiotics | free text only | probably a tick only |
| Other | free text | — |

**On completion:** ✅ Henry's Dailies and authorised staff Dailies show it as done (`portal_done`), the horse history gets a `vet.done` event, and Accounts gets a "Veterinary" evidence row (rule to be agreed, no price). ❌ Results are not shown beside the completed activity, because no portal results exist yet.

**Treatments & Medications:**
- ❌ The external `visiting_vet` login is limited to `/api/portal/*` (`core.PORTAL_PATHS`), so it cannot read `/api/meds/day`.
- ✅ The internal `vet` role already sees Starters / Continuers / Finishers for Peptizole, Antepsin, antibiotics and other medication in Dailies, reading the existing courses. It also holds `meds.manage` (issue, amend, cancel).

**Minimum work:**
1. Add an optional `result` (structured choices where defined, plus free text) to the vet tick on the same tick record. Copy it onto the same plan and its operation, and into the horse event. Enforce the mandatory list in the backend (422 without a result) and in the portal.
2. Show the result beside the completed row in Dailies and the horse record.
3. Add a read-only "Treatments & Medications" tab to the Vet Portal that calls the existing `meds_day` builder through a portal route. It gives view-only access with no confirm, amend or cancel. Confirming a dose stays `meds.confirm`, and changing a course stays `meds.manage`.
4. Show the instruction note in portal rows.

**Tested:** the tick journey ✅; results ❌ (not built).

## 3. Farrier Portal
✅ Structured Farrier entries appear in `/portal/farrier` and in Dailies (Services › Farriery). Each row is one horse. Completion is a single tick and updates Dailies and horse history (`farrier.done`). Farrier work never reaches Accounts; this is tested (`test_portal_journey[farrier]`, phase 2).

🟡 There is no optional notes field on completion. **Minimum:** an optional note on the same tick, stored with the tick, the horse event and the plan history, and shown in Dailies.

## 4. Clipping Portal
✅ Structured Clipping entries (clip type, sedation, date) appear in `/portal/clipping` and Dailies. Each row is one horse with a one-tap completion. The following are all kept: the original instruction (plan history plus source message), the clip type (in the title), the date, and who ticked and when. Completion flows into Dailies, horse history (`clipping.done`) and the Accounts "Clipping" section as evidence ("rule to be agreed", no price). Tested: `test_portal_journey[clipping]` and the phase 3 recovery tests. **No work needed** beyond the optional note shared with Farrier.

## 5. Racing and Transport Portal
✅ The following are kept and tested:
- HRI declarations limit Going Racing to declared horses;
- the driver ticks the horses and staff who travelled;
- racing weights go into the horse's weights;
- weight or staff ticks alone never confirm travel;
- an all-withdrawn trip is cancelled;
- separate lorries to the same course are supported;
- HRI results show Ran / Did not run;
- horse travel now reaches the horse history (`transport.travelled`);
- Accounts lists trips only where a horse's travel was confirmed.

🟡 **Mileage:** the one-way distance per racecourse is set in Accounts and snapshotted onto the trip. The driver cannot record actual miles (see Q4).

❌ **Custom non-racing journeys** (for example to Fethard Veterinary Hospital):
- The lorry portal's trips are built only from Going Racing entries (`portals.trips()`).
- An older, separate page `/travel` ("Travel & movements", `ops.py` `/api/trips`, permission `travel.manage` for trainer and racing office) records trips with horses, staff and departure / arrival / return. **But** drivers cannot use it (portal-only login), and it does not feed Dailies2, Accounts or the lorry portal.

**Minimum work:** let the driver create a custom trip *in the existing lorry-portal trip model* (`transport_trips` with `kind: "custom"`): date, destination, horses chosen from the register, optional staff, driver, mileage, notes. The same horse/staff "went" ticks confirm actual travel. It then appears automatically in the existing Racing / Transport Dailies card and the Accounts section ("rule to be agreed"), with horse history through the existing idempotent travel event. Decide separately whether `/travel` stays (Q5). There is no new accounting and no formula.

## 6. Chiropractor Portal: ❌ missing
**What exists:**
- `service_requests` with `service: "chiropractor"` (older free-text Services page, `ops.py`, `pages/Services.jsx`);
- a Dailies category `chiropractor` inside Services (`ledger.SERVICE_CAT`);
- chat-group hints for the old per-message AI.

**What does not exist:** a structured form, a portal role or portal, findings, a last-seen date, an Accounts section, or history import.

**Minimum work** (reusing the Vet/Farrier/Clipping portal code, not a new system):
1. Add a `chiropractor` structured form (one or more horses, intended date, optional instructions, status Requested / Completed / Cancelled / Postponed). It creates plans with `category: "chiropractor"` through the existing `structured._record`.
2. Add a `chiropractor` portal role, permission and `/portal/chiropractor` as a new entry in the shared `JOBS` table, with findings per horse on the tick (the same mechanism as vet results) and completion.
3. Add a Chiropractor section in Dailies (the existing services category), horse history (`chiropractor.done`) and an Accounts evidence row ("rule to be agreed").
4. **Last seen:** take it from the latest `chiropractor_jobs` tick with `done: true` or an imported historical visit, never from a request. Show it beside each horse in the form, or "No verified visit on record".
5. **Historical import:** a dry-run then commit import (the same pattern as the roster import, `horses.py` `/imports/roster`) from CSV or XLSX: horse, date, notes, provenance. It matches horses using the stable-id resolution (ambiguous names are held for review) and writes `chiropractor_history` records marked `imported`. It creates no plan, portal row or Accounts entry.

## 7. Physio Portal: ❌ missing
Nothing exists beyond mentions in the AI prompt. **Minimum:** exactly the same as chiropractor, as a second entry in the same shared tables (form, role, portal, Dailies category, history, Accounts evidence). There is no separate code path. Last-seen and import are optional unless you want them (Q3).

## 8. Dailies
✅ For Vet, Farrier, Clipping, Racing / Transport and medication:
- A completion updates the existing activity; it is not a duplicate.
- A completed job is no longer outstanding: the plan moves to `reported_completed` and the portal and Dailies both show it done.
- Cancellations drop requests that were never ticked, and work already ticked stays, marked for review.
- Rescheduling (medication amend), corrections (an un-tick or an administration correction) and interrupted submissions are consistent and tested (phase 2 and phase 3 suites).

Henry sees everything. Other roles see what their existing permissions allow (barn scope through `allowed_horse_ids`, portal roles limited to their portal). **Gap:** only the new professions and custom trips above.

## 9. Accounts
✅ Accounts-by-day is the only Accounts system:
- Peptizole and Antepsin are charged per confirmed tube.
- Farrier work never appears.
- Temperatures, weights, trot-ups and feeding never appear.
- Racing appears only from confirmed horse travel.
- Vet work, clipping, antibiotics and other medication appear as "rule to be agreed" with no amount.
- An instruction alone creates nothing.
- Ownership is dated, with unresolved shares shown as unresolved.

All of this is tested. **Gap:** add evidence rows for Chiropractor, Physio and custom trips once they exist ("rule to be agreed").

## 10. Intelligence
✅ It remains a secondary, suggestion-only safeguard:
- It compares the specific product or procedure, status and date.
- Confidential chats are excluded before any request is built, with a final check on the finished request.
- Spending uses atomic reserve / settle.
- It cannot confirm work, travel or administration.
- It is off and has no paid key.

**Minor gap:** add `chiropractor` and `physio` categories so their gaps are compared like-for-like and not as "other".

## Prioritised implementation plan
| Priority | Work | Reuses | Test |
|---|---|---|---|
| P0 | Vet results on the tick, backend-enforced mandatory list, shown in Dailies and the horse record | `portals._tick`, `_tick_effects` | isolated journey: no result means 422; result flows everywhere once |
| P0 | Read-only Treatments & Medications tab in the Vet Portal | `meds.meds_day` | the visiting vet can view but gets 403 on confirm, amend and cancel |
| P1 | Shared professional-service portal entries for Chiropractor and Physio (form, role, portal, findings, Dailies, history, Accounts evidence) | `JOBS` table, structured forms, `_tick` | the same parametrised journey as `test_portal_journey` |
| P1 | Chiropractor last-seen date (completed visits plus imported history only) | ticks plus the new history | a request does not change last-seen; a completion does |
| P1 | Historical chiropractor import (dry run, commit, provenance, no appointments or charges) | roster-import pattern | ambiguous horse held; nothing in portal or Accounts |
| P1 | Custom non-racing trips in the lorry portal flowing to Dailies, horse history and Accounts | `transport_trips`, `_travel_effects` | a staff-only or weight-only custom trip never counts; a confirmed horse does |
| P2 | Optional notes on Farrier and Clipping ticks; instruction notes shown in portal rows | `_tick` | — |
| P2 | Intelligence categories for chiropractor and physio | `intelligence.py` | comparison regression |

## Business decisions needed
1. **Vet results:** which procedures must have a result before the vet can complete them? Proposed: Stomach scope, Bloods, X-ray and Tracheal wash mandatory; Vaccination, Injection, Sedation, Duphalyte and Antibiotics a tick with optional notes.
2. **Who uses the Chiropractor and Physio portals:** the external practitioners with their own restricted logins (like the visiting vet), or yard staff on their behalf?
3. **Physio:** should it also have the "last seen" date and a historical import, or only chiropractor?
4. **Mileage:** on racing trips, should the driver's recorded miles replace the configured racecourse distance, or be kept alongside it as evidence? (Custom trips would use the driver's figure.)
5. **The older "Travel & movements" page (`/travel`):** retire it once custom trips exist in the lorry portal, or keep it for planning permanent moves?
6. **Chiropractor history file:** please share the spreadsheet or printout so the import can match its columns.
