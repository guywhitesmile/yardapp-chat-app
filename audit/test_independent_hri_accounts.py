"""Fictional independent acceptance for the HRI owner -> custom transport Accounts gap.
No real HRI call, no staff notifications, no billing writes."""
from test_journeys import DB, call, D, accounts
from test_independent_portal_matrix import new_horse, json_ok, token
import hri_matching

def test_owner_identity_is_preserved_even_if_no_colours():
    rows, _, _ = hri_matching.build_from_hri(
        [{"HorseInTrainingID":"fixture-01","HorseName":"Fictional Gold","Owner":"Fictional Owner",
          "OwnerAccountID":"different-id","Status":"Racing Active","RacingStatus":"ra"}],
        [{"AccountNumber":"FIXTURE-OWNER","UniqueName":"Fictional Owner","DisplayName":"Fictional Owner"}])
    assert rows[0]["owner"] == "Fictional Owner"
    assert rows[0].get("owner_account") == "FIXTURE-OWNER" and rows[0].get("owner_verified") is True, "Verified unique account must be retained separately from colours verification"

def test_hri_observed_owner_visible_on_yesterdays_custom_trip_without_invented_billing():
    day=D(-1)
    h=new_horse()
    # Exercise new observation writer using a fictional HRI match and the previous-date fixture.
    from ownership import observe
    from test_audit_findings import LOOP
    LOOP.run_until_complete(observe(h["id"], {"hri_id":token(),"owner":"Fictional Owner","owner_account":"FIXTURE-OWNER","owner_verified":True},D(-2),"hri_sync"))
    assert not DB.horse_owners.find_one({"horse_id":h["id"]})
    d=token()
    resp=json_ok(call("audit_driver","POST","/api/portal/transport/custom",json={"client_id":d,"date":day,"destination":d,"horse_ids":[h["id"]],"total_km":32.2}))
    t=next(t for t in resp["trips"] if t["racecourse"]==d)
    json_ok(call("audit_driver","POST","/api/portal/transport/tick",json={"date":day,"racecourse":d,"trip_id":t["id"],"kind":"horse","id":h["id"],"went":True}))
    json_ok(call("audit_driver","POST","/api/portal/transport/custom/action",json={"date":day,"trip_id":t["id"],"action":"complete"}))
    sec,_=accounts(day)
    trip=next(t for t in sec["racing_transport"]["trips"] if t["racecourse"]==d)
    row=next(x for x in trip["horses"] if x["name"]==h["name"])
    assert row["allocation"]["status"]=="unresolved", "Do not invent Yardman linkage or owner shares"
    assert any(o.get("name")=="Fictional Owner" for o in row.get("owners",[])) or row.get("hri_owner",{}).get("name")=="Fictional Owner", f"HRI owner is missing despite an earlier observation: {row}"

    assert row["hri_owner"]["basis"]=="last_observed_before"
    assert row["hri_owner"]["account"]=="FIXTURE-OWNER"
    assert row["owners"]==[] and trip["amount"] is None

def test_older_snapshot_does_not_guess_account_if_same_owner_name_matches_multiple_accounts():
    from ownership import observe, hri_owner_on
    from test_audit_findings import LOOP
    h, k, l = new_horse(), new_horse(), new_horse()
    name = token()
    for x, day, acct in [(h,D(-3),None),(k,D(-2),"FIXTURE-ONE"),(l,D(-1),"FIXTURE-TWO")]:
        LOOP.run_until_complete(observe(x["id"],{"owner":name,"owner_account":acct,"owner_verified":True},day,"hri_sync"))
    r = LOOP.run_until_complete(hri_owner_on(h["id"],D(-3)))
    assert not r["account"], "Historical account inference must not choose one of two distinct accounts sharing a name"

def test_same_day_owner_change_and_return_does_not_display_intermediate_owner_as_current():
    from ownership import observe, hri_owner_on
    from test_audit_findings import LOOP
    h=new_horse()
    a,b=token(),token()
    for name,acc in [(a,"FIXTURE-A"),(b,"FIXTURE-B"),(a,"FIXTURE-A")]:
        LOOP.run_until_complete(observe(h["id"],{"owner":name,"owner_account":acc,"owner_verified":True},D(0),"hri_sync"))
    r=LOOP.run_until_complete(hri_owner_on(h["id"],D(0)))
    assert r["name"]==a or not r["verified"], "Latest observation is A; returning B as verified silently is wrong"
