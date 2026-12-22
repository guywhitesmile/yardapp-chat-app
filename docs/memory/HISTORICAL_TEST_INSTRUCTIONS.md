# YardApp: independently assessed historical replay, import structure and first-run instructions

All dates below are in the Europe/Dublin timezone.

## 1. What is required, and what is NOT required

You need four things:
- six group exports;
- a horse register with aliases;
- a fictional participant roster with approved roles;
- the name of the approver.

You do not need any of the following:
- **Ownership:** you don't need to provide ownership. Leave the `Ownership` sheet empty. Every potential charge is then recorded with "No owner account on record" and an unknown amount.
- **Charging rates:** you don't need to provide rates. Leave the `ChargeRules` sheet empty. Every amount is then "unknown" and is never valued.
- **Context days:** choose `0`.
- **Missing attachments:** these are accepted. Each one is listed as `missing` in the assessment export.

## 2. The six WhatsApp group ZIPs

Provide one ZIP per group. Each ZIP should contain:
- the WhatsApp "Export chat → Attach media" file, `_chat.txt` (or `<name>.txt`);
- any media that is still available, named exactly as `_chat.txt` refers to it. Photos may be `.jpg`, `.jpeg`, `.png`, `.webp` or `.heic`. Voice notes may be `.opus`, `.m4a`, `.mp3`, `.ogg`, `.aac` or `.wav`. Documents must be `.pdf`.

Choose the group name in the upload form. It must be one of the following, exactly as written:
- `Work`
- `Racing`
- `Horses for clipping`
- `Ted / Chiropractor`
- `Gallops and Entries`
- `H de B Travel`

(`Knockeen Accidents` is confidential and is not part of this dataset. Even if it were imported, it is never sent to AI and its text is never exported.)

Both iOS (`[24/10/2026, 08:15:02] Name: text`) and Android (`24/10/2026, 08:15 - Name: text`) line formats are accepted, with 12- or 24-hour times.

How the content is handled:

| Content | What happens |
|---|---|
| `<attached: x>` lines | Linked to the file in the ZIP |
| `<Media omitted>` / `image omitted` | Recorded as **missing** |
| Deleted messages | Kept and flagged |
| System lines | Ignored |

**Re-importing:** uploading the same ZIP again never duplicates messages. They are matched on group, time, author, text and position.

**Dataset type:** in the upload, set `dataset_class = anonymised_reviewed` and `dataset_review_ref = <the independent reviewer's approval reference>`. The upload is still treated as real data. It is refused unless:
- the security checkpoint is signed off and valid right now, and
- the uploader is signed in for real (not through preview auto-login).

## 3. Reference pack (one `.xlsx`; download the template from You → Historical replay)

| Sheet | Columns | Notes |
|---|---|---|
| Approval | approved_by, approved_at, notes | Required: the person approving this data |
| Horses | id, name, aliases | `id` is any unique code. `aliases` are comma-separated nicknames, exactly as written in the chats |
| Staff | whatsapp_name, name, role, grants | `whatsapp_name` exactly as shown in the export. `role` is one of: admin, trainer, accounts, barn_manager, racing_office, vet, hs_manager, yard_staff |
| Accounts | id, name | May be empty |
| Ownership | horse_id, account_id, share, from, to | **Leave empty.** Ownership is then unknown; nothing is invented |
| ChargeRules | code, unit_price, ... | **Leave empty.** Rates are then unknown; amounts stay unknown |

### Clinical authority
YardApp never infers clinical authority from a name.
- Only the `vet` and `trainer` roles can verify treatment.
- Anyone in the export who is not on the roster is imported as `unverified (not on the approved roster)` and has **no permissions**.
- A medical report from such a person stays "staff-reported, needs verification".

### Cross-group context and roles
When a message is interpreted, the AI receives:
- full detail for the message's own group;
- for other groups, **basic facts only**: the activity type, its status, its date and the horse names. It never sees another group's message text or attachments.

These basic facts are only included for horses the author may see.
- Roles `trainer`, `barn_manager`, `racing_office`, `vet`, `hs_manager`, `accounts` and `admin` see all horses.
- `yard_staff` see only the horses in their allocated barns. The replay register has no barns, so **a `yard_staff` author receives no cross-group facts**.

If the test is meant to measure cross-group matching for those people, give them the role that reflects their real authority, and state that in the Approval notes.

## 4. Security checkpoint (required before any upload)

Open You → Historical replay → Security checkpoint.

1. Run **Back up now**. This also tests a restore. Then wait for one nightly scheduled backup (03:15). Backups, scheduled backups and restore tests must be **less than 48 hours old**.
2. Every check must show ✓. Each check is labelled with how it was verified:
   - **setting present**: the configuration exists;
   - **tested just now**: it is executed each time the screen opens, and again before every real upload, run start and resume;
   - **recorded run**: evidence from a real backup or restore.
3. Confirm the six manual declarations, signed in for real on a phone. One of them is the yard's **own** data-protection decision. YardApp does not make that decision, and does not accept the risk on the yard's behalf.
4. Sign off with your full name.

The sign-off becomes **invalid automatically** if any security-relevant setting or security-critical code file changes afterwards. When that happens, it must be revalidated and signed again.

## 5. The first assessed run

1. Load the reference pack (Section 3).
2. Upload the six ZIPs (Section 2).
3. Choose the evaluated period:
   - stage `day`;
   - the representative date as both start and end;
   - context days `0`;
   - all six groups.
4. Press **Estimate**. Then approve a total **at or above the estimate**. The default routing is `advanced_only`: every message goes directly to the advanced model, which is the reference standard. About $0.05–0.10 per message is a conservative reference.
5. **Start.** Only one run can be active at a time.
   - **Order:** messages are processed one by one in original order. Each message sees only what had been reported before it.
   - **If a message fails:** a message that still fails after 3 attempts **pauses the run on that message**. Read the reason, then press **Resume**. Resume retries that message first, at its original time.
   - **If the budget runs out:** if the remaining approved budget can't cover the next AI request (conservative reservation), the run pauses **before** the request is sent.
   - **Costs shown:** the run shows estimated, reserved, calculated and billed cost. Billed cost is **not available**: it is an application-level control, not a provider-enforced billing limit.
6. When the run is **completed**, export **JSON** (schema `yardapp-replay-assessment-v2`) and **CSV**. Every selected source message is included, in original order, with:
   - a stable `source_message_id` and its position;
   - its group, and whether it is a context or evaluated message;
   - its processing status, and the reason for any skip or failure;
   - each attachment's status;
   - the extracted items, with the horses each one names and how each name was resolved;
   - the resulting operations, potential charges and clarification questions;
   - each AI request, with the model, routing, tokens and calculated cost.

   The CSV also has blank reviewer columns:
   - correct;
   - missed items;
   - incorrect items;
   - duplicates;
   - incorrect status;
   - incorrect horse;
   - unnecessary question;
   - notes.

   The 29 expected-result checks are **never** given to the AI. Compare them against the export independently.
7. **Historical Ask:** use **View replayed data**. In the banner, choose the historical date. "Today", "yesterday", "tomorrow" and "this week" are then resolved from that date, and nothing reported after that day is used. Write actions are hidden, and the server refuses them in any case.
8. **To repeat the run:** reset with `RESET REPLAY`. To remove everything: `DELETE HISTORICAL DATA`. Stored files can't be physically deleted by the app, so their paths are recorded for a platform deletion request.

## 6. Benchmark modes (only if requested; not run in this cycle)

`python scripts/benchmark.py extract --labels FILE.jsonl --tiers advanced_only,intelligent,routine_only`

This command must be run against the isolated test database. Routing for the app is set with config key `ai_routing`. The default is `advanced_only`. Change it only if independent results show comparable accuracy.
