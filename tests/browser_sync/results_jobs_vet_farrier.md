| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| vet | 0 professional sees own portal only | PASS | - | - | horse Ballyduff Quest (barn A) |
| vet | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| vet | 2 instruction appears in open portal | PASS | - | - | portal latency 9.6s |
| vet | 2b instruction visible in Henry/staff Dailies | PASS | 9.7 | 9.7 |  |
| vet | 3a 'Performed — results pending' state reaches Dailies | PASS | 9.2 | 9.7 | HTTP 200 |
| vet | 3a pending notes shown (portal / Dailies) | FAIL | - | - | portal=True henry=False staff=False |
| vet | 3b tick blocked without result | PASS | - | - |  |
| vet | 3-5 completion reaches Henry + staff Dailies (no refresh) | PASS | 3.2 | 3.2 | HTTP 200; looked for 'AUDIT T59248 result' |
| vet | 6 open horse page 'Recent activity' turns Done | PASS | 5.6 | - | result text on horse page=False; summary still says Requested=True |
| vet | 7 Accounts: evidence, no invented price | PASS | - | - | sections ['veterinary'], amounts [None] |
| vet | 7b open Accounts-by-day screen shows it | FAIL | - | - |  |
| vet | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| vet | C1 untick removes completion from Dailies | PASS | 0.4 | 1.2 | HTTP 200 |
| vet | C2 re-tick with corrected text reaches Dailies | PASS | 9.2 | 10.0 | HTTP 200; inputs after untick=2 |
| vet | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=1, done events=2 |
| farrier | 0 professional sees own portal only | PASS | - | - | horse Ballyduff Valley (barn A) |
| farrier | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| farrier | 2 instruction appears in open portal | PASS | - | - | portal latency 9.2s |
| farrier | 2b instruction visible in Henry/staff Dailies | FAIL | - | 9.2 |  |
| farrier | 3-5 completion reaches Henry + staff Dailies (no refresh) | FAIL | - | 7.6 | HTTP 200; looked for 'AUDIT T59330 notes' |
| farrier | 4b 'Done by' label shown | FAIL | - | - |  |
| farrier | 6 open horse page 'Recent activity' turns Done | FAIL | - | - | result text on horse page=False; summary still says Requested=True |
| farrier | 7 Accounts: farrier never listed | PASS | - | - | sections mentioning horse: [] |
| farrier | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| farrier | C1 untick removes completion from Dailies | PASS | 0.0 | 5.2 | HTTP 200 |
| farrier | C2 re-tick with corrected text reaches Dailies | FAIL | - | 2.0 | HTTP 200; inputs after untick=1 |
| farrier | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=0, done events=2 |