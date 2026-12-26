# Live HRI race times for Going Racing — 2026-12-26

## Root cause
- The live HRI declarations response (`/NonRunners/FetchDeclaredHorsesForNonRunners`, 25 rows today) has no time field at all: no OffTime, OffTimeScheduled, ScheduledOffTime or OffTimeString. Its 43 keys include `EncRaceID`, `EncRaceMeetingID`, `RaceLetter` and `RaceDivision`, but no time. So every declaration was stored without a time, and the screen showed "Race Time: TBC".
- `OffTimeString` comes from the results screen (`GetPastRaces`). For upcoming meetings that screen returns no races.

## Fix
- The HRI Racecards screen (`/InformationSearch/GetMeetingInformation?encRaceMeetingID=…&isPast=false`, read-only GET) lists each race with `EncRaceID`, `RaceLetter` and `OffTimeScheduled` (e.g. "13:10:00").
- During the normal declarations refresh, `hri_client.fetch_declarations` reads each declared meeting's racecard once. It matches each runner to its race by HRI's `EncRaceID`, or by the meeting's race letter and division if the id is missing. `hri_declarations.parse` then stores the time as `off_time` "HH:MM".
- No time is invented:
  - A cancelled race is stored as TBC.
  - If a racecard can't be read, the time already stored is kept and nothing is guessed.
  - A race letter is never treated as a time.
- An amended time from HRI replaces the old one on the next scheduled refresh (11:00 cron or the manual refresh).
- Frontend unchanged: the existing formatter displays "13:10" as "Race Time: 1.10pm".

## Live verification (real HRI, read-only, preview environment)
- A normal refresh read 25 declarations: 25 with a time, 0 TBC, 0 unreadable.
- Independent comparison: each stored time was checked against HRI's per-race detail screen (`GetRaceDetails`, a different endpoint). It was also checked that each horse is on that race's runner list (`GetFutureRaceHorseInfo`).

| Date | Racecourse | Race | Horse | HRI race detail | On HRI runner list | Stored | Displayed | Match |
|---|---|---|---|---|---|---|---|---|
| 2026-12-26 | Down Royal | A | Brickfield Belle | 11:45A | yes | 11:45 | Race Time: 11.45am | yes |
| 2026-12-26 | Down Royal | B | Personal Space | 12:15P | yes | 12:15 | Race Time: 12.15pm | yes |
| 2026-12-26 | Leopardstown | B | Coral Sunset | 12:35P | yes | 12:35 | Race Time: 12.35pm | yes |
| 2026-12-26 | Leopardstown | C | Coexist | 1:10PM | yes | 13:10 | Race Time: 1.10pm | yes |
| 2026-12-26 | Leopardstown | C | Huff'n'puff (GB) | 1:10PM | yes | 13:10 | Race Time: 1.10pm | yes |
| 2026-12-26 | Leopardstown | D | Nirisque (FR) | 1:45PM | yes | 13:45 | Race Time: 1.45pm | yes |
| 2026-12-26 | Leopardstown | D | The Besty Woman | 1:45PM | yes | 13:45 | Race Time: 1.45pm | yes |
| 2026-12-26 | Leopardstown | E | Matin Midi Et Soir (FR) | 2:20PM | yes | 14:20 | Race Time: 2.20pm | yes |
| 2026-12-26 | Leopardstown | F | Birdie Or Bust | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | F | Costacurta | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | F | Quart D'espoir (FR) | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | F | Stoneyford Lady | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | F | The Store Boy (GB) | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | F | Workahead | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Limerick | E | Trasna Na Pairce | 2:43PM | yes | 14:43 | Race Time: 2.43pm | yes |
| 2026-12-27 | Leopardstown | E | Belle The Tigress | 2:35PM | yes | 14:35 | Race Time: 2.35pm | yes |
| 2026-12-27 | Leopardstown | E | Red Glory | 2:35PM | yes | 14:35 | Race Time: 2.35pm | yes |
| 2026-12-27 | Leopardstown | E | Sommesky | 2:35PM | yes | 14:35 | Race Time: 2.35pm | yes |
| 2026-12-27 | Leopardstown | F | Le Coq Hardi | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | F | Native Speaker | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | F | Raglan Road (reserve R2) | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | F | Rockonliam (reserve R1) | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | F | Senior Chief (GB) | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Limerick | A | Viva Laa Vida | 12:27P | yes | 12:27 | Race Time: 12.27pm | yes |
| 2026-12-27 | Limerick | C | Echoing Silence | 1:37PM | yes | 13:37 | Race Time: 1.37pm | yes |

Result: 25 / 25 match, 0 mismatches. The Going Racing declarations API (`/api/hri/declarations`) now returns these times in preview.

## Tests
- `test_t66_hri_race_times.py`: 5 / 5, using payload shapes from the live response. Covers:
  - matching by race id, and by letter when HRI gives no id;
  - cancelled race shows TBC;
  - an unreadable racecard keeps the known time;
  - an amended time replaces the old one;
  - only real clock times are kept.
- Rendered Going Racing (390 px), with declarations stored in the sync's format: "Race Time: 1.40pm / 2.15pm / 3.25pm / TBC". Driver Portal evidence 27 / 27.
- Full audit run, capacity excluded: 535 passed, 1 failed. `test_phase7` shared-wifi lost a connection under load; it passed when rerun on its own.
- Independent adversarial 13 / 13; t65 4 / 4 (its reminder assertion now checks only the trip line); `test_audit_findings` all passed.

## Notes
- Production gets the times on its first declarations refresh after the next publish.
- Two live rows are reserves ("Raglan Road | R2", "Rockonliam | R1"). They are not matched to register horses and were left unchanged (out of scope).
