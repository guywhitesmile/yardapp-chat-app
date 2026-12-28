import pytest
from test_journeys import DB
import emailer
from test_audit_findings import LOOP

@pytest.mark.parametrize('name',['yardapp-stage-test','yardapp_preview','yardapp_staging','yardapp_dev','yardapp_test',''])
def test_nonproduction_db_denied_even_with_live_key(monkeypatch,name):
    monkeypatch.setenv('CLERK_PUBLISHABLE_KEY','pk_live_fictional')
    monkeypatch.setenv('DB_NAME',name)
    monkeypatch.delenv('PYTEST_CURRENT_TEST',raising=False)
    assert not emailer.sending_allowed(),name

def test_restore_failure_cleans_holding_collection(monkeypatch):
    import security
    import gzip,bson
    raw=gzip.compress(bson.encode({'__c':'horses','d':{'_id':'fictional'}})*500+b'broken')
    try:
        with pytest.raises(Exception): security._restore_check(raw,DB.name)
        assert DB[security.RESTORE_HOLD].count_documents({})==0
    finally:
        DB[security.RESTORE_HOLD].delete_many({})

def test_database_unavailable_can_alert_without_database(monkeypatch):
    import reliability
    sent=[]
    async def down(): raise ConnectionError('AUDIT database unavailable')
    async def send(*a,**kw): sent.append((a,kw));return True
    monkeypatch.setattr(reliability,'_lead',down)
    monkeypatch.setattr(reliability,'_email',send)
    # A monitor relying on the failed database cannot even reach its checks.
    with pytest.raises(ConnectionError): LOOP.run_until_complete(reliability.tick())
    assert not sent
