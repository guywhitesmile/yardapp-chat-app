| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| chiropractor | 0 professional sees own portal only | PASS | - | - | horse Blackwater Rocket (barn A) |
| chiropractor | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| chiropractor | 2 instruction appears in open portal | PASS | - | - | portal latency 6.4s |
| chiropractor | 2b instruction visible in Henry/staff Dailies | PASS | 7.2 | 6.4 |  |
| chiropractor | 3-5 completion reaches Henry + staff Dailies (no refresh) | PASS | 9.6 | 8.8 | HTTP 200; looked for 'AUDIT T59560 result' |
| chiropractor | 4b 'Done by' label shown | PASS | - | - |  |
| chiropractor | 6 open horse page 'Recent activity' turns Done | PASS | 9.7 | - | result text on horse page=False; summary still says Requested=False |
| chiropractor | 7 Accounts: evidence, no invented price | PASS | - | - | sections ['chiropractor'], amounts [None] |
| chiropractor | 7b open Accounts-by-day screen shows it | PASS | 9.7 | - | open sections ['acct-toggle-treatments', 'acct-toggle-veterinary', 'acct-toggle-clipping', 'acct-toggle-chiropractor', 'acct-toggle-physio', 'acct-toggle-racing_transport'] |
| chiropractor | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| chiropractor | C1 untick removes completion from Dailies | PASS | 6.8 | 6.4 | HTTP 200 |
| chiropractor | C2 re-tick with corrected text reaches Dailies | PASS | 3.2 | 2.0 | HTTP 200; inputs after untick=2 |
| chiropractor | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=1, done events=2 |
| physio | 0 professional sees own portal only | PASS | - | - | horse Blackwater Spirit (barn A) |
| physio | 1 Henry structured instruction (Work chat API, same call as UI) | PASS | - | - | HTTP 200 |
| physio | 2 instruction appears in open portal | PASS | - | - | portal latency 7.2s |
| physio | 2b instruction visible in Henry/staff Dailies | PASS | 7.6 | 7.6 |  |
| physio | 3-5 completion reaches Henry + staff Dailies (no refresh) | PASS | 9.6 | 9.6 | HTTP 200; looked for 'AUDIT T59595 result' |
| physio | 4b 'Done by' label shown | PASS | - | - |  |
| physio | 6 open horse page 'Recent activity' turns Done | PASS | 9.7 | - | result text on horse page=False; summary still says Requested=False |
| physio | 7 Accounts: evidence, no invented price | PASS | - | - | sections ['physio'], amounts [None] |
| physio | 7b open Accounts-by-day screen shows it | PASS | 9.7 | - | open sections ['acct-toggle-treatments', 'acct-toggle-veterinary', 'acct-toggle-clipping', 'acct-toggle-chiropractor', 'acct-toggle-physio', 'acct-toggle-racing_transport'] |
| physio | 8 no duplicates | PASS | - | - | plans=1 dailies rows=1 portal rows=1 |
| physio | C1 untick removes completion from Dailies | PASS | 6.8 | 6.8 | HTTP 200 |
| physio | C2 re-tick with corrected text reaches Dailies | PASS | 2.8 | 2.8 | HTTP 200; inputs after untick=2 |
| physio | C3 after untick/re-tick: one accounts row | PASS | - | - | accounts rows=1, done events=2 |