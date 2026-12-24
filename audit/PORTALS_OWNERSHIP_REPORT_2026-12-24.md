# YardApp — Supplier portal consistency and HRI owner connection (2026-12-24)

Base reviewed: `46b05b32`. **Not published.** Save with "Save to GitHub" → branch `23rd-dec`.
Screenshots (fictional data, 390 px and 360 px wide): `audit/evidence-2026-12-24/`, made with `audit/evidence_portals_owners.py`.

## 1. Why Fethard showed "No owner on record for this date" (live data, read-only)
- **Production:** exactly one Fethard trip on 23 Dec, with no duplicates.
- **HRI links:** both horses are linked to the correct HRI identities.
  - Minella Machine: HRI 1205592, owner **Robcour**, verified.
  - Akenathon (FR): HRI 1202192, owner **Anthony N. Durkan**, verified.
- **Cause:** Daily Accounts read owners only from the dated `horse_owners` table, joined to `accounts`. In production both tables are **empty** (0 rows). The HRI sync wrote the owner name onto the horse record only and never connected it to Accounts. It also discarded the matched owner account number.
- **Duplicate horse:** an archived test horse called "Minella Machine" (no HRI ID) exists, but it is not linked to anything and was not the cause.
- **HRI access:** a live read-only HRI sync ran in the preview with the existing credentials. It succeeded: 158 horses, 148 with a verified owner. It returned Robcour **18WX1** and Anthony N. Durkan **22FB4**.
- **Still to confirm:** the corrected Fethard card **in production** can only be confirmed after publishing. On first start the app builds dated owner observations from the stored production snapshots. Nothing is created on the trip, and nothing is charged.

## 2. HRI owner fix (existing integration reused; no new integration or credentials)
- **Matching:** `hri_matching.py` now keeps `owner_account`, `owner_verified` and `owner_review_reason`. Owner verification is **separate from racing colours**, so an owner is verified even without registered colours. The existing safeguards are unchanged: ambiguous names and an ID that conflicts with the name are never matched.
- **Dated observations:** each sync records one owner observation per horse, date and owner, with HRI ID, account, verification, date and source. Earlier observations are never changed, so owner changes and departed horses keep their history. Stored snapshots were backfilled: 477 rows from 12, 22 and 23 Dec.
- **HRI placeholder text** ("Owner not Registered", "Owner Type unavailable until horse named") is never shown as an owner.
- **Resolver (`ownership.py`):** used by Accounts and the new `GET /api/horses/{id}/ownership`, for Accounts users only. It keeps these apart:
  1. HRI owner identity and account;
  2. the observation on that date: seen that day, last seen before it, or labelled "current HRI owner · not confirmed for this date" when only a later one exists;
  3. verified dated shares (`horse_owners`), which are the only basis for allocation;
  4. Yardman account mapping.
- **Nothing invented:** no shares or Yardman mappings are created.
  - If the HRI owner is known but has no verified shares, Accounts shows "Owner: [name] · HRI" and "Yardman account mapping required".
  - "No owner on record" now appears only when there is truly no evidence.
- **Account numbers for older dates:** these are filled from any sync that matched the same owner. The account identifies the owner, not the date.
- **Coverage:** applied to Treatments & Medication, Veterinary, Clipping, Chiropractor, Physio, Racing and Custom Transport. Farrier stays non-chargeable. Charging rules and amounts are unchanged.

## 3. Daily Accounts presentation (your mockup)
- **Trip cards:** one card per trip or lorry, even when going to the same place. Each card has:
  - the destination as the heading, with "Own trip · Non-racing" or "Racing" (and the lorry number);
  - mileage in its own box;
  - one amber notice covering the price/rule and any allocation gap, not repeated per horse;
  - "Horses travelled · N", with each horse's owner under its name and weight on the right;
  - Driver and Staff boxes.
- **Other sections:** Veterinary, Clipping, Chiropractor and Physio use the same card style. Treatments shows the owner for each horse.
- **Charging notes:** the explanation is now in a collapsible "Accounts charging notes" section.

## 4. Supplier portals (Henry's Dailies components reused)
- **Vet:** two tabs.
  - **Veterinary Work:** To do / Results awaited / Done counts. One colour-coded expandable card per Vet Board procedure, each split into To do, Results awaited, Done and Moved or cancelled. The completion tick, results, notes, results-pending and three-dot reschedule/cancel controls are unchanged. Cards open automatically when work is outstanding, so there are no extra taps.
  - **Treatments & Medication:** Henry's own component, read-only. Peptizole, Antepsin, antibiotics and other medication each show Starters, Continuers and Finishers with horse counts, opening in place. Vet permissions are unchanged; ticks are disabled, and the server still refuses writes (verified 403).
- **Farrier, Chiropractor and Physio:** one work card each with To do and Done. **Clipping** is grouped by clip type. Last-seen dates, clip types, results and notes are kept.
- **Transport:** "Racing trips" and "Own trips" sections with counts. Own trips have their own colour, and horse names wrap at 360 px. All ticks, weights, mileage, lorries, completion, and horse/staff search are kept.

## 5. Tests
- **Isolated regression:** **449 passed, 0 failed**. This includes the independent post-corrections, intelligence, 239-case matrix and edge-case suites, plus the new `test_phase11.py` (ownership).
  - The new tests cover: account kept; owner verified without colours; ambiguity safeguards; Fethard-style trip with known owners and no invented shares; later-observation-only label; owner change history; verified shares deciding billing; placeholders never shown; observations never overwritten.
- **Independent browser/API test (iteration 55):** no UI or functional bugs found. Its 2 ownership expectations about account numbers on 23 Dec now pass (10/10).
- **Not run:** your `test_independent_hri_accounts.py` was not supplied, so it was not run.
- **Not testable in the preview:** the populated portal layouts, because the preview has no supplier work on those days. They were verified on fictional data in the screenshots.
- **Unchanged:** scheduled jobs, yard clock, backups, AI reviews and notifications.

## 6. Distances in kilometres (added later the same day)
All distances are recorded and shown in km: racecourse distances, the standard there-and-back figure, the driver's total trip, the new-trip form, Dailies, portals, Accounts and horse history. Figures entered as miles before the change are converted when read (100 miles → 160.9 km); the original miles entries stay unchanged in the records. An older app version on a phone that still sends miles is converted too. Isolated regression: 450 passed, 0 failed.

## 7. Open points
- The portals remember the last day viewed, as Henry's Dailies do. A supplier opening the app the next morning may land on the previous day.
- Physical iPhone and Android checks are still outstanding.
