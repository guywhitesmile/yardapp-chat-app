import os, subprocess, pytest, requests
from dotenv import dotenv_values

FE = dotenv_values("/app/frontend/.env")
BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or FE["REACT_APP_BACKEND_URL"]).rstrip("/")
BE = dotenv_values("/app/backend/.env")
_TOK = {}


def token(key):
    if key not in _TOK:
        _TOK[key] = subprocess.check_output(["python", "/app/scripts/demo_token.py", key], cwd="/app").decode().strip()
    return _TOK[key]


class Api:
    def __init__(self, key):
        self.s = requests.Session()
        if key:
            self.s.headers["Authorization"] = f"Bearer {token(key)}"

    def __getattr__(self, m):
        def f(path, **kw):
            kw.setdefault("timeout", 60)
            return self.s.request(m.upper(), BASE_URL + path, **kw)
        return f


@pytest.fixture(scope="session")
def api():
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = Api(key)
        return cache[key]
    return get


@pytest.fixture(scope="session")
def inbound_secret():
    return BE["INBOUND_EMAIL_SECRET"]
