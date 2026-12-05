# yardapp-intelligence-testing

Fictional test packages for YardApp, the settings for running them, and the unmodified results. **Fictional data only.** Never put genuine yard information, credentials, expected answers or assessment criteria in this repository.

## How a test runs (no Emergent development-agent credits are used)
1. ChatGPT submits a package in one of three ways. None needs a pull request or merge:
   - **Submission branch (recommended for the GitHub connector):** create a branch named `submit/<anything>` whose only changes, compared with `main`, are inside ONE `tests/<TEST_ID>/` folder. Pushing that branch is the submission. The package is read from that exact commit, recorded as `submission.SUBMISSION_SHA` in the manifest, and the results are published to `main`. Branches that change anything else are refused.
   - a commit to `main` that changes `tests/<TEST_ID>/config.json`;
   - **Run workflow** (Actions tab), with `test_id`, optional `repeats` and `force`.
2. **The planner** (`.github/scripts/plan.py`, self-tested on every run by `test_plan.py`) works through these steps:
   1. validates the configuration **before** any job is created: ids, finite positive budgets, repeat and total budgets, and the fictional declaration;
   2. resolves `app_version` to an **immutable yardapp commit SHA**;
   3. writes a claim to `results/<TEST_ID>/claims/<request_id>.json` on `main` **before** anything runs.
   - A claimed `request_id` is never executed again, even if the earlier execution was interrupted or its publication failed. To run again deliberately, use a new `request_id`, or Run workflow with `force`; a forced claim is recorded separately.
3. GitHub Actions (`.github/workflows/run-test.yml`) starts a temporary runner with its own empty MongoDB, deleted after the job.
   - The runner checks out yardapp at the pinned SHA, verifies it, and installs its pinned dependencies.
   - It then runs `scripts/independent_test.py`: YardApp's own import, replay pipeline, prompts, advanced model and exports. There is no simplified test version.
4. Before any AI spend, the runner checks:
   - the package contains only `config.json` and `inputs/`, so expected answers can never be included;
   - the fictional declaration;
   - safe file names and group mappings;
   - `approved_budget_usd` (per repeat) against `MAX_BUDGET_USD`;
   - for repeats, `approved_total_budget_usd` against both `approved_budget_usd x repeats` and `MAX_TOTAL_BUDGET_USD`.
   - **Every** AI request in an execution is checked against that execution's approved budget before it is sent. That covers extraction, images, transcription, retries, clarification matching and Ask YardApp.
5. Results are committed to `results/<TEST_ID>/<LABEL>/`, with a `<LABEL>.zip`, and appended to `results/<TEST_ID>/index.json`. Existing results are never overwritten. The job fails visibly if publication fails after six attempts.
6. ChatGPT reads the results from the repository. Check `manifest.json` → `test_status`:
   - `complete`: every step succeeded with the advanced model;
   - `incomplete`: `failures` lists each failed step precisely, and all records exported before the failure are kept;
   - `refused`: the package failed validation.

**Repeats.** Use `"repeats": N` in the config, or run the workflow manually ("Run workflow", with a test_id and repeats). Repeats run **one after another**, each on a fresh, empty database and the same app commit, to measure consistency. Only one execution runs at a time across the whole repository.

**Duplicates.** See the planner's claims above.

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
| `approved_budget_usd` | the approved AI spend for **one** execution (per repeat), covering every AI request including Ask YardApp; a finite positive number, at most `MAX_BUDGET_USD` |
| `approved_total_budget_usd` | required when `repeats` > 1: the total approved across all repeats; at least `approved_budget_usd x repeats` and at most `MAX_TOTAL_BUDGET_USD` |
| `repeats` | number of sequential executions (default 1; max `MAX_REPEATS`, default 10) |
| `screenshots` | `true` to also capture screens (needs the Clerk test keys, see SETUP) |
| `ask` | `[{id, question, as_of_date}]`: Ask YardApp questions, answered as the trainer (Henry), as of that date |
| `ui_dates` | optional dates for the exported screen data; default is every day in the period plus the following day ("tomorrow") |

Example: `examples/DEMO_E2E_001`. This is a workflow demonstration written by the YardApp agent, **not** an independent test. To run it, copy it to `tests/DEMO_E2E_001/`.

## Results format (`results/<TEST_ID>/<LABEL>/`, LABEL = `<UTC time>__<request_id>__r<repeat>`)
| Path | Contents |
|---|---|
| `manifest.json` | `test_status` (complete / incomplete / refused), `steps` and `failures` (precise reasons), replay status, messages done and failed, `expenditure`: one total from every request, failed requests counted conservatively, checked against the budget ledger (`consistent`), plus configured and **provider-reported model identity**. Also: approved budgets (per repeat and total), estimate, `app_commit` (immutable SHA), `app_version`, `submission` (branch and commit), `prompt_version`, model configuration and provider route, dataset and config sha256, times, GitHub run id. |
| `assessment/assessment_export.json`, `.csv` | every source message in order: group, author, text, attachments, processing status, skip or failure reason, AI interpretation per item, horses, operations, charges, questions, AI usage. The CSV has blank reviewer columns. |
| `records/` | operations (per-horse `horse_outcomes` and `horse_details`), plans and activities, service bookings, measurements, observations, treatments, potential charges, interpretations and clarifications, Needs Attention as at the end of the test, invoices, horses |
| `ui_data/` | **exactly what the screens receive**, from the same route functions the app uses, as Henry or Accounts at the end of the test: Dailies for each date (including tomorrow), Accounts daily, Needs Attention, the horse list and every horse profile (history), the Accounts outstanding queue, and outstanding instructions. `manifest.ui_data.views` records the user, role and permissions behind each file. An Accounts view is produced only for a real Accounts user; otherwise `missing_roles` says so. |
| `ask/ask_yardapp_answers.json` | each question with YardApp's full answer and `interpreted_by`. An answer produced by the keyword fallback, because the advanced model failed, is flagged `advanced_intelligence_failure` and makes the test incomplete. |
| `ai/` | every AI request (model, provider-reported tokens, calculated cost, outcome) and a summary. Billed cost is not available. |
| `run/` | the run record, imports, the reference pack as loaded, and the declaration |
| `processing/messages_status.json` | processed, skipped and failed messages |
| `screenshots/` | only when enabled and configured; `screenshots_skipped.txt` explains when they were not taken |

Nothing is corrected, filtered or reinterpreted. Failures, omissions, wrong interpretations and unnecessary questions are kept as they are.
