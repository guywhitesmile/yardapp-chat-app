# Transport historical integrity corrections — 2026-12-26

Fictional isolated `yardapp_audit` database only. Not published.

## Fixes
1. Corrected names stay historical — staff (and custom-trip horses) added to a journey store their name at the time (`names.<id>` on the journey record). A later directory or horse rename no longer changes Accounts, Driver Portal, Dailies or horse histories. Drivers were already stored by name at assignment/completion.
2. Cancelled journey keeps its driver — the cancellation snapshot now includes the assigned driver, alongside horses, staff, destination, instruction notes, standard km; recorded weights, actual km, driver note and the cancellation (reason, date, by whom) stay on the journey record. Withdrawing the original message keeps the "source withdrawn" review flag. Reinstating makes the journey live again.
3. Driver Portal "Loading…" — not a performance issue: the transport API answers in ~20 ms, but the portal container appears before its journeys load and the check read it immediately. `evidence_driver_portal.py` now waits for the loading indicator to clear. No app change, no added delays.

## Results
| Check | Result |
|---|---|
| Independent adversarial (`test_independent_transport_adversarial.py`, unmodified from `audit/transport-snapshot-2026-12-26`) | 12 / 12 pass |
| New integrity tests (t64: cancelled journey vs withdrawal/rename/new instruction + reinstate; office-added staff & horse names vs renames) | 2 / 2 pass |
| "Existing" backend suite (`audit_env.py test`) | 175 / 175 pass |
| Every audit test file in one run (capacity excluded) | 525 pass, 1 fail* |
| Driver Portal rendered (mobile) | 18 / 18 |
| Transport workflow rendered | 22 / 22 |
| Accounts redesign rendered (360/390/430 px) | 36 / 36 |

*`test_phase10::test_new_custom_trip_tells_the_other_drivers_once` fails only when the whole audit folder runs in one process: an earlier test restarts the audit server with `NOTIFICATIONS_OFF=1`. It passes in its own suite (as in CI). Not related to this change.

## Limitations
- Journeys cancelled before this fix, whose message was already withdrawn, have no stored driver in their snapshot. The driver is still in the journey history.
- Capacity tests (100/200 users) were not re-run here. They were not affected and passed in the independent run.
