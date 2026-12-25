"""Two drivers to the same racecourse on the same day: each driver ticks the horses they carried and gets their own journey
(own trip id, horses, staff, km), with no lorry numbers. Fictional data in yardapp_audit only."""
from test_journeys import DB, call, structured, today
from test_independent_portal_matrix import new_horse, json_ok, TRAINER

A, B = "audit_driver", "audit_driver_b"
COURSE = "Gowran Park"  # a course no other test uses

def second_driver():
    d = DB.users.find_one({"user_id": A}, {"_id": 0})
    DB.users.update_one({"user_id": B}, {"$set": {**{k: v for k, v in d.items() if k not in ("user_id", "id", "name", "email")}, "user_id": B, "id": B,
                                                  "name": "Second Driver (fictional)", "email": f"{B}@example.invalid"}}, upsert=True)  # a second fictional driver (audit DB only)


def settle(user, trip_id, day=None):
    """What the driver confirms before Trip completed: anyone not ticked stayed home (marked explicitly, never assumed)."""
    x = next(y for y in json_ok(call(user, "GET", f"/api/portal/transport?date={day or today()}"))["trips"] if y["id"] == trip_id)
    for kind, rows in (("horse", x["horses"]), ("staff", x["staff"])):
        for r in rows:
            if r.get("went") is None:
                json_ok(call(user, "POST", "/api/portal/transport/tick", json={"date": day or today(), "racecourse": x["racecourse"], "trip_id": trip_id, "kind": kind, "id": r["id"], "went": False}))


def tick(user, trip, h, **kw):
    return call(user, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": COURSE, "trip_id": trip, "kind": "horse", "id": h["id"], **kw})


def day_trips(user=A):
    return [t for t in json_ok(call(user, "GET", f"/api/portal/transport?date={today()}"))["trips"] if t["racecourse"] == COURSE]


def test_two_drivers_same_racecourse_keep_separate_journeys():
    second_driver()
    hs = [new_horse() for _ in range(4)]
    staff = list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_staff|^demo_"}}, {"_id": 0, "user_id": 1, "name": 1}).limit(2))
    assert len(staff) == 2
    for h in hs:
        DB.hri_declarations.insert_one({"key": f"{today()}|{COURSE}|{h['name'].casefold()}", "date": today(), "racecourse": COURSE, "horse_id": h["id"],
                                        "horse_name": h["name"], "active": True, "fixture": "audit", "race": "1", "off_time": "1:00PM"})
    json_ok(structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": COURSE,
                                                         "staff_ids": [s["user_id"] for s in staff], "staff_names": [s["name"] for s in staff]} for h in hs], channel="Racing"))
    (t1,) = day_trips()
    # driver A carries horses 0 and 1
    for h, kg in ((hs[0], 501), (hs[1], 512)):
        json_ok(tick(A, t1["id"], h, went=True, weight_kg=kg))
    json_ok(call(A, "POST", "/api/portal/transport/miles", json={"date": today(), "trip_id": t1["id"], "km": 210}))
    json_ok(call(A, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": COURSE, "trip_id": t1["id"], "kind": "staff", "id": staff[0]["user_id"], "went": True}))
    # driver B carries horses 2 and 3: ticking them on A's journey moves them to B's own journey
    r = json_ok(tick(B, t1["id"], hs[2], went=True, weight_kg=530))
    assert r["id"] != t1["id"] and r["driver"] == "Second Driver (fictional)"
    assert json_ok(tick(B, t1["id"], hs[3], went=True))["id"] == r["id"]  # joins B's journey, not a third one
    json_ok(call(B, "POST", "/api/portal/transport/miles", json={"date": today(), "trip_id": r["id"], "km": 190}))
    json_ok(call(B, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": COURSE, "trip_id": r["id"], "kind": "staff", "id": staff[1]["user_id"], "went": True}))
    # B cannot take a horse A already recorded; an office correction never starts a journey
    assert tick(B, t1["id"], hs[0], went=True).status_code == 409
    assert tick(TRAINER, r["id"], hs[3], weight_kg=544).status_code == 200
    ts = {t["driver"]: t for t in day_trips()}
    a, b = ts["Lorry Driver (fictional)"], ts["Second Driver (fictional)"]
    assert len(day_trips()) == 2 and a["id"] == t1["id"]
    assert {h["id"] for h in a["horses"]} == {hs[0]["id"], hs[1]["id"]} and {h["id"] for h in b["horses"]} == {hs[2]["id"], hs[3]["id"]}
    assert all(h["went"] for h in a["horses"] + b["horses"])
    assert a["driver_km"]["value"] == 210 and b["driver_km"]["value"] == 190
    assert {s["id"] for s in a["staff"] if s.get("went")} == {staff[0]["user_id"]} and {s["id"] for s in b["staff"] if s.get("went")} == {staff[1]["user_id"]}
    assert next(h for h in b["horses"] if h["id"] == hs[3]["id"])["weight_kg"] == 544
    # Dailies and Accounts show the same two journeys, each with its own horses, driver and km
    daily = {t["id"]: t for t in json_ok(call(TRAINER, "GET", f"/api/dailies2?date={today()}"))["trips"] if t["racecourse"] == COURSE}
    assert set(daily) == {a["id"], b["id"]}
    for u, x in ((A, a), (B, b)):
        settle(u, x["id"])
        json_ok(call(u, "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": x["id"], "action": "complete"}))
    acc = {t["id"]: t for s in json_ok(call(TRAINER, "GET", f"/api/accounts/day?date={today()}"))["sections"] if s["key"] == "racing_transport" for t in s["trips"] if t["racecourse"] == COURSE}
    assert set(acc) == {f"trip:{a['id']}", f"trip:{b['id']}"}
    aa, bb = acc[f"trip:{a['id']}"], acc[f"trip:{b['id']}"]
    assert (aa["driver"], aa["driver_km"]["value"], {h["id"] for h in aa["horses"]}) == ("Lorry Driver (fictional)", 210, {hs[0]["id"], hs[1]["id"]})
    assert (bb["driver"], bb["driver_km"]["value"], {h["id"] for h in bb["horses"]}) == ("Second Driver (fictional)", 190, {hs[2]["id"], hs[3]["id"]})
    assert aa["staff"] == [staff[0]["name"]] and bb["staff"] == [staff[1]["name"]]
    # each horse's travel record names its own journey
    for h, tid in ((hs[0], a["id"]), (hs[2], b["id"])):
        ev = DB.horse_events.find_one({"horse_ids": h["id"], "type": "transport.travelled"}) or DB.events.find_one({"horse_ids": h["id"], "type": "transport.travelled"})
        assert ev is None or (ev.get("ref") or {}).get("id") == tid


def test_two_drivers_custom_trips_same_destination_stay_separate():
    second_driver()
    h1, h2 = new_horse(), new_horse()
    out = []
    for user, h, km in ((A, h1, 100), (B, h2, 104)):
        body = {"client_id": f"AUDIT_{h['id']}", "date": today(), "destination": "AUDIT Kildare Equine", "horse_ids": [h["id"]], "total_km": km}
        trip = next(x for x in json_ok(call(user, "POST", "/api/portal/transport/custom", json=body))["trips"] if [y["id"] for y in x["horses"]] == [h["id"]])
        json_ok(call(user, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": trip["racecourse"], "trip_id": trip["id"], "kind": "horse", "id": h["id"], "went": True}))
        out.append(trip["id"])
    json_ok(call(A, "POST", "/api/portal/transport/custom/action", json={"date": today(), "trip_id": out[0], "action": "complete"}))
    ts = {t["id"]: t for t in json_ok(call(A, "GET", f"/api/portal/transport?date={today()}"))["trips"] if t["id"] in out}
    assert len(ts) == 2 and ts[out[0]]["completed"] and not ts[out[1]].get("completed")
    assert ts[out[0]]["driver_km"]["value"] == 100 and ts[out[1]]["driver_km"]["value"] == 104
