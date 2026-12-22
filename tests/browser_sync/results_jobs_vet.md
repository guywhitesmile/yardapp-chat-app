| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| vet | 0 professional sees own portal only | PASS | - | - | horse Blackwater Whisper (barn A) |
| vet | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| vet | 2 instruction appears in open portal | PASS | - | - | portal latency 6.4s |
| vet | 2b instruction visible in Henry/staff Dailies | PASS | 7.6 | 6.4 |  |
| vet | 3a 'Performed — results pending' state reaches Dailies | PASS | 10.0 | 10.0 | HTTP 200 |
| vet | 3a pending notes shown (portal / Dailies) | PASS | - | - | portal=True henry=True staff=True |
| vet | 3b tick blocked without result | PASS | - | - |  |
| vet | 3-5 completion reaches Henry + staff Dailies (no refresh) | PASS | 6.4 | 6.8 | HTTP 200; looked for 'AUDIT T59636 result' |
| vet | 6 open horse page 'Recent activity' turns Done | PASS | 9.7 | - | result text on horse page=False; summary still says Requested=True |
| vet | 7 Accounts: evidence, no invented price | PASS | - | - | sections ['veterinary'], amounts [None] |
| vet | 7b open Accounts-by-day screen shows it | PASS | 9.7 | - | open sections ['acct-toggle-treatments', 'acct-toggle-veterinary', 'acct-toggle-clipping', 'acct-toggle-chiropractor', 'acct-toggle-physio', 'acct-toggle-racing_transport'] |
| vet | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| vet | C1 untick removes completion from Dailies | PASS | 10.1 | 10.1 | HTTP 200 |
| vet | C2 re-tick with corrected text reaches Dailies | PASS | 9.7 | 9.6 | HTTP 200; inputs after untick=2 |
| vet | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=1, done events=2 |