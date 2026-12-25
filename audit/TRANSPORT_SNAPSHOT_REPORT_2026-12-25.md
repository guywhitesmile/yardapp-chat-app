# Completed-journey snapshot correction — pass/fail report (2026-12-25)

**Defect** (independent test `test_completed_trip_plan_staff_snapshot`, branch `audit/transport-reliability-2026-12-25`): a later Going Racing instruction with different staff added those staff to the displayed staff list of a journey that was already completed.

**Cause:** a completed journey's horses, staff, instruction notes and linked messages were still rebuilt from the current Going Racing instructions every time it was shown.

**Fix** (`backend/portals.py`, no frontend or design change):
- When a journey is **completed or cancelled**, a snapshot of its membership is stored on the journey record. The snapshot holds the horses and staff (with names as they were), the instruction notes and messages, and the standard km.
- From then on every screen (Driver Portal, Dailies, Accounts, horse history, notifications) builds that journey from the snapshot. The recorded ticks, weights, reasons, actual km, driver note and driver attribution already lived on the journey record, so none of them can be changed by instructions either.
- **Only authorised office corrections amend a closed journey:** staff added or removed, custom horses, weights, km, notes, destination, driver. These are applied on top of the snapshot, and each correction is logged.
- Reinstating a cancelled journey clears its snapshot, so it is live again.
- Journeys closed before this change get their snapshot the first time they are read.
- The "instruction deleted after the driver confirmed — check" review flag still follows the current instructions. That flag is about the source message, not the travel record.
- **Related fixes found while testing:**
  - When a journey is closed (completed or cancelled, assigned or unassigned), a newly planned horse starts a new journey instead of being hidden behind the snapshot.
  - A driver's own closed journey is never chosen as "their journey" for a new tick.
  - New journey numbers also avoid numbers already reserved for drivers.

## Results (fictional data, `yardapp_audit` only)
| Suite | Result |
|---|---|
| Independent adversarial tests (10, assertions unchanged, file copied from the branch) | **10 / 10 PASS** |
| Transport regression (independent + t60–t64 + phase2 + t1_phase2 adversarial) | **51 / 51 PASS** |
| Full audit regression (every file except the manual capacity test) | **522 passed, 0 failed** |
| Rendered: transport workflow, Driver Portal, Accounts design | **22/22, 18/18, 36/36 PASS** |

## Equivalent cases checked (`test_t64_transport_reliability.py`)
- **Completed journey**, then all at once: a new instruction with other staff, another driver and a note; the staff member renamed in the directory; the course distance changed; the original instruction withdrawn. Horses, staff, driver, assigned driver, standard and actual km, notes, messages, completion and the Accounts row are all unchanged. The re-planned horses do not appear on a second journey. **PASS**
- **After that, an office correction** (a missed staff member added and ticked) amends the completed journey and its Accounts row, logged as a correction. **PASS**
- **Cancelled journey:** a later instruction for the same horse and driver does not change it. **PASS**
- **Unassigned journey completed**, then a new unassigned horse: the horse starts a new journey and the completed one is unchanged. **PASS**
- **HRI updates:** the run / non-runner result shown beside a horse still updates (it is race information). Travel, staff and charges do not change. The standard km is fixed at travel time.
