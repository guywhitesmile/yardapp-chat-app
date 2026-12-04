# Outstanding work

## 1. External integrations
| Integration | Current state | Needed |
|---|---|---|
| WhatsApp | Offline text-export replay only | Real exports for the one-day replay plus an independent review; any live or shadow feed (WhatsApp Business API or a bridge) is not designed or approved |
| Yardman | **MOCK adapter** (mock transactions, mock sync, simulated timeouts); CSV export and CSV transaction import | Confirm whether Yardman has an API; real connector, reconciliation and posting rules; owner/account mapping |
| Email (invoice inbox) | Webhook endpoint `/api/invoices/inbound` with shared-secret header; no provider | Mail provider or connector (e.g. Gmail/Outlook), deliverability and parsing tests |
| Push notifications | VAPID Web Push implemented; **off** in preview | Real-device tests on iOS (installed PWA) and Android; decide the notification policy for V1 |
| Clerk authentication | Integrated; bypassed in preview | Production verification, session lifetime policy (Clerk dashboard), MFA, staff onboarding and approval flow |
| Object storage | Integrated | End-to-end media tests (photo/voice/doc upload, view, AI from photo) |
| LLM / STT | Claude Opus 5.5 and whisper-1 via Emergent key | Cost monitoring, rate limits, an outage policy, evaluation on real yard language (Irish idiom, nicknames, misspellings) |

## 2. Technical limitations
- MongoDB without transactions: multi-step writes can partially fail.
- No stored-document schemas or models; shapes are implicit in code.
- AI runs as in-process background tasks with no durable queue or retry for extraction.
- LLM output is non-deterministic: no temperature control, no evaluation harness beyond the replay scorer.
- The confidence score is self-reported by the model and uncalibrated (single 0.6 threshold).
- Horse identification is string-based (exact/alias, fuzzy only suggests); there is no learning from corrections.
- Open-activity context is limited to the same channel or author, with up to 20 items; clarifications to the same channel, last 7 days.
- Dailies and timelines rely on several overlapping stores (`events`, `plans`, `service_requests`, `observations`, `treatment_instructions`), which leads to inconsistent status display (B3).
- Desktop has no dedicated layout; date inputs are native.
- Offline support is limited to a client-side send queue; there is no offline data sync or conflict review UI.

## 3. Known architectural weaknesses
1. **Two parallel models of "work":** the formal task engine (disabled) and V1 activities (`plans`) coexist. The code paths branch on `tasks_enabled()` in many modules (ai, ask, treatments, ops, notify), which raises maintenance and regression risk.
2. **Events are append-only snapshots,** not projections. An earlier event's status is not updated when the underlying record changes.
3. **Ask YardApp is intent-routed:** each intent queries specific collections, so data stored elsewhere (e.g. service completions) is invisible to some intents (B2).
4. **Security relies on one environment check** (Clerk key prefix) for the preview bypass. The destructive reset script has no environment guard.
5. **LLM prompts contain the whole register and staff list,** with no per-user minimisation.
6. **Replay writes into the same preview database** the user tests in. Isolation is by batch tag, not by a separate database.

## 4. Features requiring further development
- Fix B1 (re-time existing replay records or re-run the replay) and B2 (Ask over service records); then reconcile the timeline status display (B3).
- Cross-group linking of follow-ups.
- Asking for `times_local` and `prescriber` conversationally so clarified medication can be activated (B5).
- A review workflow for replay-discovered horses before they are matchable (B7).
- Use of `financial_evidence` in Accounts (e.g. a quoted vet price shown next to the potential charge).
- Independent replay evaluation on real exports (one day, all 7 groups, with media) before any wider archive processing.
- Production readiness: deployment, a backup/restore drill, monitoring, MFA, privacy/GDPR review (staff and owner data, LLM processing), role and rate confirmation with the yard.
- Formal staff task management remains disabled; re-enabling it would need a product decision and a re-test of the 9 skipped task tests.
