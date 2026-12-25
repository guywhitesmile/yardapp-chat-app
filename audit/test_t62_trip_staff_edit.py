"""Driver edits the staff travelling (fictional, yardapp_audit only): remove a sick groom, add a replacement, on the same journey (same trip ID),
racing and custom; no duplicates; the planned list in the instruction is kept; every change is recorded; Dailies follow; only staff
confirmed as travelled reach Accounts; no edits after a custom trip is completed."""
from test_journeys import DB, call, structured, today
from test_independent_portal_matrix import new_horse, json_ok, TRAINER
from test_t60_two_drivers import A, B, second_driver, settle

COURSE = "Ballinrobe Racecourse"  # a course no other test uses


def test_driver_swaps_staff_on_the_same_racing_journey():
    second_driver()
    staff = list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_"}}, {"_id": 0, "user_id": 1, "name": 1}).limit(3))
    sick, keep, repl = staff
    h = new_horse()
    DB.hri_declarations.insert_one({"key": f"{today()}|{COURSE}|{h['name'].casefold()}", "date": today(), "racecourse": COURSE, "horse_id": h["id"],
                                    "horse_name": h["name"], "active": True, "fixture": "audit", "race": "1", "off_time": "3:05PM"})
    m = json_ok(structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": COURSE, "staff_ids": [sick["user_id"], keep["user_id"]], "driver_id": B}], channel="Racing"))
    trip = lambda: next(t for t in json_ok(call(B, "GET", f"/api/portal/transport?date={today()}"))["trips"] if t["racecourse"] == COURSE)  # noqa: E731
    t0 = trip()
    edit = lambda u, action, sid: call(u, "POST", "/api/portal/transport/staff", json={"date": today(), "trip_id": t0["id"], "action": action, "staff_id": sid})  # noqa: E731
    assert edit(B, "add", keep["user_id"]).status_code == 409  # no duplicates
    assert edit(B, "remove", "nobody").status_code == 404
    r = json_ok(edit(B, "remove", sick["user_id"]))
    assert r["id"] == t0["id"] and [s["id"] for s in r["staff"]] == [keep["user_id"]]
    r = json_ok(edit(B, "add", repl["user_id"]))
    assert r["id"] == t0["id"] and {s["id"] for s in r["staff"]} == {keep["user_id"], repl["user_id"]}
    assert len([t for t in json_ok(call(B, "GET", f"/api/portal/transport?date={today()}"))["trips"] if t["racecourse"] == COURSE]) == 1  # no new journey
    hist = r["history"]
    assert [(x["action"], x["id"], x["by"]) for x in hist] == [("staff_remove", sick["user_id"], "Second Driver (fictional)"), ("staff_add", repl["user_id"], "Second Driver (fictional)")] and all(x["at"] for x in hist)
    # the original planned staff list stays on the Going Racing instruction
    e = DB.structured_entries.find_one({"message_id": m["id"], "horse_id": h["id"]})
    assert [s["id"] for s in e["values"]["staff"]] == [sick["user_id"], keep["user_id"]]
    # Dailies follow the change
    d = next(x for x in json_ok(call(TRAINER, "GET", f"/api/dailies2?date={today()}"))["trips"] if x["id"] == t0["id"])
    assert {s["id"] for s in d["staff"]} == {keep["user_id"], repl["user_id"]} and [x["action"] for x in d["history"]] == ["staff_remove", "staff_add"]
    # a removed and re-added person starts unconfirmed
    tick = lambda kind, i, **kw: json_ok(call(B, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": COURSE, "trip_id": t0["id"], "kind": kind, "id": i, **kw}))  # noqa: E731
    tick("staff", repl["user_id"], went=True)
    json_ok(edit(B, "remove", repl["user_id"]))
    r = json_ok(edit(B, "add", repl["user_id"]))
    assert not next(s for s in r["staff"] if s["id"] == repl["user_id"]).get("went")
    assert edit(B, "add", repl["user_id"]).status_code == 409
    # confirmed travel only: horse and the replacement ticked, the kept groom not ticked
    tick("horse", h["id"], went=True, weight_kg=498)
    tick("staff", repl["user_id"], went=True)
    settle(B, t0["id"])  # the kept groom is marked as not travelled
    json_ok(call(B, "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": t0["id"], "action": "complete"}))
    acc = [t for s in json_ok(call(TRAINER, "GET", f"/api/accounts/day?date={today()}"))["sections"] if s["key"] == "racing_transport" for t in s["trips"] if t["racecourse"] == COURSE]
    assert len(acc) == 1 and acc[0]["staff"] == [repl["name"]] and [x["id"] for x in acc[0]["horses"]] == [h["id"]] and acc[0]["horses"][0]["weight_kg"] == 498
    assert edit(B, "remove", repl["user_id"]).status_code == 409  # completed: only the office corrects it


def test_driver_edits_staff_on_a_custom_trip_until_completed():
    second_driver()
    staff = list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_"}}, {"_id": 0, "user_id": 1, "name": 1}).limit(2))
    h = new_horse()
    body = {"client_id": f"AUDIT_T62_{h['id']}", "date": today(), "destination": "AUDIT Staff Swap Clinic", "horse_ids": [h["id"]], "staff_ids": [staff[0]["user_id"]], "total_km": 60}
    t = next(x for x in json_ok(call(A, "POST", "/api/portal/transport/custom", json=body))["trips"] if [y["id"] for y in x["horses"]] == [h["id"]])
    edit = lambda action, sid: call(A, "POST", "/api/portal/transport/staff", json={"date": today(), "trip_id": t["id"], "action": action, "staff_id": sid})  # noqa: E731
    json_ok(edit("remove", staff[0]["user_id"]))
    r = json_ok(edit("add", staff[1]["user_id"]))
    assert r["id"] == t["id"] and [s["id"] for s in r["staff"]] == [staff[1]["user_id"]] and r["kind"] == "custom" and r["driver_km"]["value"] == 60
    assert DB.transport_trips.find_one({"id": t["id"]})["staff_ids"] == [staff[0]["user_id"]]  # the planned list is kept
    json_ok(call(A, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": t["racecourse"], "trip_id": t["id"], "kind": "horse", "id": h["id"], "went": True}))
    json_ok(call(A, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": t["racecourse"], "trip_id": t["id"], "kind": "staff", "id": staff[1]["user_id"], "went": True}))
    json_ok(call(A, "POST", "/api/portal/transport/custom/action", json={"date": today(), "trip_id": t["id"], "action": "complete"}))
    assert edit("add", staff[0]["user_id"]).status_code == 409  # completed: no more changes
    acc = [x for s in json_ok(call(TRAINER, "GET", f"/api/accounts/day?date={today()}"))["sections"] if s["key"] == "racing_transport" for x in s["trips"] if x["id"] == f"trip:{t['id']}"]
    assert len(acc) == 1 and acc[0]["staff"] == [staff[1]["name"]]
