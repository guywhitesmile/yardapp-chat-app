"""Phase 11 (2026-12-24): HRI owner identity connected to Daily Accounts. Fictional audit DB only; no HRI calls."""
import uuid

from test_journeys import DB, call, today, D, horse, accounts
from test_independent_portal_matrix import new_horse
from test_phase4 import DRIVER


def _obs(hid, on, owner, account="AUD1", verified=True):
    DB.hri_owner_observations.insert_one({"horse_id": hid, "observed_on": on, "owner_key": owner.casefold(), "hri_id": f"AUD{hid[:6]}",
                                          "owner_name": owner, "owner_account": account, "owner_verified": verified, "source": "hri_sync", "created_at": D(0)})


def _own(hid, day):
    r = call("demo_trainer", "GET", f"/api/horses/{hid}/ownership?date={day}")
    assert r.status_code == 200, r.text
    return r.json()


def test_matching_keeps_owner_account_and_verifies_owner_without_colours():
    from hri_matching import build_from_hri
    owners = [{"AccountNumber": "AC1", "UniqueName": "Robcour", "DisplayName": "Robcour", "RacingColourDescription": "", "RacingColourImage": None},
              {"AccountNumber": "AC2", "UniqueName": "Twin", "DisplayName": "Twin"}, {"AccountNumber": "AC3", "UniqueName": "Twin X", "DisplayName": "Twin"}]
    rows = [{"HorseInTrainingID": "1", "HorseName": "No Colours", "Owner": "Robcour", "Status": "Racing Active"},
            {"HorseInTrainingID": "2", "HorseName": "Ambiguous", "Owner": "Twin", "Status": "Racing Active"},
            {"HorseInTrainingID": "3", "HorseName": "Unknown", "Owner": "Nobody", "Status": "Racing Active"}]
    hs = {h["name"]: h for h in build_from_hri(rows, owners)[0]}
    assert hs["No Colours"]["owner_account"] == "AC1" and hs["No Colours"]["owner_verified"] and not hs["No Colours"]["verified"]
    assert hs["Ambiguous"]["owner_account"] is None and not hs["Ambiguous"]["owner_verified"] and "more than one" in hs["Ambiguous"]["owner_review_reason"]
    assert hs["Unknown"]["owner_account"] is None and not hs["Unknown"]["owner_verified"]


def test_known_hri_owner_shown_on_trip_without_inventing_shares_or_billing():
    h, k = new_horse(), new_horse()
    _obs(h["id"], today(), "AUDIT Robcour", "18WX1")
    _obs(k["id"], D(3), "AUDIT Later Owner", "22FB4")  # only seen after the day of the trip
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": today(), "destination": "AUDIT Fethard Veterinary Hospital", "horse_ids": [h["id"], k["id"]], "total_km": 100}
    t = call(DRIVER, "POST", "/api/portal/transport/custom", json=body).json()
    t = next(x for x in t["trips"] if x.get("destination") == body["destination"])
    for x in (h, k):
        assert call(DRIVER, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": t["racecourse"], "trip_id": t["id"], "kind": "horse", "id": x["id"], "went": True}).status_code == 200
    assert call(DRIVER, "POST", "/api/portal/transport/custom/action", json={"date": today(), "trip_id": t["id"], "action": "complete"}).status_code == 200
    s, _ = accounts()
    a = next(x for x in s["racing_transport"]["trips"] if x["id"] == f"trip:{t['id']}")
    by = {x["id"]: x for x in a["horses"]}
    assert by[h["id"]]["hri_owner"]["name"] == "AUDIT Robcour" and by[h["id"]]["hri_owner"]["account"] == "18WX1" and by[h["id"]]["hri_owner"]["basis"] == "observed_on_date"
    assert by[k["id"]]["hri_owner"]["basis"] == "later_observation_only"  # labelled, never presented as the owner on the day
    for x in by.values():
        assert x["owners"] == [] and x["allocation"] == {"status": "unresolved", "reason": "No ownership shares recorded"}  # shares never invented
    assert by[h["id"]]["owner_status"] == {"state": "known", "warning": None}  # a known owner needs no warning
    assert by[k["id"]]["owner_status"]["state"] == "uncertain"  # only seen after the trip
    assert a["amount"] is None and DB.horse_owners.count_documents({"horse_id": {"$in": [h["id"], k["id"]]}}) == 0  # nothing invented


def test_owner_change_keeps_history_and_dates_resolve_to_the_owner_then():
    h = new_horse()
    _obs(h["id"], D(-20), "AUDIT First Owner")
    _obs(h["id"], D(-5), "AUDIT Second Owner")
    assert _own(h["id"], D(-10))["hri_owner"]["name"] == "AUDIT First Owner"
    assert _own(h["id"], D(-10))["hri_owner"]["basis"] == "last_observed_before"
    assert _own(h["id"], D(-5))["hri_owner"]["name"] == "AUDIT Second Owner"
    assert {o["owner_name"] for o in _own(h["id"], today())["observations"]} >= {"AUDIT First Owner", "AUDIT Second Owner"}


def test_verified_shares_decide_billing_and_placeholders_are_never_owners():
    h, p = new_horse(), new_horse()
    acc = {"id": f"AUDIT_acc_{uuid.uuid4().hex[:6]}", "name": "AUDIT Syndicate", "external_ref": "YM12345"}
    DB.accounts.insert_one(dict(acc))
    DB.horse_owners.insert_one({"id": f"AUDIT_{uuid.uuid4()}", "horse_id": h["id"], "account_id": acc["id"], "share": "1", "from": "2020-01-01", "to": None})
    _obs(h["id"], today(), "AUDIT Syndicate HRI")
    o = _own(h["id"], today())
    assert o["allocation"]["status"] == "complete" and o["verified_shares"] and o["hri_owner"]["name"] == "AUDIT Syndicate HRI"
    DB.hri_owner_observations.insert_one({"horse_id": p["id"], "observed_on": today(), "owner_key": "owner not registered", "owner_name": "Owner not Registered",
                                          "owner_verified": False, "source": "hri_sync", "created_at": D(0)})
    q = _own(p["id"], today())
    assert q["hri_owner"] is None and q["allocation"]["reason"] == "No owner on record for this date"


def test_observations_are_never_overwritten():
    from ownership import observe
    from test_audit_findings import LOOP
    hid = f"AUDIT_h_{uuid.uuid4().hex[:6]}"
    for owner in ("AUDIT A", "AUDIT B", "AUDIT A"):
        LOOP.run_until_complete(observe(hid, {"owner": owner, "owner_account": None}, today(), "hri_sync"))
    assert sorted(o["owner_name"] for o in DB.hri_owner_observations.find({"horse_id": hid})) == ["AUDIT A", "AUDIT B"]


def test_distances_are_kilometres_and_old_mile_entries_are_converted_not_rewritten():
    h = new_horse()
    tid = f"custom|AUDIT_legacy_{uuid.uuid4().hex[:8]}"  # a trip saved before the change, in miles
    DB.transport_trips.insert_one({"id": tid, "kind": "custom", "date": today(), "racecourse": "AUDIT Legacy Fethard", "destination": "AUDIT Legacy Fethard",
                                   "horse_ids": [h["id"]], "staff_ids": [], "driver_miles": {"value": 100, "by": "AUDIT", "at": D(0), "kind": "total_trip"}, "miles_one_way": None})
    t = next(x for x in call(DRIVER, "GET", f"/api/portal/transport?date={today()}").json()["trips"] if x["id"] == tid)
    assert t["driver_km"]["value"] == 160.9 and t["driver_km"]["entered_miles"] == 100 and "driver_miles" not in t
    assert DB.transport_trips.find_one({"id": tid})["driver_miles"]["value"] == 100  # the original entry is kept as typed
    assert call(DRIVER, "POST", "/api/portal/transport/miles", json={"date": today(), "trip_id": tid, "miles": 10}).json()  # an older app version sending miles
    t = next(x for x in call(DRIVER, "GET", f"/api/portal/transport?date={today()}").json()["trips"] if x["id"] == tid)
    assert t["driver_km"]["value"] == 16.1
    r = call("demo_trainer", "POST", "/api/accounts/racecourses", json={"name": "AUDIT Course", "km": 150}).json()
    assert next(c for c in r if c["name"] == "AUDIT Course")["km"] == 150 and all("miles" not in c for c in r)
