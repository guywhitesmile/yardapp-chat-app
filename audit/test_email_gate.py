"""Central email gate (2026-12-28): nothing outside the published production app can send email, whichever feature asks."""
import pytest

from test_audit_findings import LOOP
from test_journeys import DB
import core  # bound to the audit database before any test changes DB_NAME in the environment

assert core.db.name.endswith("_audit") and DB.name.endswith("_audit")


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


@pytest.mark.parametrize("clerk,db", [("pk_test_abc", "test_database"), ("", "test_database"), ("pk_live_abc", "yardapp_audit"),
                                      ("pk_live_abc", "test_database_autotest"), ("pk_live_abc", "test_database_replay")])
def test_non_production_never_sends(monkeypatch, clerk, db):
    import emailer
    calls = []
    monkeypatch.setattr(emailer.httpx, "AsyncClient", fake_client(calls))
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", clerk); monkeypatch.setenv("DB_NAME", db); monkeypatch.setenv("EMERGENT_EMAIL_KEY", "k")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert LOOP.run_until_complete(emailer.send_email(to=["a@example.com"], subject="AUDIT", html="<p>x</p>")) == ""
    assert calls == [], "the provider is never called"


def test_automated_test_runs_never_send_even_with_live_keys(monkeypatch):
    import emailer
    calls = []
    monkeypatch.setattr(emailer.httpx, "AsyncClient", fake_client(calls))
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", "pk_live_abc"); monkeypatch.setenv("DB_NAME", "yardapp-stage-test_database"); monkeypatch.setenv("EMERGENT_EMAIL_KEY", "k")
    assert LOOP.run_until_complete(emailer.send_email(to=["a@example.com"], subject="AUDIT", html="<p>x</p>")) == "" and calls == []


def test_the_production_app_still_sends(monkeypatch):
    import emailer
    calls = []
    monkeypatch.setattr(emailer.httpx, "AsyncClient", fake_client(calls))
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", "pk_live_abc"); monkeypatch.setenv("DB_NAME", "yardapp-stage-test_database"); monkeypatch.setenv("EMERGENT_EMAIL_KEY", "k")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert LOOP.run_until_complete(emailer.send_email(to=["a@example.com"], subject="AUDIT critical", html="<p>x</p>")) == "prov-123"
    assert calls and calls[0]["subject"] == "AUDIT critical"
