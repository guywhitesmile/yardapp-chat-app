# Area A medication (2026-12-26); horses Ballyduff Quest, Ballyduff Valley, Blackwater Echo

| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| A | A1 Henry sends Peptizole 2026-12-26..2026-12-26 for Ballyduff Quest via structured UI | PASS | - | - | HTTP 200 |
| A | A1 Henry sends Antepsin 2026-12-25..2026-12-29 for Ballyduff Valley via structured UI | PASS | - | - | HTTP 200 |
| A | A1 Henry sends Doxivet 2026-12-23..2026-12-26 for Blackwater Echo via structured UI | PASS | - | - | HTTP 200 |
| A | A2 single-day Peptizole -> Starters, single_day flag | PASS | - | - | [('peptizole_starters', True)] |
| A | A2 Antepsin (started yesterday) -> Continuers | PASS | - | - | ['antepsin_continuing'] |
| A | A2 Doxivet (ends today) -> Finishers | PASS | - | - | ['doxivet_finishers'] |
| A | A3 single-day course = exactly one requirement | PASS | - | - | rows tomorrow=0; ins dates ('2026-12-26', '2026-12-26') |
| A | A4 row visible before tick (Henry / staff_a / vet read-only) | PASS | - | - | henry='Due today•Giving 1 tube' staff='Due today•Giving 1 tube' vet has horse=True |
| A | A5 barn_a ticks (2 tubes) -> Henry + staff_a Dailies update w/o refresh | PASS | 2.1 | 1.2 | HTTP 200 tubes=2; henry now 'Given 2 tubes · Siobhán Byrne 11:16'; staff_a tick enabled before=True |
| A | A5b vet open read-only Treatments tab updates | PASS | - | - | vet latency 0.9s; 'Starters · First day1Ballyduff QuestDay 1/1 · 26 Dec – 26 Dec· Given 2 tubes · Siobhán Byrne 11:16' |
| A | A6 open horse page shows instruction + administration + responsible user | PASS | 2.2 | - | Peptizole=True Siobhán=True Henry=True '2 tubes'=True |
| A | A7 Accounts-by-day: confirmed Peptizole present with tubes, unconfirmed Antepsin/Doxivet absent | PASS | - | - | h1 in accounts=True; h2(unconfirmed)=False; h3(unconfirmed)=False |
| A | A8 two simultaneous confirms of same dose -> 1 record + clash | PASS | - | - | codes [200, 409]; records 1; clash msg '['Already recorded by Siobhán Byrne at 11:16']' |
| A | A9 Henry amends Antepsin last day -> D+2/D+3 drop, D+1 now Finisher | PASS | - | - | HTTP 200; D+2 rows=0; D+1 ['antepsin_finishers'] |
| A | A10 Henry cancels Doxivet via UI -> row drops from today's Dailies, no charge | PASS | - | - | HTTP 200; rows today after=0 |
| A | A11 no hold/pause option in UI | PASS | - | - | RowSheet offers amend dates, cancel, not-given, correct only (no 'hold') |
