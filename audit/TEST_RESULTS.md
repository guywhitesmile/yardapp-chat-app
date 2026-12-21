# YardApp test results (2026-12-21)

All runs below were made in the Emergent workspace on 2026-12-21 against isolated test databases. No test that calls the paid AI was run (see "Not run").

## 1. Audit journeys (`audit/test_journeys.py`), audit environment, fictional data

`python audit/audit_env.py setup && python audit/audit_env.py start && python audit/audit_env.py test`

**19 passed, 1 xfailed (strict, a known gap: K1)**

| Test | Result |
|---|---|
| TestRoles: unsigned refused, pending blocked, each portal user only their portal (×4), Accounts-by-day restricted | passed |
| TestPeptizoleAntepsin: course → ticks (tubes) → Accounts €36 / €6.25 → repeat tick → second person 409 → future 422 → correction → cancel | passed (requires the unique indexes, see K2) |
| Race Date plan validation | passed |
| Duplicate structured submission (same client_id) | passed |
| Yard-staff medication message is not a tick list | passed |
| Portal journeys: vet_board, stomach_scope, farrier, clipping (request → portal → tick → Accounts → untick) | passed (×4) |
| Deleted message leaves the portal charge in Accounts | **xfail: gap confirmed** |
| Horse Monitoring cards (temperatures, oats, weights request/record, bandages, trot-up, leavers) | passed |
| Other Medication, 2 doses a day | passed |
| Going Racing → HRI declared only → trip → HRI ran / did not run → driver ticks → Accounts Racing / Transport → racing weight card | passed |
| Free-text message is stored and queued (no AI in this environment) | passed |

In the first audit run, before indexes were built up front, the Peptizole test **failed**: two different people's ticks were both stored (K2).

## 2. Isolated suites on the Emergent workspace (`scripts/reliability_env.py`, db `test_database_reliability`, port 8002)

Command per file: `python scripts/reliability_env.py setup && python scripts/reliability_env.py start && cd backend && python -m pytest -n 0 -q tests/<file>`

| File | Result | Cause of failures |
|---|---|---|
| `test_meds_dailies_isolated.py` | 12 passed | — |
| `test_hri_declarations_isolated.py` (after `scripts/decl_seed_isolated.py`) | 12 passed | — (fails if the seed script is not run first) |
| `test_portals_accounts_isolated.py` | 7 passed, 4 failed | Stale expectations: old Accounts section names (`racing`, `transport`, now `racing_transport`); Going Racing now requires HRI declarations; `vet_done` renamed `portal_done` |
| `test_antibiotics_leavers_tubes_isolated.py` | 3 passed, 4 failed | Stale payload (antibiotic product now required as `product`); a clipping row now counts as a Services row |
| `test_reliability_isolated.py` | 6 passed, 7 failed | Hard-coded chat id `CID` from an earlier database ("Chat not found"); not an app result |

These failures were **not** fixed, as instructed. They need the tests updating, not the app (assessment by reading the failure output).

## 3. Recorded results from earlier runs (not re-run today)

| Run | Result |
|---|---|
| Testing agent iteration 40 (2026-12-21, `tests/test_daycards_preview.py`, preview autotest database) | 14/14 backend passed, all UI flows passed; minor items fixed afterwards |
| Testing agent iteration 39 (HRI declarations) | 12/12 |
| Full preview suite (2026-12-05, PRD) | 236 passed, 25 skipped, 1 failed (`test_replay_case_6bd0a7d9::test_ask_planned_or_done`, live AI, flaky under load) |
| GitHub `regression.yml` (deterministic, no AI) | passing at tag `testing-baseline-1.2` |

## Not run

- **`backend/tests/*` against the preview backend.** These are the full preview suite: `test_yardapp_*`, `test_phase*`, `test_intelligence_pipeline`, `test_replay_*`, `test_iter6_*` and `test_audit_corrections`.
  - Posting normal chat messages there queues them for the live AI reader, which uses paid AI.
  - Several of them call the AI directly.
  - Run them only with an approved AI budget.
- **Live AI intelligence tests.** These run in `guywhitesmile/yardapp-intelligence-testing`.
