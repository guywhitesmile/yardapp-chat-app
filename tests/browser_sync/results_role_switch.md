# Area B role/account switch (2026-12-22)

| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| B | B1 vet types unsaved result (draft kept locally) | PASS | - | - | draft keys ['ya_draft:audit_visiting_vet:visiting_vet:vet:2026-12-22:op_plans_72238db5-94d6-4653-a8ba-8158f97268e9'] |
| B | B2 same context -> farrier: only farrier portal, no vet data/draft | PASS | - | - | farrier-portal=1 vet-portal=0 draft visible=False; vet draft keys left in storage=[] |
| B | B2b farrier deep-links /portal/vet | PASS | - | - | url=/portal/vet; vet-portal=0 |
| B | B3 -> demo_staff_a: no portal, no draft, no Accounts | PASS | - | - | portals=[]; 'Accounts' in page=False |
| B | B3b staff_a deep-links /accounts/day | PASS | - | - | API 403; page text ''You\nAccounts\nTuesday, 22 December\nToday\nNot allowed\n34\nChats\nDailies\nHorses\nYou'' |
| B | B4 queued offline msg of barn_a is NOT sent as staff_a after account switch | FAIL | - | - | queued=True; after switch: DB author=demo_staff_a; still in outbox=False |
| B | B5 live role change clipper->farrier | PASS | - | - | PATCH 200; before=['clipping-portal'] after 20s idle=['clipping-portal'] after refocus=['clipping-portal'] after reload=['farrier-portal'] |
| B | B6 revoke -> next API 403 'Account revoked', UI blocks | FAIL | - | - | API 403 {"detail":"Account revoked"}; open page after 16s still shows portal=True; after reload ''YardApp\nHenry de Bromhead Racing\nPhysio Dailies\nTuesday, 22 December\nToday\nAccount revoked\n\n1/1 done\n\nBlackwater Spirit\n'' |
| B | B7 restore | PASS | - | - | after restore API 200 |

RCA B4 (outbox leak across accounts, HIGH): barn_a queued an offline chat message; after the same phone switched to demo_staff_a the message was posted with author demo_staff_a.
 - frontend/src/App.js:123-127 (user-switch branch) clears ya_(snap|cache|last|me|draft) but NOT ya_outbox, then location.replace('/').
 - frontend/src/lib/api.js:163 skips foreign items only when `owner` is already set; on app start the outbox flushes (online/wake) before /me -> setOwner, so owner=null and the item is sent with the new user's credentials.
RCA B6 (revoked user still sees cached data, MEDIUM): after revoke + reload the physio portal still renders cached rows (horse names, 1/1 done) with an 'Account revoked' line; the already-open page kept showing the portal (no block) for 16 s+.
B5: role change is only picked up on full reload; 20 s idle + visibility/focus kept the old clipping portal.
