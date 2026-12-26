# Driver selection and collapsible journey cards — 2026-12-26

Fictional isolated `yardapp_audit` database only. Not published.

## Changes
1. Driver selection: Going Racing "Driver" and Manage journey "Reassign driver" use the same type-to-search single picker. It searches every active, approved employee with a YardApp login. The picker allows one driver, who can be removed or replaced.
2. Journey-only access: an employee without the Driver role who is assigned a journey:
   - sees only that journey in the Driver Portal (with a link under You);
   - can record and complete it;
   - gets its notifications and reminders.

   They get no new role, see no other journeys, cannot create custom trips and cannot use office actions. Reassigning the journey to someone else removes their access.
3. Driver Portal cards: each journey opens and closes.
   - The header shows destination, Racing or Custom trip, driver, horses, staff, status and a chevron.
   - Several journeys start closed; a single journey starts open.
   - The open or closed state survives saves and background refreshes.
   - Applies to racing, custom, completed and cancelled journeys. The journey editor itself is unchanged.
4. Test isolation: `test_phase10::test_new_custom_trip_tells_the_other_drivers_once` now runs the trip creation in-process with notifications on, and always with two or more drivers. It used to pass only when there was a single driver.
5. Send-time notification check: the user's id was missing from the lookup, so journey-specific alerts could not be matched. Fixed.

## Results
| Check | Result |
|---|---|
| Independent adversarial (12) | 12 / 12 |
| New `test_t65_any_employee_driver.py` (staff list, non-driver assign/record/complete/notify/reassign-away/reassign-back, same-destination pair, reminders) | 4 / 4 |
| Full audit folder in one run (capacity excluded) | 529 passed, 0 failed |
| Driver Portal rendered (390 px, includes collapsible cards and non-driver flow) | 25 / 25 |
| Transport workflow rendered | 22 / 22 |
| Accounts redesign rendered | 36 / 36 |
| Independent transport offline replay (audit branch script) | pass |

## Notes
- Updated tests: `test_t61` and `test_t63` used to require that the driver have the Driver role. They now require an active, approved employee. Rendered scripts now open closed cards (`open_all`) and use the new reassign picker.
- `independent_browser.py` `racing`/`custom` (the legacy "transport" shard) is not in the current CI matrix and was already failing for an earlier reason: completion goes through `/portal/transport/action`. Not changed further.
- Capacity tests not re-run here.
