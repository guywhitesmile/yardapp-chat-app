# Area A medication (2026-12-22); horses Glencairn Harbour, Glencairn Legend, Glencairn Whisper

| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| A | A1 Henry sends Peptizole 2026-12-22..2026-12-22 for Glencairn Harbour via structured UI | PASS | - | - | HTTP 200 |
| A | A1 Henry sends Antepsin 2026-12-21..2026-12-25 for Glencairn Legend via structured UI | PASS | - | - | HTTP 200 |
| A | A1 Henry sends Doxivet 2026-12-19..2026-12-22 for Glencairn Whisper via structured UI | PASS | - | - | HTTP 200 |
| A | A2 single-day Peptizole -> Starters, single_day flag | PASS | - | - | [('peptizole_starters', True)] |
| A | A2 Antepsin (started yesterday) -> Continuers | PASS | - | - | ['antepsin_continuing'] |
| A | A2 Doxivet (ends today) -> Finishers | PASS | - | - | ['doxivet_finishers'] |
| A | A3 single-day course = exactly one requirement | PASS | - | - | rows tomorrow=0; ins dates ('2026-12-22', '2026-12-22') |
| A | A4 row visible before tick (Henry / staff_a / vet read-only) | PASS | - | - | henry='Due today•Giving 1 tube' staff='Due today•Giving 1 tube' vet has horse=True |
| A | A5 barn_a ticks (2 tubes) -> Henry + staff_a Dailies update w/o refresh | PASS | 3.6 | 6.9 | HTTP 200 tubes=2; henry now 'Given 2 tubes · Siobhán Byrne 17:41'; staff_a tick enabled before=True |
| A | A5b vet open read-only Treatments tab updates | PASS | - | - | vet latency 12.4s; 'PEPTIZOLE STARTERS · 1
Glencairn Harbour Peptizole · day 1/1
Given · Siobhán Byrne' |
| A | A6 open horse page shows instruction + administration + responsible user | FAIL | - | - | Peptizole=True Siobhán=False Henry=False '2 tubes'=False |
| A | A7 Accounts-by-day: confirmed Peptizole present with tubes, unconfirmed Antepsin/Doxivet absent | PASS | - | - | h1 in accounts=True; h2(unconfirmed)=False; h3(unconfirmed)=False |
| A | A8 two simultaneous confirms of same dose -> 1 record + clash | PASS | - | - | codes [200, 409]; records 1; clash msg '['Already recorded by Siobhán Byrne at 17:42']' |
| A | A9 Henry amends Antepsin last day -> D+2/D+3 drop, D+1 now Finisher | PASS | - | - | HTTP 200; D+2 rows=0; D+1 ['antepsin_finishers'] |
| A | A10 Henry cancels Doxivet via UI -> row drops from today's Dailies, no charge | PASS | - | - | HTTP 200; rows today after=0 |
| A | A11 no hold/pause option in UI | PASS | - | - | RowSheet offers amend dates, cancel, not-given, correct only (no 'hold') |

A6 follow-up (debug_horse_meds.py, fresh load): horse overview + 'Recent activity' show only "Peptizole / Instruction" (no administration, no confirming user).
Inside Medication section (horse-section-medication): "Peptizole | Treatment scheduled | 22 Dec-22 Dec | 1/1 confirmed · instructed by Henry | Administration confirmed · 2 tubes · Siobhán Byrne 17:41" -> PASS (but pill still says 'Treatment scheduled' after the 1/1 course finished).
Full history: "Peptizole given (2 tubes) — confirmed by Siobhán Byrne (day 1 of 1)" + "Instruction (draft): Peptizole" (label 'draft' for a sent, scheduled course is misleading).
Accounts-by-day: confirmed Peptizole horse listed; unconfirmed Antepsin/Doxivet horses absent. Double tap: [200, 409 "Already recorded by Siobhán Byrne at 17:42"], 1 record.
Latency: Henry Dailies 3.6 s, staff_a Dailies 6.9 s, vet read-only tab 12.4 s (15 s poll).
