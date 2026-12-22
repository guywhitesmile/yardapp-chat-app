| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| farrier | 0 professional sees own portal only | PASS | - | - | horse Blackwater Echo (barn A) |
| farrier | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| farrier | 2 instruction appears in open portal | PASS | - | - | portal latency 6.9s |
| farrier | 2b instruction visible in Henry/staff Dailies | PASS | 7.3 | 7.3 |  |
| farrier | 3-5 completion reaches Henry + staff Dailies (no refresh) | PASS | 10.1 | 9.6 | HTTP 200; looked for 'AUDIT T59483 notes' |
| farrier | 4b 'Done by' label shown | FAIL | - | - |  |
| farrier | 6 open horse page 'Recent activity' turns Done | PASS | 10.1 | - | result text on horse page=False; summary still says Requested=True |
| farrier | 7 Accounts: farrier never listed | PASS | - | - | sections mentioning horse: [] |
| farrier | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| farrier | C1 untick removes completion from Dailies | PASS | 6.8 | 6.8 | HTTP 200 |
| farrier | C2 re-tick with corrected text reaches Dailies | PASS | 2.8 | 2.8 | HTTP 200; inputs after untick=1 |
| farrier | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=0, done events=2 |
| clipping | 0 professional sees own portal only | PASS | - | - | horse Blackwater Legend (barn A) |
| clipping | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| clipping | 2 instruction appears in open portal | PASS | - | - | portal latency 6.8s |
| clipping | 2b instruction visible in Henry/staff Dailies | PASS | 7.2 | 7.6 |  |
| clipping | 3-5 completion reaches Henry + staff Dailies (no refresh) | PASS | 9.6 | 9.6 | HTTP 200; looked for 'AUDIT T59518 notes' |
| clipping | 4b 'Done by' label shown | FAIL | - | - |  |
| clipping | 6 open horse page 'Recent activity' turns Done | PASS | 9.7 | - | result text on horse page=False; summary still says Requested=False |
| clipping | 7 Accounts: evidence, no invented price | PASS | - | - | sections ['clipping'], amounts [None] |
| clipping | 7b open Accounts-by-day screen shows it | PASS | 9.7 | - | open sections ['acct-toggle-treatments', 'acct-toggle-veterinary', 'acct-toggle-clipping', 'acct-toggle-chiropractor', 'acct-toggle-physio', 'acct-toggle-racing_transport'] |
| clipping | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| clipping | C1 untick removes completion from Dailies | PASS | 6.4 | 6.4 | HTTP 200 |
| clipping | C2 re-tick with corrected text reaches Dailies | PASS | 3.4 | 3.4 | HTTP 200; inputs after untick=1 |
| clipping | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=1, done events=2 |