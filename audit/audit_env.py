"""Independent audit test environment for YardApp. Local MongoDB only, fictional data only, no AI, no notifications, no live HRI.

  export MONGO_URL=mongodb://localhost:27017
  python audit/audit_env.py setup      # fresh `yardapp_audit` database with the fictional fixtures
  python audit/audit_env.py start      # the real backend with test sign-in, on http://localhost:8010
  python audit/audit_env.py test       # runs audit/test_journeys.py against it
  python audit/audit_env.py stop | status | teardown
"""
import os
import signal
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit_safety  # noqa: E402

PIDF, LOG = "/tmp/yardapp_audit.pid", "/tmp/yardapp_audit.log"
ENV = {**os.environ, **audit_safety.env()}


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
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "audit_server:app", "--host", "127.0.0.1", "--port", str(audit_safety.PORT)], cwd=HERE, env=ENV,
                         stdout=open(LOG, "a"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDF, "w").write(str(p.pid))
    for _ in range(90):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{audit_safety.PORT}/api/health", timeout=1)
            return print(f"audit backend up on http://127.0.0.1:{audit_safety.PORT} (db {audit_safety.AUDIT_DB}); log {LOG}")
        except Exception:
            time.sleep(0.5)
    print("did not come up; see", LOG)


def stop():
    p = _pid()
    if not p:
        return print("not running")
    os.killpg(p, signal.SIGTERM)
    for _ in range(40):
        if not _pid():
            break
        time.sleep(0.25)
    print("stopped")


if __name__ == "__main__":
    cmd = (sys.argv[1:] or ["status"])[0]
    if cmd == "setup":
        subprocess.run([sys.executable, os.path.join(HERE, "fixtures.py")], env=ENV, check=True)
    elif cmd == "start":
        start()
    elif cmd == "stop":
        stop()
    elif cmd == "test":
        sys.exit(subprocess.run([sys.executable, "-m", "pytest", "-p", "no:xdist", "-p", "no:cacheprovider", "-c", os.path.join(HERE, "pytest.ini"),
                                 os.path.join(HERE, "test_journeys.py"), os.path.join(HERE, "test_audit_findings.py"), os.path.join(HERE, "test_t1_adversarial.py"), os.path.join(HERE, "test_phase2.py"), os.path.join(HERE, "test_t1_phase2_adversarial.py"), os.path.join(HERE, "test_phase3.py"), os.path.join(HERE, "test_phase4.py"), os.path.join(HERE, "test_phase5.py"), os.path.join(HERE, "test_phase6.py"), os.path.join(HERE, "test_phase7.py"), os.path.join(HERE, "test_phase8.py"), os.path.join(HERE, "test_phase9.py"), os.path.join(HERE, "test_phase10.py"), os.path.join(HERE, "test_phase11.py"), os.path.join(HERE, "test_independent_hri_accounts.py"), *sys.argv[2:]], env=ENV, cwd=HERE).returncode)
    elif cmd == "teardown":
        stop()
        subprocess.run([sys.executable, "-c", "import audit_safety; audit_safety.apply(); import sys; sys.path.insert(0,'../backend'); "
                        "from pymongo import MongoClient; import os; n=os.environ['DB_NAME']; assert n.endswith('_audit'); "
                        "c=MongoClient(os.environ['MONGO_URL']); [c.drop_database(n+s) for s in ('', '_autotest', '_replay', '_fictionaltest')]; print('removed', n)"],
                       env=ENV, cwd=HERE, check=True)
    else:
        print("running" if _pid() else "not running", f"(port {audit_safety.PORT}, db {audit_safety.AUDIT_DB})")
