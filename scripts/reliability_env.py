"""Isolated reliability test environment: a second YardApp backend on port 8002 with its OWN database
(test_database_reliability) and its own file folder. Real chats, horse records and files are never touched.

  python scripts/reliability_env.py setup     # fresh test database: demo yard + copies of the user accounts
  python scripts/reliability_env.py start     # start the isolated backend (http://localhost:8002)
  python scripts/reliability_env.py stop      # graceful stop
  python scripts/reliability_env.py kill      # hard crash (SIGKILL), to test recovery
  python scripts/reliability_env.py restart
  python scripts/reliability_env.py status
  python scripts/reliability_env.py teardown  # stop and delete the test database and files

Browser tests: route the app's API calls to http://localhost:8002 (Playwright page.route on '**/api/**').
AI message reading is switched off here (PROCESSING_WORKERS=0) so tests cost nothing; alert emails go to Resend's test inbox.
"""
import asyncio
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

TEST_DB = "test_database_reliability"
PORT = 8002
FILES = "/tmp/ya_reliability_files"
PIDF = "/tmp/ya_reliability.pid"
LOG = "/tmp/ya_reliability.log"
BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend")
ENV = {**os.environ, "DB_NAME": TEST_DB, "LOCAL_STORAGE_DIR": FILES, "RELIABILITY_ALERT_EMAIL": "delivered@resend.dev", "RELIABILITY_TICK_S": "5",
       "RELIABILITY_STUCK_S": "60", "PROCESSING_WORKERS": "0", "FICTIONAL_DEV_MODE": "0", "SEED_DEMO": "off"}


def _main_db_name():
    for line in open(os.path.join(BACKEND, ".env")):
        if line.startswith("DB_NAME="):
            return line.split("=", 1)[1].strip().strip('"')


async def _setup():
    os.environ.update(ENV)
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BACKEND, ".env"))
    sys.path.insert(0, BACKEND)
    from safety import require_preview
    require_preview("reliability test database")
    from core import client, db
    main = _main_db_name()
    assert TEST_DB != main and TEST_DB.endswith("_reliability") and os.environ["DB_NAME"] == TEST_DB  # only ever the isolated test database
    await client.drop_database(TEST_DB)
    from seed import seed
    await seed(reset=True)
    users = await client[main].users.find({}, {"_id": 0}).to_list(500)
    for u in users:
        await db.users.update_one({"user_id": u["user_id"]}, {"$set": u}, upsert=True)
    from core import uid
    for ch in await db.channels.find({"type": "group"}, {"_id": 0, "id": 1}).to_list(500):
        for u in users:
            await db.memberships.update_one({"channel_id": ch["id"], "user_id": u["user_id"]},
                                            {"$setOnInsert": {"id": uid(), "channel_id": ch["id"], "user_id": u["user_id"], "pinned": False,
                                                              "archived": False, "favorite": False, "last_read_at": None}}, upsert=True)
    print(f"test database {TEST_DB} ready: {await db.channels.count_documents({})} chats, {await db.horses.count_documents({})} horses, {len(users)} users")


def _pid():
    try:
        p = int(open(PIDF).read())
        os.kill(p, 0)
        return p
    except Exception:
        return None


def start():
    if _pid():
        return print("already running")
    os.makedirs(FILES, exist_ok=True)
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", str(PORT)], cwd=BACKEND, env=ENV,
                         stdout=open(LOG, "a"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDF, "w").write(str(p.pid))
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://localhost:{PORT}/api/health", timeout=1)
            return print(f"isolated backend up on :{PORT} (pid {p.pid}, db {TEST_DB})")
        except Exception:
            time.sleep(0.5)
    print("did not come up; see", LOG)


def stop(sig=signal.SIGTERM):
    p = _pid()
    if not p:
        return print("not running")
    os.killpg(p, sig)
    for _ in range(40):
        if not _pid():
            break
        time.sleep(0.25)
    print("killed (crash)" if sig == signal.SIGKILL else "stopped")


if __name__ == "__main__":
    cmd = (sys.argv[1:] or ["status"])[0]
    if cmd == "setup":
        asyncio.run(_setup())
    elif cmd == "start":
        start()
    elif cmd == "stop":
        stop()
    elif cmd == "kill":
        stop(signal.SIGKILL)
    elif cmd == "restart":
        stop(); start()
    elif cmd == "teardown":
        stop()
        os.environ.update(ENV)
        sys.path.insert(0, BACKEND)
        from core import client

        async def _drop():
            for suffix in ("", "_autotest", "_replay", "_fictionaltest"):
                await client.drop_database(TEST_DB + suffix)  # isolated test databases only
        asyncio.run(_drop())
        shutil.rmtree(FILES, ignore_errors=True)
        print("removed")
    else:
        print("running" if _pid() else "not running", f"(port {PORT}, db {TEST_DB})")
