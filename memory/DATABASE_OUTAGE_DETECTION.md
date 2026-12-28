# Complete database outage: how it is (and is not) detected

_Last reviewed: 2026-12-28_

## What happens inside YardApp
- Every minute the reliability monitor pings the database (`reliability.checks()`; the "Database" check, listed under "Database or server failure").
- A **partial or short problem** (slow or intermittent database, crash restarts) is caught: the ping fails, the alert waits 10 minutes for retries, then the critical email is sent once.
- A **complete outage** can't be reported this way. The monitor keeps its alert state (which alerts are open, whether the email went, the 08:00 reminder) in the same database. When the database is down, that state can't be read or written, so the alert isn't recorded, no email is sent and the "monitor.error" note isn't saved. Only the server log ("reliability monitor: …") records it. This is deliberate: without its state the monitor can't tell a new problem from a repeat, so it never sends unlimited duplicate emails.
- The rest of the app keeps running and recovers by itself when the database comes back: queued work restarts and interrupted restore checks are cleared (`security.sweep_restore_leftovers` runs at start-up).

## What can see a complete outage from outside
| Signal | Where | Sees a total database outage? |
|---|---|---|
| Platform health check (`ENABLE_HEALTH_CHECK`) calling `GET /api/health` | Emergent platform | **No.** `/api/health` only shows the web server is running; it doesn't touch the database. |
| Platform cron runs (yard-clock every 15 min, HRI, backups) | Emergent platform cron history | **Indirectly.** The calls still reach the server, but the jobs fail, and the failures show in the platform's run history, not by email. |
| Users | Phones | Yes: messages stay "unsent" on the phone (they're kept and sent later, so nothing is lost), and screens fail to load. |
| Emergent deployer diagnostics | On request | Yes: on request, it can read pod logs and test the production database connection. |

**Gap:** nothing outside the database emails anyone during a complete database outage today.

## Recommended external detection (not yet built; needs approval)
1. Add a read-only `GET /api/health/db` endpoint that pings the database and returns HTTP 503 when it doesn't answer. It would be a new endpoint; the existing `/api/health` stays unchanged.
2. Point a free external uptime service at `https://yardapp-stage.emergent.host/api/health/db` every 5 minutes, with email to the owner after 2 failed checks in a row (about 10 minutes, matching the internal retry grace). Better Stack or UptimeRobot both do this. It runs outside Emergent, so it also catches a server or platform outage.
3. Until that's in place: if the app stops loading or messages stay "unsent" on phones, ask for a production diagnosis (deployer, Debug).
