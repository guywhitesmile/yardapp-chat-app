# Historical WhatsApp replay — how to run (owner-approved test copy = this preview)

Rules: notifications are now ON (owner approved 2026-12-14); replay/fictional runs stay silent via CURRENT_ENV, Yardman is MOCK only and no financial transactions are sent.
Demo data was removed on 2026-12-04 (scripts/reset_operational.py). Horses are discovered from the chats themselves and marked needs_review.

1. Put the 7 exports in /app/replay/exports/. Filenames should contain the group name, e.g. "WhatsApp Chat with Work.txt";
   otherwise add a groups.json map: {"file.txt": "Work"}. Optional roles.json: {"WhatsApp name": "trainer|barn_manager|yard_staff|vet|accounts|racing_office"}.
2. Replay ONE day across all groups, in chronological order:
   setsid nohup python scripts/whatsapp_replay.py --files "/app/replay/exports/*.txt" --day YYYY-MM-DD [--roles roles.json] > /app/test_reports/replay_run.log 2>&1 &
3. Open the app: Chats show that day's messages; Dailies (pick the date) shows activities as they stood that day; horse pages; Accounts › Flagged from chats.
4. Outputs in /app/test_reports/: replay_<day>_<batch>.json (each item, why it was categorised that way, handling, links),
   .md (readable), _review.csv (for independent reviewers to fill in the expected_* columns).
5. Score against the reviewed CSV, not the AI's own view:
   python scripts/whatsapp_replay.py --score /app/test_reports/replay_<day>_<batch>.json --reviewed reviewed.csv
   It reports: correct, incorrect_interpretation, missed, incorrect_completion, unnecessary_clarification, missed_or_incorrect_charge,
   incorrect_horse, incorrect_link, duplicates, human_interventions and accuracy_vs_review.
6. Remove a batch: python scripts/whatsapp_replay.py --cleanup <batch>
Limits: text exports carry no photos or voice notes (counted as media_skipped) and no reply links, so follow-ups are linked by meaning only.
Do not replay further days until the one-day results are approved.
