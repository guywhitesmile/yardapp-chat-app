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
    assert rows[0].get("owner_account_id") == "FIXTURE-OWNER", "Verified unique account must be retained separately from colours verification"

def test_hri_observed_owner_visible_on_yesterdays_custom_trip_without_invented_billing():
    day=D(-1)
    h=new_horse()
    # Mimic the exact current HRI publisher's persisted shape, with observation from two days earlier.
    DB.horses.update_one({"id":h["id"]},{"$set":{"hri_id":token(),"hri":{"owner_name":"Fictional Owner","in_register":True,"synced_at":D(-2)+"T05:15:00+00:00"}}})
    assert not DB.horse_owners.find_one({"horse_id":h["id"]})
    d=token()
    resp=json_ok(call("audit_driver","POST","/api/portal/transport/custom",json={"client_id":d,"date":day,"destination":d,"horse_ids":[h["id"]],"total_miles":20}))
    t=next(t for t in resp["trips"] if t["racecourse"]==d)
    json_ok(call("audit_driver","POST","/api/portal/transport/tick",json={"date":day,"racecourse":d,"trip_id":t["id"],"kind":"horse","id":h["id"],"went":True}))
    json_ok(call("audit_driver","POST","/api/portal/transport/custom/action",json={"date":day,"trip_id":t["id"],"action":"complete"}))
    sec,_=accounts(day)
    trip=next(t for t in sec["racing_transport"]["trips"] if t["racecourse"]==d)
    row=next(x for x in trip["horses"] if x["name"]==h["name"])
    assert row["allocation"]["status"]=="unresolved", "Do not invent Yardman linkage or owner shares"
    assert any(o.get("name")=="Fictional Owner" for o in row.get("owners",[])) or row.get("hri_owner",{}).get("name")=="Fictional Owner", f"HRI owner is missing despite an earlier observation: {row}"
