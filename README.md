# YardApp

Operational communications platform for Henry de Bromhead Racing. Staff message naturally, and YardApp produces Henry's Dailies, horse records and potential owner charges, and answers Ask YardApp questions.

This repository is published by the Emergent development agent after each development cycle. It contains no credentials, no `.env` values (only `*.env.example` key lists) and no genuine yard data.

| Path | Contents |
|---|---|
| `backend/` | FastAPI application: `ai.py` (prompts and interpretation; `PROMPT_VERSION`), `activities.py` and `ledger.py` (operations and per-horse outcomes), `replay.py` (historical and fictional replay), `accounts.py` and `finance.py`, `ask.py`, and `tests/` (automated tests) |
| `frontend/` | React application (mobile-first) |
| `scripts/` | `independent_test.py` (the GitHub test runner: the real pipeline, fictional database only), `fictional_dev_test.py`, `ci_screenshots.py`, `build_github_publish.sh` |
| `docs/memory/` | product requirements and development history (`PRD.md`), correction registers, Baseline B1 record, runbooks |
| `.github/workflows/regression.yml` | deterministic regression tests with no AI, on every push |

## Versions
- **`baseline-b1`**: the frozen, corrected Fictional Test 001 version. Published for source inspection only; it predates the runner.
- **`testing-baseline-1`**: the first version that can be executed in `yardapp-intelligence-testing`. Its intelligence is the same as B1, with two differences: race entry fees are no longer charged unless Accounts enables the billing rule, and it adds the infrastructure that lets it run independently (direct provider key, local file storage on the runner, the runner itself).
- **`main`**: the latest published version.

Live AI intelligence tests run from `guywhitesmile/yardapp-intelligence-testing`. See its README and `docs/SETUP.md`.
