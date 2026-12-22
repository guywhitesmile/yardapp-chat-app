# YardApp: benchmark methodology (updated 2026-12-04)

The benchmark measures how well YardApp interprets yard conversations. Results only count as evidence when the labels were written and reviewed by people who are independent of development. Every result so far is **developer-written and fictional**, and is labelled "NOT independent".

## Two benchmarks
| | Extraction (per message) | End-to-end (whole conversation) |
|---|---|---|
| Command | `python scripts/benchmark.py extract --labels FILE.jsonl --split test` | `python scripts/benchmark.py e2e --scenario FILE.json` |
| What runs | each message through every model tier (routine and advanced) | the real replay pipeline in the separate replay database, with a simulated clock |
| Scored | items, horses, medication, dates, times, completion, questions | operations, links, Dailies, treatments, charges, invoices, questions, Ask, confidentiality |

## Extraction scoring
Each expected item is paired with at most one item that YardApp found (one-to-one assignment), and the dimensions below are scored. Precision and recall are reported for each dimension and each model tier.

- **Item detection:** missed items are counted separately from items YardApp made up.
- **Horses:**
  - The exact set of horses for the item.
  - Each horse individually: missing horses and wrongly added horses are both counted.
- **Activity type**, and whether the message is an **instruction or a completion**.
- **Medication:** product, dose, route, frequency and duration.
  - Values are normalised before comparison: 2 g = 2000 mg, PO = oral, BID = twice daily, bute = phenylbutazone.
  - A field that is missing counts as **missed**. A field that wasn't in the message counts as **incorrect**.
- **Date and time are scored separately.** A time YardApp invents counts as an error.
- **Service:** whether a service was completed is scored separately from whether it is rechargeable.
- **Questions:** clarification that was needed and clarification that wasn't are scored separately.
- **Cost and speed:**
  - Tokens reported by the provider, and estimated tokens.
  - Calculated cost and seconds taken.
  - Billed cost is reported as null, because the provider doesn't supply it.

## End-to-end scoring
The reviewer's expected outcomes are compared with what was actually written to the replay database:
- **Operations:** the right number created, cross-group links made, no incorrect merges, no extra records.
- **Treatments:** treatment instructions and administrations.
- **Charges:** potential charges with the right amount and owner account, including split ownership.
- **Invoices:** invoice lines reconciled, with no duplicate charges.
- **Questions:** clarifications left open.
- **Confidentiality:** the Knockeen Accidents group gets 0 AI calls.
- **Ask YardApp, as of a date:** an answer must not reveal anything that happened later.
- **Historical Dailies:** each day shows only what was known on that day.

## Rules that keep the benchmark honest
1. Labels must name the `labeller` and the person who reviewed them (`reviewed_by`). Files that are AI-labelled or unreviewed are refused unless `--allow-unreviewed` is used. The report then says **NOT independent**.
2. **`dev` examples** may be used to improve prompts. **`test` examples** are only ever scored, never used for tuning.
3. Per your instruction, there will be **no further tuning against the developer-written fictional examples**, except to fix a specific technical defect.

## Producing genuine labels from the first real replay
1. Download the **Review sheet (CSV)** for the run. It has one row per replayed message, with context rows marked "context (not evaluated)". The columns are the time, group, author and role, the message or voice transcript, attachments, what YardApp captured, operations, potential charges, open questions, and four blank reviewer columns.
2. An independent reviewer (someone who knows the yard, not the developer) fills in the reviewer columns for the **evaluated** rows only. The columns are: correct (Y/N/partly), missed, wrong, notes.
3. **Labelled sets:**
   - The reviewed rows become the first independent labelled set.
   - Agree a split before any tuning: for example, half `dev` (may be used to improve prompts) and half `test` (scored only).
   - Later replay days add further `test` examples.
4. **Scoring:** run `benchmark.py extract --split test` and the e2e scenario against the reviewed set. Only these results can support decisions on accuracy and on the choice of model.

## Fictional results so far (indicative only, not evidence of accuracy)
- **End-to-end, fictional pack:** 20 of 20 checks passed.
- **Extraction, 6 developer-written examples:**

| Model tier | Items found | Medication fields | Unnecessary questions |
|---|---|---|---|
| Routine (claude-haiku-5-5) | 2 of 5 | 3 correct, 1 wrong, 1 missing | 1 |
| Advanced (claude-opus-5-5) | 5 of 5 | 3 correct, 1 wrong, 1 missing | 4 |

  The advanced model asked too many unnecessary questions. This is an open accuracy concern that only genuine examples can settle.
- No model has been chosen permanently.
