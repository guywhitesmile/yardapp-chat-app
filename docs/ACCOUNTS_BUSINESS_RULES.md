# Accounts business rules and legacy billing retirement (2026-12-21)

## One Accounts system
The day-by-day Accounts (`GET /api/accounts/day`, You → Accounts) is the only Accounts system. It reads operational records only:
- `administrations`
- portal ticks: `vet_jobs` and `clipping_jobs`
- `transport_trips` and `transport_journeys`
- `horse_owners` and `accounts`

No code path creates billing records any more. The following were deleted from the source:
- backend `accounts.py`, `invoices.py` and `finance.py`
- the frontend pages Accounts, AccountsDaily, ChargeDetail and Invoices, and the ChargeRow component
- the `/accounts`, `/dailies/accounts`, `/dailies/charges/:id` and `/invoices` routes
- the old Dailies Accounts card and the Ask "charges" lookup on legacy data

The routes now return 404. Operational records were not touched: messages, administrations, vet, transport and service records, horses and owners.

## Confirmed rules
| Activity | Accounts treatment |
|---|---|
| Peptizole, Antepsin | Charged on confirmed tubes × agreed price (€18 / €6.25 per tube). A confirmation without a tube count shows "Tubes not recorded" and no amount. |
| Farrier | Never an owner charge. It shows in Dailies, the Farrier Portal and horse history only. This applies to structured input, portal ticks and intelligence suggestions alike. |
| Temperatures, weights, feeding, trot-ups | Operational only; never in Accounts. |
| Racing / Transport | Appears only when the driver confirms at least one horse travelled. Staff, driver, mileage (taken when the trip is first confirmed), weights and HRI result belong to the trip. The charging formula is **to be agreed with Henry**: no amount is shown. |
| Vet work, clipping, antibiotics, other medication, bandages, poultices, supplies | Evidence is kept, marked "rule to be agreed"; no amount. |

## Ownership on the activity date
Owners come from `horse_owners` rows valid on the activity date (`from` ≤ day ≤ `to`), never from today's HRI owner. Each horse row carries `allocation`:
- `complete` means the shares add up to 100% and every owner has a Yardman account reference.
- Otherwise it is `unresolved`, with the reason, and the activity is kept.

## Legacy data migration
`scripts/migrate_retire_legacy_billing.py` handles the old billing data. Its default is a dry run.
- With `--apply --confirm-db=<DB>` it first backs up to `backups/legacy_billing_<db>_<time>/` as JSON, then removes:
  - charge candidates that never reached a financial decision (potential, pending, needs information, deferred, queried, rejected)
  - the empty legacy rule, export and mock-Yardman collections
- It never removes:
  - approved, exported, posted or reconciled charges
  - `invoices` and `invoice_lines`
- Rollback: `--restore <backup dir> --confirm-db=<DB>` puts every backed-up row back. Restoring the old screens means checking out the earlier commit.

Preview database result (2026-12-22):
- 16 charge candidates removed. All were "potential" or "needs information" with no amount, created from test chat messages.
- 0 financial records kept, because none existed.
- 2 invoice documents kept.

The production database has **not** been migrated. Run the dry run there first and review the report.
