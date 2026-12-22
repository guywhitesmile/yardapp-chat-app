| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| transport | 1 Henry Going Racing instruction | PASS | - | - | HTTP 200  |
| transport | 2 trip + horse appear in open driver portal | PASS | - | - | 0.4s |
| transport | 2b trip visible in Henry/staff Dailies | PASS | 1.0 | 9.1 |  |
| transport | 3-5 'Went' tick reaches Henry + staff | PASS | 0.8 | 10.1 | HTTP 200 |
| transport | 3b racing weight reaches Henry + staff | PASS | 0.0 | 0.0 |  |
| transport | 7 Accounts travel from ticked horse (no invented price) | PASS | - | - | open Accounts screen latency Nones; total=0 to_price=1 |
| transport | C1 untick -> Dailies shows Didn't go, Accounts drops travel | PASS | 3.2 | 2.8 | in accounts after untick=False |
| transport | C2 re-tick -> back in Accounts once | PASS | - | - | horse id occurrences in travel section=0 |
| transport | 6 horse page Racing & Travel shows the trip | FAIL | - | - | Racing & Travel / Nothing recorded yet /  / Recent activity /  / Nothing recorded from the chats yet. /  / Full history / Details / 6 / Chat |
| custom_trip | 1a future-dated trip via trip-new-date saved on that date | PASS | - | - | HTTP 200 |
| custom_trip | 1b 'Trip completed' blocked for future trip | PASS | - | - | HTTP 422 |
| custom_trip | 1c cancel future trip | PASS | - | - | HTTP 200 |
| custom_trip | 1d reopened form date resets to the day shown | FAIL | - | - | date field shows 2026-12-24 (Dailies day 2026-12-22) |
| custom_trip | 1 driver adds non-racing trip (dest, horse, staff, miles, notes) | PASS | - | - | HTTP 200 staff=demo_accounts |
| custom_trip | 2 new trip reaches Henry + staff Dailies | PASS | 4.4 | 3.6 |  |
| custom_trip | 3a 'Trip completed' blocked with no horse ticked (409) | PASS | - | - | HTTP 409 |
| custom_trip | 3b horse ticked reaches Henry + staff | PASS | 9.2 | 8.8 |  |
| custom_trip | 3c completion reaches Henry + staff | PASS | 7.6 | 7.2 | HTTP 200 |
| custom_trip | 7 Accounts: custom trip travel from ticked horse only, no invented price | PASS | - | - | total=0 |
| custom_trip | 8 no duplicate trip | PASS | - | - | trips=1 |
| custom_trip | C cancel trip disappears from Henry + staff | PASS | 10.0 | 9.2 | HTTP 200 |
| custom_trip | C cancelled trip not in Accounts | PASS | - | - |  |
| offline | Henry Dailies offline then online catches up | PASS | 0.4 | - | seen while offline=False |