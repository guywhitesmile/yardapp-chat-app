# Area G: horse history completeness (2026-12-22)

Horse: **Minella Machine** (`b0f8a42b-f11f-40a1-8f48-bb42c94e3065`, barn A, fixture). Scripts: `horse_history.py` (builds the records through the same APIs the chat/portal UIs call, then captures the horse page as Henry, 390px) and `horse_history_meds.py` (an Antepsin course 20–21 Dec that has ended, with both days confirmed by demo_barn_a).

## What was recorded (all HTTP 200, tag G63570 / G63579)
| item | how | by |
|---|---|---|
| Temperature 38.2 | structured Temperatures | demo_barn_a (Siobhán Byrne) |
| Weight 493 kg | structured Weights, Record weight | demo_barn_a |
| Feeding observation | structured "Left their oats behind" + note | demo_barn_a |
| Trot-up result Sound | structured Trot-up, Result | Henry |
| Vet Bloods | Henry vet_board Requested, then vet portal done with result "CK normal" + notes | audit_visiting_vet |
| Farrier front shoes / Hunter clip / chiropractor / physio | Henry Requested, then each portal done with notes | audit_farrier / clipper / chiropractor / physio |
| Racing trip Thurles | declaration + Going Racing, driver ticked "went" | audit_driver |
| Custom trip "AUDIT G63579 Vet clinic" | driver custom trip, ticked went, completed | audit_driver |
| Medication (already there) | Phenylbutazone 21–23 Dec (seed, by vet): 21 Dec given, 21 Dec refused | demo_staff_a (Aoife Murphy) |
| Medication course that has ended | Antepsin 20–21 Dec, both days confirmed, 1 tube | Henry instructs, demo_barn_a confirms |

## What Henry's horse page shows
**Overview cards:** Temperature 38.2°C · Weight 493 kg · Medication "Phenylbutazone (synthetic), last day 23 Dec" · Feeding "Left their oats behind". All correct. Nothing about administrations.

**Horse record section cards:**
- Medication (2): "Phenylbutazone (synthetic) · last day 23 Dec"
- Veterinary (2): **"Bloods · Bloods · Requested · 22/12"**. The procedure name appears twice and it still says Requested after the vet finished the job.
- Health & Monitoring (4): "38.2° · Tue, 22 Dec, 18:19". The count is correct (2 temperatures, 1 weight, 1 feeding).
- Training & Exercise (2): "Trot-up · Result · Sound · 22/12". OK.
- Horse Care (6): "Physio". There are 6 items for 4 jobs (see duplicates below).
- Racing & Travel: **"Nothing recorded yet"**

**Recent activity (5 shown):** Antepsin (Sun 20 Dec, *Instruction*) · Physio Done · Chiropractor Done · Hunter clip Done · Front shoes Done. None of the administrations (Antepsin given ×2, Phenylbutazone given/refused) appear. Temperature, weight, feeding and trot-up do not appear either, because Recent activity lists operations only.

**Sections:**
- Medication: CURRENT is Phenylbutazone "active" with no record of any dose given or refused. PREVIOUS is Antepsin with the pill **"Treatment scheduled"**, although its last day was yesterday. The course log is correct ("2/2 confirmed · instructed by Henry", and each day "Administration confirmed · 1 tube · Siobhán Byrne 18:21").
- Health: 2 temperatures with a chart, weight 493.0 kg, and the feeding observation with its note. Correct.
- Veterinary: "Bloods · Requested · 22/12 · Henry · *Instruction*" and then a separate "Bloods · Done". **The result text "CK normal" is not shown, either here or in the Bloods op sheet** (the sheet shows Done, the vet's name, the original message and the history, but no result and no notes). The sheet also says "Checked: Reported by staff — not verified" for a job the vet completed in their own portal.
- Training: Trot-up result Sound (Henry), plus the seeded "Trot up … Wed 23 Dec 16:00" instruction. OK.
- Horse Care: the structured rows "Clipping · Needs clipping · Instruction" and "Farrier / Feet · Front shoes · Requested · Instruction" stay as they are after completion, and the 4 Done rows (Physio, Chiropractor, Hunter clip, Front shoes) are listed underneath, so the same job appears twice. No structured row is shown for the chiropractor or physio requests, which is inconsistent with farrier and clipping. The Done rows show only a date, not who did the work.
- Racing & Travel: **"Nothing recorded from the chats yet."**
- Full history: everything is here, with the correct people: "Travelled to Thurles — confirmed by Lorry Driver", "Travelled to … Vet clinic", "Trip … completed", "Vet work done: Bloods — result: … CK normal — notes …", the farrier, clipper, chiropractor and physio work done with notes, "Antepsin given (1 tube) — confirmed by Siobhán Byrne (day 1/2, 2/2)", and "Phenylbutazone … given Mon 21 Dec 07:30 Aoife Murphy".

## The 4 claims
1. **CONFIRMED.** The Veterinary card summary reads "Bloods · Bloods · Requested · 22/12" after the vet portal marked the job done. The structured row in the Veterinary and Horse Care sections also still says Requested / Instruction, so the same applies to farrier and clipping. The cause is `latestOp()` in HorseDetail.jsx:46: it prefers the newest structured entry and prints `values.procedure` followed by `formSummary` (which repeats the procedure and shows the original status).
2. **CONFIRMED, with one exception.** The vet result is missing from the overview, the Veterinary section and the op sheet. It appears only in Full history, as a text line.
3. **CONFIRMED.** Neither the racing trip (ticked went) nor the custom trip appears in Racing & Travel; the count is 0 and it says "Nothing recorded yet". Both are in Full history. Racing counts only `by.racing` ops, `h.movements` and `next_race`, and transport-portal ticks do not create any of those.
4. **CONFIRMED.** (a) No administration is shown in the overview or in Recent activity; Recent activity shows the Antepsin course only as an "Instruction". (b) The Antepsin course ended on 21 Dec but still shows "Treatment scheduled" under PREVIOUS (`course_log.status` is "scheduled"). Also, the Medication section shows no given or refused dose for the Phenylbutazone (vet) course. Doses appear only in Full history.

## Other problems found
- Wrong date/time: confirming a past day (20 Dec) records `administered_at` as the time of recording (22 Dec 18:21). The course log shows "Siobhán Byrne 18:21" against 20 Dec, and Full history dates both Antepsin doses Tue 22 Dec. The seeded "refused" dose for 21 Dec is shown in history as Tue 22 Dec 16:59.
- Contradiction: Full history says "Instruction (draft): Phenylbutazone" (recorded by the vet), while the Medication section shows the same course as "active".
- Duplicates: Veterinary has 2 items for 1 procedure, and Horse Care has 6 for 4 jobs (each request row and its Done row).
- Minor: Full history writes "Temperature 38.2C" without the degree sign.
- Responsible users were otherwise correct wherever they were shown (Henry for requests, each professional for their own work, the driver for trips, Siobhán Byrne and Aoife Murphy for doses).
