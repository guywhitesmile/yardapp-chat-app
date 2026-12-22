"""Multi-user browser audit environment: fictional `yardapp_audit` backend on :8030 + the real frontend on :3010 pointed at it.

  export MONGO_URL=mongodb://localhost:27017
  python audit/audit_ui.py setup    # fresh fictional database (audit/fixtures.py)
  python audit/audit_ui.py start    # backend :8030 and frontend :3010 (first compile ~1-2 min)
  python audit/audit_ui.py stop | teardown
Each browser context signs in by sending `X-Audit-User: <fixture user id>` to http://localhost:8030 only.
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

PIDS = {"backend": "/tmp/yardapp_audit_ui_be.pid", "frontend": "/tmp/yardapp_audit_ui_fe.pid"}
FE_PORT = 3010


def _up(url, tries):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except Exception:
            time.sleep(1)
    return False


def start_backend():
    be_env = {**os.environ, **audit_safety.env(), "CLERK_PUBLISHABLE_KEY": os.environ.get("CLERK_PUBLISHABLE_KEY", "")}
    be = subprocess.Popen([sys.executable, "-m", "uvicorn", "audit_ui_server:app", "--host", "127.0.0.1", "--port", str(audit_safety.PORT)], cwd=HERE,
                          env=be_env, stdout=open("/tmp/yardapp_audit_ui_be.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDS["backend"], "w").write(str(be.pid))
    return _up(f"http://127.0.0.1:{audit_safety.PORT}/api/health", 60)


def start():
    be = start_backend()
    fe_env = {**os.environ, "PORT": str(FE_PORT), "BROWSER": "none", "REACT_APP_BACKEND_URL": f"http://localhost:{audit_safety.PORT}", "WDS_SOCKET_PORT": "0", "CI": "true"}
    fe = subprocess.Popen(["yarn", "start"], cwd=os.path.join(HERE, "..", "frontend"), env=fe_env,
                          stdout=open("/tmp/yardapp_audit_ui_fe.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDS["frontend"], "w").write(str(fe.pid))
    print("backend", be, "frontend", _up(f"http://127.0.0.1:{FE_PORT}/", 240))


def stop():
    for f in PIDS.values():
        try:
            os.killpg(int(open(f).read()), signal.SIGTERM)
        except Exception:
            pass
    print("stopped")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "start":
        start()
    elif cmd == "restart-backend":  # e.g. after a backend fix; the frontend keeps running
        try:
            os.killpg(int(open(PIDS["backend"]).read()), signal.SIGTERM)
        except Exception:
            pass
        time.sleep(2)
        print("backend", start_backend())
    elif cmd == "stop":
        stop()
    elif cmd in ("setup", "teardown"):
        subprocess.run([sys.executable, os.path.join(HERE, "audit_env.py"), cmd], check=True)
    else:
        print(__doc__)
