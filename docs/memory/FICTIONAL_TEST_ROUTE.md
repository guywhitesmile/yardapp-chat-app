# YardApp: independent fictional test route (approved 2026-12-05)

## What it is
In **You → Historical replay**, there is a switch with two routes:

| | Historical replay (real data) | Independent fictional test (this route) |
|---|---|---|
| Database | `…_replay` | **`…_fictionaltest`**, separate from the demonstration database (`…`), the replay database and future production |
| Requirements before upload and processing | The full security checkpoint and a real sign-in | **A genuine administrator sign-in**, plus a recorded **fictional-dataset declaration**: the approver's full name, the independent dataset review reference, and two confirmations ("fully fictional"; "no real personal or confidential information"). The security checkpoint and the GDPR and production declarations are **not** used. |
| Preview auto-login | Refused | Refused |
| Genuine or merely pseudonymised data | Allowed only here, behind the full checkpoint | **Must not be uploaded** on this route |

### What stays the same on both routes
- Confidentiality: Knockeen Accidents is never sent to the AI and never exported.
- Group and horse permissions.
- Strictly sequential processing, pausing on a failed message.
- The budget is checked before every AI request.
- The assessment export covers every selected message.
- Read-only viewing.
- No notifications, no Yardman writes, no Accounts exports, no chat writes. Only the test controls and Ask are accepted.
- AI routing is **advanced_only** by default.

### Labels
- Imports, the reference pack and runs are recorded as `data_class: fictional_test`, linked to the declaration.
- Export file names start with `FICTIONAL_TEST_`.
- The JSON export carries `"data_class": "fictional_test"` and the label "FICTIONAL TEST DATA".
- Every CSV row's first column is `FICTIONAL TEST DATA`.
- The viewing banner reads "FICTIONAL TEST DATA (read-only)".

### Availability
The route exists only in the preview environment. Production builds refuse environment switching, so it isn't available there.

**This route relies on the declaration being true.** If real data were wrongly declared fictional, it would skip the GDPR and production declarations. That responsibility rests with the named approver and the independent reviewer.

## Exact steps for your dataset

### 1. Prepare the files
- **Group exports:** six WhatsApp-format ZIPs, one per group, each containing `_chat.txt` plus any media.
  - Group names, exactly as written: `Work`, `Racing`, `Horses for clipping`, `Ted / Chiropractor`, `Gallops and Entries`, `H de B Travel`.
  - Missing media is allowed and is listed as missing.
- **Reference pack:** the `.xlsx` template you downloaded.
  - Fill in **Approval** (`approved_by`), **Horses** (`id`, `name`, `aliases`) and **Staff** (`whatsapp_name`, `name`, `role`).
  - Roles: admin, trainer, accounts, barn_manager, racing_office, vet, hs_manager or yard_staff.
  - **Leave Accounts, Ownership and ChargeRules empty.** Charges are then captured with the amount unknown and no owner account.
  - Anyone not on the roster is imported as `unverified`, with no permissions. Clinical authority is never inferred from a name.
  - `yard_staff` with no barns receive no facts from other groups. Use the roles that reflect each person's real authority.

### 2. Sign in for real
1. In the preview, open **You → Historical replay** and choose **Independent fictional test**.
2. The preview session is refused. Tap **Sign in with my administrator account**.
3. Sign in with your own administrator email and the code sent to it.
4. Tap **Leave replay view**, which returns you to Historical replay. Choose **Independent fictional test** again if needed. The page now opens, showing the database `…_fictionaltest`.

### 3. Record the declaration
In **Fictional dataset declaration**:
1. Enter the approver's full name and the independent review reference.
2. Tick both statements.
3. Tap **Record declaration**.

### 4. Load the reference pack
In **1 · Setup**, choose your `.xlsx` and load it.

### 5. Upload the six ZIPs
Upload them one at a time, picking the matching group each time. Re-uploading the same file never duplicates messages.

### 6. Plan the run
- Stage `day`.
- Start = end = your test date.
- Context days `0`.
- All six groups.

Tap **Estimate**, then approve a total at or above the estimate. About $0.05–0.10 per message on the advanced model is a conservative reference. Your roughly 61 messages should come to about $3–6 (not a quote).

### 7. Start the run
- Messages are processed one by one in original order. Each message sees only what had been reported before it.
- If a message still fails after 3 attempts, the run pauses on it. Read the reason and tap **Resume**, which retries that message first.
- If the remaining approved budget can't cover the next request, the run pauses before sending it.

### 8. Review the results
When the run is **completed**:
1. Export the **JSON** and **CSV** files (`FICTIONAL_TEST_…`).
2. Compare them independently with your 29 expected-result checks. Those checks are never shown to the AI.
3. Use the reviewer columns: correct, missed, incorrect, duplicates, wrong status, wrong horse, unnecessary question, notes.

### 9. Look around the results
Tap **View the fictional test yard** to see Chats, Dailies, Horses, Accounts and Ask, read-only. In the banner, pick the historical date: "today", "yesterday" and "this week" in Ask are then resolved from that date.

### 10. Repeat or remove
- To run again: **Reset**, typing `RESET REPLAY`.
- To remove everything, including the declaration: `DELETE HISTORICAL DATA`.

## Scheduled backup labelling (corrected)
- **What counts:** only a call to the backup job that arrives between **03:15 and 04:15 Dublin time** counts as the scheduled overnight backup. A call at any other time, such as a manual trigger of the same job, is recorded as `out_of_schedule_call` and is **not counted**.
- **Old records relabelled:** the runs of 4 December (20:xx–22:xx UTC) were triggered manually. They have been relabelled `out_of_schedule_call`.
- **Current status:** the checkpoint now shows "Last scheduled overnight backup (03:15 Dublin): none recorded yet", together with the last out-of-schedule run, which isn't counted.
- **Not yet proven:** no overnight run has been recorded so far, because the preview was likely asleep at 03:15. Whether the scheduled job executes is still to be confirmed.
- **The fictional route doesn't depend on backups:** it doesn't use the checkpoint, so backups are not a prerequisite.
