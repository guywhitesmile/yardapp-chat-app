# yardapp-intelligence-testing

Fictional test packages for YardApp, the settings for running them, and the unmodified results. **Fictional data only.** Never put genuine yard information, credentials, expected answers or assessment criteria in this repository.

## How a test runs (no Emergent development-agent credits are used)
1. ChatGPT commits `tests/<TEST_ID>/config.json` and `tests/<TEST_ID>/inputs/` to `main`.
2. GitHub Actions (`.github/workflows/run-test.yml`) starts on a temporary runner with its own empty MongoDB. Nothing persists after the job.
3. The runner checks out the `yardapp` repository at the `app_version` in the config and installs its pinned dependencies. It then runs `scripts/independent_test.py`, which uses YardApp's own import, replay pipeline, prompts, advanced model and exports. There is no simplified test version.
4. Before any AI spend, it checks:
   - the package contains only `config.json` and `inputs/`, so expected answers can never be included;
   - the fictional declaration;
   - group mappings;
   - the estimate against `approved_budget_usd`;
   - `approved_budget_usd` against the repository limit `MAX_BUDGET_USD`.
5. Results are committed to `results/<TEST_ID>/<LABEL>/`, with a `<LABEL>.zip`, and listed in `results/<TEST_ID>/index.json`.
6. ChatGPT reads the results from the repository.

**Repeats.** Use `"repeats": N` in the config, or run the workflow manually ("Run workflow", with a test_id and repeats). Repeats run **one after another**, each on a fresh, empty database and the same app commit, to measure consistency. Only one execution runs at a time across the whole repository.

**Duplicates.** A push never re-runs a `request_id` that has already been executed. To run the same package again, change `request_id` or use a manual run.

## Test package format (`tests/<TEST_ID>/`)
```
config.json
inputs/
  01_Work.zip            WhatsApp "Export chat" ZIP (_chat.txt + any photos, documents, voice notes)
  02_Racing.zip
  Reference_pack.xlsx    sheets: Approval, Horses (id,name,aliases), Staff (whatsapp_name,name,role,grants), Accounts, Ownership, ChargeRules
```
`config.json` (schema `yardapp-test-config-v1`, see `schemas/test-config.schema.json`):

| Field | Meaning |
|---|---|
| `schema` | `"yardapp-test-config-v1"` |
| `test_id` | the folder name |
| `request_id` | unique per execution request; a new id runs the test again |
| `authorised_by` | who authorised this fictional test, recorded in the results |
| `dataset_review_ref` | optional reference for the dataset's independent review |
| `fully_fictional`, `no_real_personal_or_confidential_information` | must both be `true` |
| `app_version` | branch, tag or commit of `yardapp`. Use `testing-baseline-1` or later; `baseline-b1` is for inspection only and predates the runner. |
| `period` | `{start, end, stage: "day", context_days}`. Messages from `start` to `end` are evaluated; the `context_days` before `start` are processed as earlier history. |
| `groups` | `{zip filename: YardApp group}`. The group is one of Work, Racing, Horses for clipping, Ted / Chiropractor, Gallops and Entries, H de B Travel. The confidential group is never processed. |
| `reference_pack` | the workbook filename in `inputs/` |
| `approved_budget_usd` | the approved AI spend for one execution; it must not exceed `MAX_BUDGET_USD` |
| `repeats` | number of sequential executions (default 1; max `MAX_REPEATS`, default 10) |
| `screenshots` | `true` to also capture screens (needs the Clerk test keys, see SETUP) |
| `ask` | `[{id, question, as_of_date}]`: Ask YardApp questions, answered as the trainer (Henry), as of that date |
| `ui_dates` | optional dates for the exported screen data; default is every day in the period plus the following day ("tomorrow") |

Example: `examples/DEMO_E2E_001`. This is a workflow demonstration written by the YardApp agent, **not** an independent test. To run it, copy it to `tests/DEMO_E2E_001/`.

## Results format (`results/<TEST_ID>/<LABEL>/`, LABEL = `<UTC time>__<request_id>__r<repeat>`)
| Path | Contents |
|---|---|
| `manifest.json` | status, messages done and failed, calculated spend, approved budget, estimate, `app_commit`, `app_version`, `prompt_version`, model configuration and provider route, dataset and config sha256, start and end times, GitHub run id |
| `assessment/assessment_export.json`, `.csv` | every source message in order: group, author, text, attachments, processing status, skip or failure reason, AI interpretation per item, horses, operations, charges, questions, AI usage. The CSV has blank reviewer columns. |
| `records/` | operations (per-horse `horse_outcomes` and `horse_details`), plans and activities, service bookings, measurements, observations, treatments, potential charges, interpretations and clarifications, Needs Attention as at the end of the test, invoices, horses |
| `ui_data/` | **exactly what the screens receive**, from the same route functions the app uses, as Henry or Accounts at the end of the test: Dailies for each date (including tomorrow), Accounts daily, Needs Attention, the horse list and every horse profile (history), the Accounts outstanding queue, and outstanding instructions |
| `ask/ask_yardapp_answers.json` | each question with YardApp's full answer (lines, evidence, records, date basis) |
| `ai/` | every AI request (model, provider-reported tokens, calculated cost, outcome) and a summary. Billed cost is not available. |
| `run/` | the run record, imports, the reference pack as loaded, and the declaration |
| `processing/messages_status.json` | processed, skipped and failed messages |
| `screenshots/` | only when enabled and configured; `screenshots_skipped.txt` explains when they were not taken |

Nothing is corrected, filtered or reinterpreted. Failures, omissions, wrong interpretations and unnecessary questions are kept as they are.
