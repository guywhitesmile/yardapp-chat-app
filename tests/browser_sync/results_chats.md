# Area D chats (2026-12-22, tag D63399)

| workflow | step | result | Henry (s) | Staff (s) | notes |
|---|---|---|---|---|---|
| D | D1 group text reaches barn_a | PASS | - | 0.4 |  |
| D | D2 reply shown to Henry with quote | PASS | 0.2 | - | quote blocks=1 |
| D | D3 edit visible to barn_a | PASS | - | 1.6 | 'edited' marker=True |
| D | D4 delete-for-everyone disappears for barn_a | PASS | - | 2.0 | reply quote still showing deleted text=False |
| D | D5 upload photo.png -> barn_a sees it | PASS | - | 0.5 | last attachment msg kind=photo |
| D | D5 upload doc.pdf -> barn_a sees it | PASS | - | 0.0 | last attachment msg kind=document |
| D | D6 audio as voice note | PASS | - | - | file picker accept='image/*,video/*,application/pdf,.csv,.xlsx,.docx,.txt' (no audio; voice only via hold-to-record mic); API /voice with tiny webm -> 200 {"id":"60f5aeee-2d51-4b82-a286-29350cc549d3","channel_id":"6d9f391f-6670-4114-84 |
| D | D7 private chat Henry<->barn_a | PASS | - | 0.4 | members=2 |
| D | D8 3-horse farrier message: sender name + one record per horse | PASS | - | - | author_name=Henry (demo trainer); plans per horse=[1, 1, 1]; portal rows=3 horses/row=[['Rathgormack Rocket'], ['Suir Dancer'], ['Suir Lad']] |
| D | D9 completing one horse leaves the other two open | PASS | - | - | [('Rathgormack Rocket', True), ('Suir Dancer', False), ('Suir Lad', False)] |
| D | D10 offline: 2 texts + 1 structured arrive exactly once, in order | PASS | 1.0 | - | outbox while offline=['undefined:AUDIT D63399 offline one', 'undefined:AUDIT D63399 offline two', 'structured:Antepsin\nSuir Lantern']; sent; server order=['AUDIT D63399 offline one', 'AUDIT D63399 offline two', 'Antepsin\nSuir Lantern — 22/12 to 22/12'] |

## Notes / findings (T1, this run)
- Test-script fixes only (no app source changed): menu() now right-clicks the message's own bubble (`message-<id>`) instead of the last text match (which hit the reply quote of barn_a's reply -> no Edit); reply click scoped to the open menu; Delete now enters selection mode first -> click `select-delete` then `delete-everyone`; photos open a preview -> click `photo-send`; navigation to Chats list uses `page-back-btn` because reloading `/` restores the last thread by design (`ya_last` in lib/snapshot.js); offline structured send uses an in-script UI flow without waiting for a network response.
- meds_sync.py had no `__main__` guard, so `from meds_sync import ...` re-ran area A and overwrote results_meds.md. Guard added; original results_meds.md restored from git; the accidental re-run is saved as results_meds_rerun_accidental.md (A6 FAIL again: horse page lacks administration/responsible user).
- FINDING (medium, offline): the structured-input horse register is fetched only when the panel first opens (`ChatThread.jsx:495`, `api.get('/horses')`) and is kept only in component state (not localStorage like `ya_stypes`). If the app is opened/reloaded without signal, or the panel was never opened in this session, the horse picker shows "No horse in the register matches" and no structured message can be queued offline. D10 passes only after the panel was opened once online in the same page session.
- D10 staff column '-' is a test artefact: barn_a was on the private chat at that point. Server-side check confirms the 2 texts + 1 structured each arrived exactly once, in order, 1.0 s after reconnect.
- Voice: the file picker does not accept audio; voice notes only via hold-to-record mic. API /voice accepted a tiny webm (200) and the bubble shows "Writing out the voice note…".
