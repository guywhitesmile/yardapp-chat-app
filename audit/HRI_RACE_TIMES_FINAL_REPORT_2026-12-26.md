# Final HRI race-time extraction, display and reliability — 2026-12-26

## Changes
- **Matching** (`hri_client._add_off_times`). Each declared meeting's racecard (`GetMeetingInformation`) is read once per refresh, inside the same HRI login.
  - A runner takes a time only when its official `EncRaceID` is on the racecard.
  - If the id is missing from the racecard, or the racecard can't be read, HRI's race detail (`GetRaceDetails`) is used instead. It is cached per race id, and its course, date and race letter must agree with the declaration.
  - The race letter and division are used only when HRI gives no race id and exactly one race matches. Conflicting or ambiguous matches are never guessed.
- **Validation**:
  - Racecard and race-detail responses must be dicts of the expected shape.
  - A failed request is retried once.
  - A malformed or unexpected response is logged and that lookup counts as unread. The rest of the refresh continues.
- **Storage** (`hri_declarations`). Each declaration stores:
  - `off_time` "HH:MM", which accepts both "13:10:00" and "1:10PM"/"11:45A";
  - `race_id`;
  - `race_time_status` (verified | cancelled | unresolved | unread) and `race_time_reason`.

  A time that can't be verified this time is kept if the race id is unchanged. If the horse is now in a different race, the old time is cleared. The refresh status reports coverage counts and the reason for every missing time, and logs them.
- **Reserves**: HRI lists reserves as "Raglan Road  | R2".
  - The name is now split into the horse's own name, which is matched to the register, and a separate `reserve` number taken from HRI's `IsReserve`/`ReserveNumber`.
  - The declaration key uses the clean name, so a reserve that becomes a runner updates the same declaration (reserve cleared). No duplicate horses are created. The old suffixed records were marked inactive.
- **Display**:
  - Under each horse in Going Racing and in posted Going Racing messages, the only line is "Race Time: 1.10pm" (plus "Reserve 2" for a reserve).
  - Race letters, race numbers and TBC are never shown. With no verified time, only the horse name appears, with no empty line.
  - Dailies, Driver Portal, horse records and Accounts show no race letters, numbers or TBC. They don't currently show race times.
- **Unchanged**: the sync schedules (05:15 register, 11:00 declarations, manual refresh), results and non-runners, and ownership history.

## Genuine live HRI verification (read-only, preview)
Real refresh: 25 declarations retrieved, 25 verified times, 0 missing, 0 cancelled, 0 unmatched horses. The 2 reserves are now matched to the register. 0 discrepancies.

Each row was checked independently against HRI's per-race detail screen and that race's runner list:

| Date | Racecourse | Horse | Reserve | In register | HRI race detail (official) | Horse on HRI runner list | YardApp stored | Displayed | Match |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-26 | Down Royal | Brickfield Belle | - | yes | 11:45A | yes | 11:45 | Race Time: 11.45am | yes |
| 2026-12-26 | Down Royal | Personal Space | - | yes | 12:15P | yes | 12:15 | Race Time: 12.15pm | yes |
| 2026-12-26 | Leopardstown | Coral Sunset | - | yes | 12:35P | yes | 12:35 | Race Time: 12.35pm | yes |
| 2026-12-26 | Leopardstown | Coexist | - | yes | 1:10PM | yes | 13:10 | Race Time: 1.10pm | yes |
| 2026-12-26 | Leopardstown | Huff'n'puff (GB) | - | yes | 1:10PM | yes | 13:10 | Race Time: 1.10pm | yes |
| 2026-12-26 | Leopardstown | Nirisque (FR) | - | yes | 1:45PM | yes | 13:45 | Race Time: 1.45pm | yes |
| 2026-12-26 | Leopardstown | The Besty Woman | - | yes | 1:45PM | yes | 13:45 | Race Time: 1.45pm | yes |
| 2026-12-26 | Leopardstown | Matin Midi Et Soir (FR) | - | yes | 2:20PM | yes | 14:20 | Race Time: 2.20pm | yes |
| 2026-12-26 | Leopardstown | Birdie Or Bust | - | yes | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | Costacurta | - | yes | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | Quart D'espoir (FR) | - | yes | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | Stoneyford Lady | - | yes | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | The Store Boy (GB) | - | yes | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Leopardstown | Workahead | - | yes | 2:55PM | yes | 14:55 | Race Time: 2.55pm | yes |
| 2026-12-26 | Limerick | Trasna Na Pairce | - | yes | 2:43PM | yes | 14:43 | Race Time: 2.43pm | yes |
| 2026-12-27 | Leopardstown | Belle The Tigress | - | yes | 2:35PM | yes | 14:35 | Race Time: 2.35pm | yes |
| 2026-12-27 | Leopardstown | Red Glory | - | yes | 2:35PM | yes | 14:35 | Race Time: 2.35pm | yes |
| 2026-12-27 | Leopardstown | Sommesky | - | yes | 2:35PM | yes | 14:35 | Race Time: 2.35pm | yes |
| 2026-12-27 | Leopardstown | Le Coq Hardi | - | yes | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | Native Speaker | - | yes | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | Raglan Road | 2 | yes | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | Rockonliam | 1 | yes | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Leopardstown | Senior Chief (GB) | - | yes | 3:10PM | yes | 15:10 | Race Time: 3.10pm | yes |
| 2026-12-27 | Limerick | Viva Laa Vida | - | yes | 12:27P | yes | 12:27 | Race Time: 12.27pm | yes |
| 2026-12-27 | Limerick | Echoing Silence | - | yes | 1:37PM | yes | 13:37 | Race Time: 1.37pm | yes |

## Tests
| Check | Result |
|---|---|
| Independent `test_independent_hri_race_times.py` (3, unmodified) | 3 / 3 |
| `test_t66_hri_race_times.py`: id match, amended, cancelled, unread racecard, letter-only, race-detail fallback, wrong course/date/letter rejected, malformed shapes, reserve split, time formats | 9 / 9 |
| `test_t67_hri_declarations_refresh.py` (in-process refresh, audit DB): reserve matched and becoming a runner, time kept for the same race but never carried to another, coverage status | 3 / 3 |
| Rendered `evidence_race_times.py` (live times mirrored into the fictional audit DB; 360/390/430 px; Going Racing, chat message, Driver Portal, Dailies, Accounts) | 22 / 22 |
| Driver Portal rendered evidence | updated for the no-TBC rule |
| Full audit folder (capacity excluded) | 545 passed, 1 failed* |

*`test_audit_findings::test_deleted_message_keeps_the_confirmed_service_for_review` failed because the local MongoDB connection was reset during the run (`AutoReconnect: connection closed` in the server log). On a fresh database that file, together with all HRI tests, passed 36 / 36.

## Limitations
- Production gets the new fields on its first declarations refresh after publish.
- Race times are shown only where the app already shows race information: Going Racing and its posted message.
