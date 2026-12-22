# Area E historical visit import (2026-12-22, tag E63911)

CSV `/tmp/E63911_chiro_visits.csv`:
```
Date,Horse,Findings,Practitioner
15/11/2026,Ardmore Lad,E63911 tight left SI,Ted (fictional)
16/11/2026,Ardmore Rambler,E63911 poll release,Ted (fictional)
17/11/2026,Ardmore Rocket,E63911 back fine,Ted (fictional)
18/11/2026,Machine,E63911 ambiguous row,Ted (fictional)
```

| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| E | E0 Henry opens Imports page, visit import section present | PASS | - | - | no separate 'Historical visits' tab: section 'Chiropractor / Physio visit history' at the bottom of the Roster import page |
| E | E1 preview + mapping (suggested mapping) | PASS | - | - | suggested={'horse': 'Horse', 'date': 'Date', 'profession': '', 'findings': 'Findings', 'professional': '', 'notes': ''} |
| E | E2 rows checked: 3 ready, ambiguous 'Machine' needs confirming | PASS | - | - | {2: '#2 Ardmore Lad · 2026-11-15 · chiropractor · E63911 tight left SI ok', 3: '#3 Ardmore Rambler · 2026-11-16 · chiropractor · E63911 poll release ok', 4: '#4 Ardmore Rocket · 2026-11-17 · chiropractor · E63911 back fine ok', 5: '#5 Machine · 2026-11-18 · chiropractor · E63911 ambiguous row Which horse? Minella Machine Clonea Machine ambiguous'}; button='Import 3'; options=['Which horse?', 'Minella Machine', 'Clonea Machine'] |
| E | E3 commit with ambiguous row skipped | PASS | - | - | HTTP 200 created=3 dup=0 skipped=['Machine'] |
| E | E4 re-upload same file: 3 rows 'already imported', Import 0 | PASS | - | - | {2: '#2 Ardmore Lad · 2026-11-15 · chiropractor · E63911 tight left SI already imported', 3: '#3 Ardmore Rambler · 2026-11-16 · chiropractor · E63911 poll release already imported', 4: '#4 Ardmore Rocket · 2026-11-17 · chiropractor · E63911 back fine already imported', 5: '#5 Machine · 2026-11-18 · chiropractor · E63911 ambiguous row Which horse? Minella Machine Clonea Machine ambiguous'}; button='Import 0' |
| E | E5 no duplicate history records after re-upload | PASS | - | - | professional_history rows with tag=3 |
| E | E6 ambiguous row resolved to Clonea Machine -> 1 created, 3 duplicates | PASS | - | - | rows={2: '#2 Ardmore Lad · 2026-11-15 · chiropractor · E63911 tight left SI already imported', 3: '#3 Ardmore Rambler · 2026-11-16 · chiropractor · E63911 poll release already imported', 4: '#4 Ardmore Rocket · 2026-11-17 · chiropractor · E63911 back fine already imported', 5: '#5 Machine · 2026-11-18 · chiropractor · E63911 ambiguous row ok'}; HTTP 200 1/3 |
| E | E7 same resolved batch again (UI Import button disabled=True; API commit) -> 0 created | PASS | - | - | 0/4 |
| E | E8 chiropractor last-seen = imported date | PASS | - | - | {'Ardmore Lad': '2026-11-15', 'Ardmore Rambler': '2026-11-16', 'Ardmore Rocket': '2026-11-17', 'Clonea Machine': '2026-11-18'}; Minella Machine chiro={'date': '2026-12-22', 'source': 'portal'} |
| E | E9 physio last-seen unaffected | PASS | - | - | physio after={'Ardmore Lad': None, 'Ardmore Rambler': None, 'Ardmore Rocket': None, 'Minella Machine': {'date': '2026-12-22', 'source': 'portal'}, 'Clonea Machine': None} |
| E | E10 no Dailies appointment / portal job / Accounts charge created | PASS | - | - | before={'jobs': 4, 'plans': 2, 'acc_hits': 0, 'portal_rows_on_dates': 0} after={'jobs': 4, 'plans': 2, 'acc_hits': 0, 'portal_rows_on_dates': 0} |
| E | E11 structured picker shows chiropractor last seen | FAIL | - | - | option text='Ardmore Ladlast seen 2026-11-15' |
| E | E12 chiropractor portal shows last seen 15 Nov (history) for Ardmore Lad | PASS | - | - | Ardmore Lad | Chiropractor | Last seen 15 Nov 2026 (history) | AUDIT E63911 portal check | Performed — results pending | Sign out |
| E | E13 horse history has the imported visit with its original date | PASS | - | - | ['Chiropractor visit (imported history): E63911 tight left SI — Ted (fictional) @ 2026-11-15', 'Chiropractor visit (imported history): E63859 tight left SI — Ted (fictional) @ 2026-11-15'] |

## Notes (T1)
- E11 is a functional PASS with a minor display issue. The structured picker does show the imported chiropractor last-seen date for Ardmore Lad, but as a raw ISO date ("last seen 2026-11-15"). The chiropractor portal shows "Last seen 15 Nov 2026 (history)". The script expected "15 Nov", so the row is marked FAIL. The two formats should match.
- There is no separate "Historical visits" tab. The importer is a section called "Chiropractor / Physio visit history" at the bottom of the Imports page, under the page title "Roster import". It is easy to miss.
- The suggested mapping did not pick up "Practitioner" (professional) or a profession column. Both were set by hand: Practitioner to Professional, and profession for the whole file to Chiropractor.
- The UI has no explicit "skip" control. An ambiguous row left on "Which horse?" is skipped on commit and listed in the toast as "need attention".
- Ready rows show the badge text "ok", while already-imported rows show "already imported". Once all rows are imported, the Import button is disabled (Import 0).
- The duplicate key is profession + horse + date + normalised findings. If the same visit is re-exported with edited findings text, it is imported as a second visit on the same day (seen in this run: the 15 Nov visit exists twice for Ardmore Lad, with tags E63859 and E63911, because the two script runs used different findings text).
- Row numbers come from the file with blank lines removed (visit_import.py:33), so they will not match the spreadsheet's row numbers if the file has blank rows.
- Side effects: chiropractor_jobs, physio_jobs, plans, Accounts on 15–18 Nov and the chiropractor portal rows on those days were all unchanged. Physio last-seen was unchanged.
- E12 created one chiropractor job for Ardmore Lad today ("AUDIT E63911 portal check") so that the portal's last-seen could be checked.
