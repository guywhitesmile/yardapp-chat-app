# YardApp Chats — Reliability Report (2026-12-18)

Scope: a reliability upgrade only. There is no redesign, no new staff workflow and no tasks. The only visible additions are a "Not sent · Retry · Remove" line on refused items, the Reliability monitor on Admin → health, and alert emails.

## 1. What is implemented

| Area | What happens now |
|---|---|
| Text messages | Each message is saved on the phone (localStorage) before it is sent, with one id that stays the same across retries. It retries with no time limit, after: no signal, server restart (502/503/5xx), timeout, rate limit, or sign-in being refreshed (401). Retries back off up to 30 s, and send straight away when signal returns or the app is reopened. |
| Structured horse data | It goes through the same on-phone queue as text. If the server refuses it (for example the horse is not allowed), the form comes back as it was, with the reason shown. |
| Photos, videos, files, voice notes | The file itself is kept on the phone (IndexedDB) until the server confirms it. It survives the app being closed and sends again on reopen. Files already uploaded are not uploaded again. A stalled upload (no progress for 60 s) is stopped and restarted. |
| Nothing dropped silently | A refused item stays in the chat marked "Not sent", with Retry and Remove. An item that keeps failing shows Retry/Remove after 3 tries and keeps retrying. Signing out warns how many unsent items would be lost. |
| Order | Each chat keeps the order things were entered, across text, structured data and media. Later items wait behind an earlier unsent one. Unsent items are shown in the order they will arrive. |
| Duplicate prevention | The server keeps one message per client id (unique index), and repeats return the original. Structured horse records use fixed ids and an "already written?" check for each record type, so a replay never writes twice. Notifications have a unique dedupe key. Voice notes keep one per client id. |
| Horse records | The message and its entries are stored together first, then the horse records are written. If the server dies in between, the monitor finishes the job within about a minute, exactly once. Records use the time the entry was made on the phone, even if it was sent hours later (accepted up to 30 days back). |
| Notifications | Each message is flagged until its notifications have gone out. If a restart interrupts that, the monitor sends them (no duplicates). Push sends already retry 5 times. |
| Monitoring | Runs every 60 s. Checks: database, crash restarts (3 or more in 15 min; clean reloads and deploys don't count), horse records left unfinished, notifications overdue or given up, message-reading backlog, and phones holding unsent items for more than 30 min while online. Phones report what they still hold, including the moment they close. |
| Alerts | Email goes to owner@redacted.invalid when a problem opens (repeated every 6 h while it lasts) and when it recovers. Admin → health → Reliability monitor shows each check, phone reports and recent events (boots, crash restarts, repairs, alerts), with a "Check now" button. |

## 2. What was tested (browser simulation, isolated test database)

Test reports: test_reports/iteration_25.json to iteration_29.json, plus 20 automated tests (`backend/tests/test_reliability_isolated.py`, `tests/test_reliability_entered_at.py`).

Environment: `scripts/reliability_env.py` runs a second backend on its own database (`test_database_reliability`) with its own file folder. Real chats and horse records were never touched. A headless Chromium browser at phone size had its traffic redirected there. Some checks were also run directly on the preview, using TEST_ data that was deleted afterwards.

| Scenario | Result |
|---|---|
| No signal (text, structured, photo), then reconnect | Every item was delivered exactly once, in the order entered. It sent within about 0.3 s of the online event. |
| App closed while items were unsent, then reopened | Text and photos were restored and sent exactly once. |
| Backend hard crash (SIGKILL) during sending | Items were kept and delivered once after restart, in order. The crash restart was recorded. |
| Sign-in rejected (forced 401) | Items stayed queued and were delivered once afterwards. |
| Server errors 500/502/503 | Items were retried and delivered once. |
| Server refusal (400/413/415/422) | Shown as "Not sent" with Retry/Remove. It is not retried automatically after a reload. Retry sent it once and Remove deleted it. |
| Crash between saving a message and writing its horse records | Repaired by the monitor, with no duplicate records, including when the repair was repeated. |
| Interrupted notification step | Repaired by the monitor, with no duplicate notifications. |
| Same message, structured entry or voice note submitted repeatedly or in parallel | Stored once. |
| Upload that stalls with no response | Aborted at 60 s and retried automatically, then sent once. |
| Remove during a hanging upload | Aborted, never posted. Messages waiting behind it then sent in order. |
| Alert open, email and resolve | Worked. In the test environment, emails went to Resend's test inbox. |
| Regression on the preview | Chat, sending, keyboard staying open, structured send and Admin health all worked as before. |

## 3. NOT tested on actual devices

- An iPhone (Safari or the home-screen app) being put in the background or closed by iOS mid-send.
- Real loss of mobile signal and switching between Wi-Fi and 4G/5G.
- Whether iOS deletes saved data from the phone under low storage.
- A real Clerk sign-in session expiring (it was simulated with forced 401 responses).
- Real push notifications arriving on devices.
- Recording a real voice note while offline in the app (voice duplicate prevention was tested through the API only).

Recommended device check after publishing:
1. Turn on Airplane Mode.
2. Send a text, a temperature entry and a photo.
3. Swipe the app closed.
4. Turn signal back on and reopen the app.
5. Each item should appear exactly once, in order.

## 4. Known limits

- If iOS deletes the app's saved data (rare, under low storage), unsent items on that phone would be lost. Signing out warns first.
- Phone reports when the app closes are best-effort: iOS may cut them off.
- When a message is sent offline, the chat shows the time it reached the server. Horse records use the time it was entered.
- During this testing, a false "server restarts" alert email and then a "recovered" email reached owner@redacted.invalid. Development reloads caused it. The check was then changed so only crashes count.
