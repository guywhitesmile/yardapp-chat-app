# Auth testing (Emergent-managed Clerk, preview = development instance)

Clerk's bot protection may block sign-up from headless browsers; that's expected, not a bug. Don't rewrite auth.
Never print the Clerk secret key and never open backend/.env with a view or cat tool. Read it inside the script:

```python
import os, json, urllib.request
def _dev_secret(name="CLERK_SECRET_KEY"):
    if os.environ.get(name): return os.environ[name]
    for line in open("/app/backend/.env"):
        if line.startswith(name + "="): return line.split("=", 1)[1].strip().strip('"')
SK = _dev_secret()
def bapi(path, body, method="POST"):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body is not None else None, method=method,
        headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))
user = bapi("/users", {"phone_number": ["+12015550143"], "unsafe_metadata": {"first_name": "TEST_A", "last_name": "TEST_B"}})
session = bapi("/sessions", {"user_id": user["id"]})
token = bapi(f"/sessions/{session['id']}/tokens", {"expires_in_seconds": 600})["jwt"]
# curl -H "Authorization: Bearer $token" "$REACT_APP_BACKEND_URL/api/me"
# Cleanup: bapi(f"/users/{user['id']}", None, "DELETE"), and delete the users doc (user_id == Clerk id) from Mongo db test_database.
```

Phone UI: `<preview>/phone`. Use only fictional numbers +1 XXX 555-0100…0199. The code is always 424242 and no SMS is sent. NEVER use real numbers.
Preview auto-login is ON: with no token the app runs as admin guydebrom. A Clerk session in the browser sends a Bearer token instead, so that user's real role applies.
UI sign-in with a ticket: `bapi("/sign_in_tokens", {"user_id": id, "expires_in_seconds": 600})["token"]`, then in the page `window.Clerk.client.signIn.create({strategy:"ticket", ticket})` and `window.Clerk.setActive({session: si.createdSessionId})`.
