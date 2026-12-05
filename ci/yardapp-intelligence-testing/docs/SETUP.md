# Setup, costs, dependencies and limitations

## One-time setup (done by the yard owner)
1. **Repositories:** create two **private** GitHub repositories under your account: `yardapp` and `yardapp-intelligence-testing`.
2. **GitHub connection:** connect GitHub to Emergent when the chat card appears. It is used only to publish YardApp's source code and this testing repository.
3. **Settings in `yardapp-intelligence-testing`** (Settings → Secrets and variables → Actions):

   | Name | Kind | Required? | Value |
   |---|---|---|---|
   | `ANTHROPIC_API_KEY` | Secret | Required | your Anthropic API key |
   | `YARDAPP_READ_TOKEN` | Secret | Required | a fine-grained personal access token with **read-only Contents** access to `yardapp` only (GitHub → Settings → Developer settings → Fine-grained tokens) |
   | `MAX_BUDGET_USD` | Variable | Required | the most one execution may be approved to spend, for example `25` |
   | `MAX_REPEATS` | Variable | Optional | default `10` |
   | `MAX_TOTAL_BUDGET_USD` | Variable | Required for repeats | the most one multi-repeat request may be approved to spend in total, for example `100` |
   | `OPENAI_API_KEY` | Secret | Optional | needed only for voice notes; YardApp transcribes them with OpenAI Whisper. Without it, voice notes are recorded as failed transcriptions. |
   | `CLERK_TEST_PUBLISHABLE_KEY`, `CLERK_TEST_SECRET_KEY` | Secrets | Optional | screenshots only: the `pk_test_` / `sk_test_` keys of a free Clerk **development** instance. The app's sign-in screen will not load without them. All screen data is exported regardless. |
4. **ChatGPT access:** give ChatGPT access to both repositories through its own GitHub connection, so it can read the source and commit test packages and results.

## Costs
- **AI:** billed directly by Anthropic at its prices, the same model and token volume as in the app. Fictional Test 001 used about 83 advanced requests for 61 messages, roughly $2.25 at list prices. Each execution is capped by its `approved_budget_usd`, and the app checks spend before every request.
- **GitHub Actions:** private repositories include 2,000 free minutes a month (GitHub Free) or 3,000 (GitHub Pro). After that, Linux minutes cost about $0.008 each. An execution of about 60 messages takes roughly 10–15 minutes; screenshots add roughly 10 minutes.
- **Emergent:** no development-agent credits, no preview and no deployment are used for routine tests. Emergent credits are used only when the agent publishes a new YardApp version or makes improvements.

## Dependencies on Emergent and how each is handled
| Dependency | In the app | In the GitHub runner |
|---|---|---|
| AI gateway (Universal Key) | Emergent gateway | **Not used**: the same `emergentintegrations` library calls Anthropic directly with `ANTHROPIC_API_KEY`; same model id and prompts |
| `emergentintegrations` Python package | installed from Emergent's public package index | installed from the same public index, no login. If that index were unavailable, installs would fail. |
| Object storage (attachments) | Emergent object storage | the runner's temporary disk (`LOCAL_STORAGE_DIR`), deleted after the job |
| Database | Emergent MongoDB | a throwaway MongoDB 7 container per execution |
| Sign-in (Clerk) | Emergent-managed Clerk | not needed for processing; screenshots need your own Clerk development keys |
| Voice transcription | OpenAI Whisper via the Universal Key | needs `OPENAI_API_KEY` |
| Hosting or preview | Emergent | not used; the preview can sleep |

## Safeguards
- Real data can never be processed this way, for these reasons:
  - The runner works only against the isolated `*_fictionaltest` database.
  - Developer testing mode only ever works with a local database. It is never active in production (live Clerk key or `YARDAPP_PRODUCTION`).
  - Every package must be declared fully fictional.
- Credentials exist only as encrypted GitHub secrets. They are never committed or written to results.
- Executions run one at a time (a concurrency group). A `request_id` is never executed twice by accident.
- Expected answers and assessment criteria must never be committed here. The runner refuses packages containing anything except `config.json` and `inputs/`.
- Deterministic regression tests (scripted interpreter, no AI) run separately in the `yardapp` repository: `.github/workflows/regression.yml`.

## Limitations
- **Model id:** the model id `claude-opus-5-5` must be accepted by Anthropic's API under that exact name. The first execution confirms this; a failed request is reported in `ai/ai_usage.json`.
- **Screenshots:** they need the optional Clerk development keys. Without them, `screenshots_skipped.txt` is written and all `ui_data` is still exported.
- **Videos:** they are not processed, the same as in the app.
- **App version:** results reflect the `yardapp` commit in `manifest.json`. The Emergent agent republishes the source after each development cycle.
  - Tag `baseline-b1` is the frozen, corrected Test 001 version, published for inspection. It predates the runner, so it can't be executed.
  - Tag `testing-baseline-1` is the first executable version. Its intelligence is the same as B1, with two differences: the race entry fee billing rule (off until Accounts enables it) and the infrastructure to run it here (direct provider key, local file storage, the runner).
