"""Central email gate: only the positively identified production app can send email, whichever feature asks. Fails closed."""
import types

import pytest

from test_audit_findings import LOOP
from test_journeys import DB
import core  # bound to the audit database before any test changes DB_NAME in the environment

assert core.db.name.endswith("_audit") and DB.name.endswith("_audit")
PROD_DB = "yardapp-stage-test_database"


class Resp:
    status_code = 202

    def json(self):
        return {"id": "prov-123"}


def fake_client(calls):
    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            calls.append(json)
            return Resp()
    return C


@pytest.fixture
def prod(monkeypatch):
    """A complete production identity (fake keys, remote database host); each test then breaks one piece of it."""
    import emailer
    calls = []
    monkeypatch.setattr(emailer.httpx, "AsyncClient", fake_client(calls))
    for k, v in {"CLERK_PUBLISHABLE_KEY": "pk_live_abc", "CLERK_SECRET_KEY": "sk_live_abc", "DB_NAME": PROD_DB,
                 "MONGO_URL": "mongodb+srv://u:p@cluster.example.net", "REACT_APP_BACKEND_URL": "https://yardapp-stage.emergent.host", "EMERGENT_EMAIL_KEY": "k"}.items():
        monkeypatch.setenv(k, v)
    for k in ("PYTEST_CURRENT_TEST", "preview_endpoint", "code_server_password", "job_id", "heartbeat_token"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(core, "db", types.SimpleNamespace(name=PROD_DB))
    return emailer, calls


def send(emailer, mp):
    mp.delenv("PYTEST_CURRENT_TEST", raising=False)  # pytest sets it again for each test phase
    return LOOP.run_until_complete(emailer.send_email(to=["a@example.com"], subject="AUDIT critical", html="<p>x</p>"))


def test_the_production_app_still_sends(prod, monkeypatch):
    emailer, calls = prod
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert emailer.production_identity() == (True, "production")
    assert send(emailer, monkeypatch) == "prov-123" and calls[0]["subject"] == "AUDIT critical"


@pytest.mark.parametrize("name", ["yardapp-stage-test", "yardapp_preview", "yardapp_staging", "yardapp_dev", "yardapp_test", "", "test_database",
                                  "yardapp-stage-test_database_replay", "yardapp-stage-test_database_autotest", "yardapp-stage-test_database_audit",
                                  "YARDAPP-STAGE-TEST_DATABASE", " yardapp-stage-test_database"])
def test_non_production_database_names_never_send_even_with_live_keys(prod, monkeypatch, name):
    emailer, calls = prod
    monkeypatch.setenv("DB_NAME", name)
    monkeypatch.setattr(core, "db", types.SimpleNamespace(name=name))
    assert send(emailer, monkeypatch) == "" and calls == []
    assert emailer.production_identity() == (False, "database is not the approved production database")


def test_missing_database_name_never_sends(prod, monkeypatch):
    emailer, calls = prod
    monkeypatch.delenv("DB_NAME")
    assert send(emailer, monkeypatch) == "" and calls == []
    assert emailer.production_identity()[1] == "database is not the approved production database"


@pytest.mark.parametrize("change", [
    {"CLERK_PUBLISHABLE_KEY": "pk_test_abc"}, {"CLERK_PUBLISHABLE_KEY": None}, {"CLERK_SECRET_KEY": "sk_test_abc"}, {"CLERK_SECRET_KEY": None},
    {"MONGO_URL": "mongodb://localhost:27017"}, {"MONGO_URL": "mongodb://127.0.0.1:27017"}, {"MONGO_URL": None},
    {"preview_endpoint": "https://x.preview.emergentagent.com"}, {"code_server_password": "x"}, {"job_id": "x"}, {"heartbeat_token": "x"}, {"PYTEST_CURRENT_TEST": "t"},
    {"REACT_APP_BACKEND_URL": None}, {"REACT_APP_BACKEND_URL": "https://yardapp-stage--0wdaf3x7.preview.emergentagent.com"}, {"REACT_APP_BACKEND_URL": "https://yardapp-stage.emergent.host.evil.com"}])
def test_any_missing_or_non_production_marker_blocks(prod, monkeypatch, change):
    emailer, calls = prod
    for k, v in change.items():
        monkeypatch.delenv(k, raising=False) if v is None else monkeypatch.setenv(k, v)
    assert emailer.production_identity()[0] is False
    if "PYTEST_CURRENT_TEST" not in change:
        assert send(emailer, monkeypatch) == "" and calls == []


def test_connected_database_must_match(prod, monkeypatch):
    emailer, calls = prod
    monkeypatch.setattr(core, "db", types.SimpleNamespace(name="test_database"))
    assert send(emailer, monkeypatch) == "" and calls == []


def test_unidentifiable_environment_fails_closed(prod, monkeypatch):
    emailer, calls = prod

    class Broken:
        @property
        def name(self):
            raise RuntimeError("no database")
    monkeypatch.setattr(core, "db", Broken())
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    ok, why = emailer.production_identity()
    assert not ok and "could not be identified" in why
    assert send(emailer, monkeypatch) == "" and calls == []


def test_this_preview_is_blocked(monkeypatch):
    import emailer
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    ok, why = emailer.production_identity()
    assert not ok, why
