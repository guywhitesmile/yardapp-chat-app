# Professional portal design and usability review — 2026-12-26

Fictional isolated `yardapp_audit` data only: a seeded busy day. Not published. Your choices: the Vet Board is grouped **by procedure type**, completed work is **inline and greyed**, medication cards **start closed with counts**, and everything is reviewed **in one pass**.

Screenshots: `design-review-2026-12-26/before/` and `design-review-2026-12-26/after/`. Each portal is captured at 360, 390, 430 and 820 px; 390 px is full page; `*-expanded-390.png` shows an opened card. The script is `evidence_portal_design.py before|after`.

Busy-day data:
- 70 horses, including long names;
- 25 vet procedures in 8 types, including one horse with two procedures, long clinical notes and results pending;
- 25 farrier jobs in 4 types and 22 clipping jobs in 4 clip types;
- 8 chiropractor and 8 physio visits;
- Peptizole 24, Antepsin 18 and Doxivet 7 horses across Starters, Continuers and Finishers;
- 3 custom journeys, two of them to the same destination;
- mixed to do, done and results-pending states.

## Findings and changes, by portal

### Vet Portal — Treatments & Medication
- **Before:** every medication was fully expanded with three rows, and horses were only visible after drilling into each group.
- **After:** each medication is one closed card showing its name, total horses and Starters / Continuers / Finishers counts as pills, with a chevron. Opening it lists every horse under Starters, Continuers and Finishers, with day of course, dates and status. The group header still opens the full list.
- Peptizole, Antepsin and antibiotics keep their distinct colours. The tab stays read-only, and the open state survives the 10–15 s background refresh.

### Vet Portal — Vet Board (by procedure type)
- **Before:**
  - cards with outstanding work started open, so a busy day was a very long scroll;
  - "TO DO / RESULTS AWAITED / DONE" sub-headers were repeated in every card;
  - the procedure name was repeated on every row.
- **After:**
  - with several procedure cards, all start closed, showing name, count and "4 to do · 1 results awaited · 2 done";
  - inside a card, results-pending work comes first, then to do, then done and moved/cancelled work greyed in the same list;
  - the row no longer repeats the card's procedure name;
  - instructions sit in a separated quoted block, and the Result / Findings / Notes labels are bold.
- The required-result rule, the "Performed — results pending" action (now a compact amber button), the tick and the outcome menu are unchanged.

### Farrier Portal
- **Before:** one "Farrier work" card holding every horse (26 rows), each with a large notes box.
- **After:** one card per type of work (Front shoes, Full set, Trim, Remove shoes …) with counts. Rows keep a one-tap tick, show instructions in a separated block, and done work is greyed in place. No charging change.

### Clipping Portal
- **Before:** "Clipping — full clip" and "Full clip" appeared as two separate cards, and each row repeated the clip type.
- **After:** the two are merged into one card per clip type, and rows show the horse and any instructions only.

### Chiropractor and Physio Portals
- **Before:** every row repeated "Chiropractor" / "Physio".
- **After:** the generic title is hidden, so each row reads horse → instructions → last seen → findings and notes. A lone card starts open. Done visits are greyed in place with their findings readable.

### Driver Portal
- The approved collapsible cards are kept, and the "Assigned to you" badge is now much smaller.
- On closed cards, the redundant "· custom trip" title suffix is dropped because the summary line already says "Custom trip". The closed title is slightly smaller (20 px), so long destinations wrap less.
- Journeys to the same destination now show their first horses ("Coral Sunset, Native Speaker") on the closed header, so they can be told apart.
- Race information shows only verified off-times, from the earlier HRI correction.

## Consistency
All portal cards use the same DropCard header (colour band, title, counts line, total, chevron) as Henry's Dailies. Rows across all five job portals use one style: name, then the work required, then instructions, then status, then inputs.

## Speed
- Opening or closing a card makes no network request.
- Cards stay mounted while closed, so open state, drafts and scroll position survive saves and background refreshes. No new loading or animation was added.

## Regression (fictional data, fresh database per suite)
| Suite | Result |
|---|---|
| Independent live views (instructor, Dailies ×2, each professional portal, horse history, Accounts; vet, farrier, clipping, chiropractor, physio) | 15 / 15 |
| Independent meds current (ticks, live vet view, amend/cancel, clash, Accounts) | all PASS |
| Driver Portal evidence (cards, badges, non-driver, staff edits) | 27 / 27 |
| Transport workflow | 22 / 22 |
| Accounts redesign | 36 / 36 |
| Race times (live HRI times mirrored, 360/390/430) | 22 / 22 |
| `vet_live_update_browser.py` | vet live-update part passes. Its final Accounts check fails: it looks for the owner name in the closed Accounts rows, which now only show it in the detail sheet (from the earlier approved Accounts redesign, not this pass). |

The test scripts were updated only to open a closed card before using it: `reveal()` in `independent_browser.py`, used by `independent_live_views.py`. `vet_live_update_browser.py` and `evidence_portals_owners.py` now open the Peptizole card first. Your independent copies of these scripts need the same one-line change where they tick a row in a portal with several cards.

## Source files changed
- `frontend/src/pages/Portal.jsx`: JobRow layout, grouping, inline greyed completed work, closed-by-default cards.
- `frontend/src/components/MedChecklist.jsx`: VetMedCard, used for the visiting vet only. Henry's Dailies Treatments is unchanged.
- `frontend/src/pages/DailyCategory.jsx`: optional `keep` prop on DropCard. The default behaviour is unchanged.
- `frontend/src/components/JourneyEditor.jsx`: smaller badge, closed-header refinements.

No backend, data, permission, charging, notification, HRI or offline logic was changed.

## Remaining concerns
- The notes box is still always shown under each outstanding row, because the independent browser tests type into it directly. Hiding it behind "+ Note" would shorten farrier and clipping lists further.
- "Other veterinary work" collects free-text requests. Its rows show the full instruction as the title, which can be long.
- Tablet and desktop (820 px) reuse the same centred 560 px column.
