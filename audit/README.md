# YardApp independent audit environment

Runs the **real YardApp backend** against an isolated local MongoDB database (`yardapp_audit`) filled with **fictional** data.

| | |
|---|---|
| AI | Off: message-reading workers set to 0 and every AI key blanked, so nothing is paid for |
| Notifications | Off: pushes and emails off |
| External services | No HRI, no When I Work, no Clerk, no cloud storage |
| Credentials | None needed |

## What is substituted

| Real service | Test substitute |
|---|---|
| Clerk sign-in | `audit/audit_server.py` overrides only the sign-in dependency (`core.resolve_user`). Send `X-Audit-User: <user_id>`; the user must exist in the audit database. Roles and permissions are the real ones. |
| HRI declarations / results | Fixture records in `hri_declarations`, `hri_results`, `hri_result_meetings` (`audit/fixtures.py`). The HRI client is never called; its credentials are blank. |
| When I Work | Not used; Going Racing staff come from the fictional YardApp users. |
| AI reader (Claude via the Emergent key) | Not run (`PROCESSING_WORKERS=0`). Messages stay `queued`. To test AI behaviour, use the existing `guywhitesmile/yardapp-intelligence-testing` repository with your own key and budget. |
| Push / email | `NOTIFICATIONS_OFF=1`, keys blank. |
| Object storage | `LOCAL_STORAGE_DIR=/tmp/yardapp_audit_files`. |
| Yardman | Already a mock inside the app (`/api/yardman/mock/*`). |

## Requirements

- Python 3.11
- MongoDB 7 on localhost (e.g. `docker run -d -p 27017:27017 mongo:7`)
- The backend requirements:

```bash
grep -v '^emergentintegrations==' backend/requirements.txt > /tmp/req.txt && pip install -r /tmp/req.txt
pip install --no-deps "$(grep '^emergentintegrations==' backend/requirements.txt)" --extra-index-url https://d33sy5i8bnduwe.cloudfront.net/simple/
```

## Run

```bash
export MONGO_URL=mongodb://localhost:27017
python audit/audit_env.py setup     # drops and rebuilds yardapp_audit (refuses any name not ending in _audit, and any non-local MongoDB)
python audit/audit_env.py start     # backend on http://127.0.0.1:8030 (AUDIT_PORT to change); log /tmp/yardapp_audit.log
python audit/audit_env.py test      # audit/test_journeys.py
python audit/audit_env.py stop
python audit/audit_env.py teardown  # removes yardapp_audit and its _autotest/_replay/_fictionaltest siblings
python audit/generate_reference.py  # regenerates audit/REFERENCE_GENERATED.md from the code
```

Example manual calls:

```bash
curl -H "X-Audit-User: demo_trainer" http://127.0.0.1:8030/api/dailies2
curl -H "X-Audit-User: audit_farrier" http://127.0.0.1:8030/api/portal/farrier
curl -H "X-Audit-User: demo_trainer" http://127.0.0.1:8030/api/accounts/day
```

## Fictional fixtures

`setup` writes `audit/fixture_summary.json`. The data comes from `backend/seed.py` (the app's own synthetic dataset) plus `audit/fixtures.py`:

- 197 horses with generated names, in 4 barns (A–D).
- 5 fictional owner accounts, one horse in a 50/50 partnership, and synthetic charge rules.
- 7 group chats, including the confidential "Knockeen Accidents".
- **Staff users:**

  | User id | Role |
  |---|---|
  | `demo_trainer` | trainer |
  | `demo_accounts` | accounts |
  | `demo_barn_a`, `demo_barn_c` | barn_manager |
  | `demo_staff_a`…`demo_staff_d` | yard_staff |
  | `demo_racing` | racing_office |
  | `demo_vet` | vet |
  | `demo_hs` | hs_manager |
  | `demo_admin_demo` | admin |

- **Portal users:**

  | User id | Role |
  |---|---|
  | `audit_visiting_vet` | visiting_vet |
  | `audit_farrier` | farrier |
  | `audit_clipper` | clipper |
  | `audit_driver` | driver |
  | `audit_pending` | pending |

- **HRI:** declarations for today (Leopardstown races 3 and 5, Navan race 2) and tomorrow (Navan). Results for today's Leopardstown meeting: one horse 2nd, one non-runner. Navan has no result yet.
- **Distances:** Leopardstown 120 miles one way.

## Limits

- **UI:** the web UI needs Clerk to sign in, so it is not part of this environment. To review screens, use the Emergent preview, or run `frontend/` with Clerk development keys of your own. The UI calls the same API used here.
- **Clock:** "today" is the Europe/Dublin date when the tests run.
- **Older tests:** `backend/tests/*` target the Emergent preview infrastructure and its databases. See `audit/TEST_RESULTS.md`.
