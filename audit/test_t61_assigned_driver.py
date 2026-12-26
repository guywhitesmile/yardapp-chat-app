"""Going Racing with an assigned driver and staff (fictional, yardapp_audit only): the structured message carries them, the assigned
driver is alerted and gets that journey (horses and staff pre-filled, planned until ticked), reassignment moves the horse,
and only confirmed travel reaches Accounts."""
from test_journeys import DB, call, structured, today
from test_audit_findings import LOOP
from test_independent_portal_matrix import new_horse, json_ok, TRAINER
from test_t60_two_drivers import A, B, second_driver, settle

COURSE = "Sligo Racecourse"  # a course no other test uses


def declare(hs):
    for h in hs:
        DB.hri_declarations.insert_one({"key": f"{today()}|{COURSE}|{h['name'].casefold()}", "date": today(), "racecourse": COURSE, "horse_id": h["id"],
                                        "horse_name": h["name"], "active": True, "fixture": "audit", "race": "1", "off_time": "2:15PM"})


def post(hs, driver=None, staff=()):
    return json_ok(structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": COURSE, "staff_ids": [s["user_id"] for s in staff],
                                                               **({"driver_id": driver} if driver else {})} for h in hs], channel="Racing"))


def course_trips():
    return [t for t in json_ok(call(A, "GET", f"/api/portal/transport?date={today()}"))["trips"] if t["racecourse"] == COURSE]


def test_assigned_driver_staff_alert_reassign_and_confirmed_only(monkeypatch):
    import notify_ops
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    second_driver()
    staff = list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_"}}, {"_id": 0, "user_id": 1, "name": 1}).limit(3))
    h1, h2, h3 = new_horse(), new_horse(), new_horse()
    declare([h1, h2, h3])
    # anyone active and approved can drive (Driver need not be their role); someone not yet approved cannot; the driver is optional
    DB.users.update_one({"user_id": "AUDIT_pending_driver"}, {"$set": {"name": "AUDIT Pending", "role": "pending"}}, upsert=True)
    bad = structured("demo_racing", "going_racing", [{"horse_id": h1["id"], "race_date": today(), "racecourse": COURSE, "driver_id": "AUDIT_pending_driver"}], channel="Racing")
    assert bad.status_code == 422
    m = post([h1, h2], driver=B, staff=staff[:2])
    e = DB.structured_entries.find_one({"message_id": m["id"], "horse_id": h1["id"]})
    assert e["values"]["driver"] == {"id": B, "name": "Second Driver (fictional)"} and [s["id"] for s in e["values"]["staff"]] == [s["user_id"] for s in staff[:2]]
    assert "driver Second Driver (fictional)" in (DB.messages.find_one({"id": m["id"]}) or {}).get("text", "")
    LOOP.run_until_complete(notify_ops.work_requested(m["id"], {"user_id": "demo_racing"}))
    got = {n["user_id"] for n in DB.notifications.find({"dedupe_key": {"$regex": "^req:" + m["id"] + ":transport:"}})}
    assert got == {B}  # only the assigned driver
    m2 = post([h3])  # no driver yet: every driver hears, as before
    LOOP.run_until_complete(notify_ops.work_requested(m2["id"], {"user_id": "demo_racing"}))
    assert {A, B} <= {n["user_id"] for n in DB.notifications.find({"dedupe_key": {"$regex": "^req:" + m2["id"] + ":transport:"}})}
    ts = course_trips()
    mine = next(t for t in ts if (t.get("planned_driver") or {}).get("id") == B)
    assert {h["id"] for h in mine["horses"]} == {h1["id"], h2["id"]} and {s["id"] for s in mine["staff"]} == {s["user_id"] for s in staff[:2]}
    assert not any(h.get("went") for h in mine["horses"]) and not mine.get("driver")  # planned, not yet confirmed
    other = next(t for t in ts if t["id"] != mine["id"])
    assert {h["id"] for h in other["horses"]} == {h3["id"]}
    # nothing is charged until travel is confirmed
    acc = lambda: [t for s in json_ok(call(TRAINER, "GET", f"/api/accounts/day?date={today()}"))["sections"] if s["key"] == "racing_transport" for t in s["trips"] if t["racecourse"] == COURSE]  # noqa: E731
    assert not acc()
    # reassignment: a new instruction puts h2 with driver A; A is alerted and h2 moves to A's journey
    m3 = post([h2], driver=A, staff=staff[2:3])
    LOOP.run_until_complete(notify_ops.work_requested(m3["id"], {"user_id": "demo_racing"}))
    assert {n["user_id"] for n in DB.notifications.find({"dedupe_key": {"$regex": "^req:" + m3["id"] + ":transport:"}})} == {A}
    ts = {(t.get("planned_driver") or {}).get("id"): t for t in course_trips()}
    assert {h["id"] for h in ts[B]["horses"]} == {h1["id"]} and h2["id"] in {h["id"] for h in ts[A]["horses"]}
    # B confirms h1 and one of two staff; A confirms h2 with a weight and km
    tick = lambda u, t, kind, i, **kw: json_ok(call(u, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": COURSE, "trip_id": t["id"], "kind": kind, "id": i, **kw}))  # noqa: E731
    tick(B, ts[B], "horse", h1["id"], went=True, weight_kg=505)
    tick(B, ts[B], "staff", staff[0]["user_id"], went=True)
    tick(A, ts[A], "horse", h2["id"], went=True, weight_kg=520)
    json_ok(call(A, "POST", "/api/portal/transport/miles", json={"date": today(), "trip_id": ts[A]["id"], "km": 240}))
    assert not acc()  # ticked, not yet confirmed complete
    for u in (A, B):
        settle(u, ts[u]["id"])
        json_ok(call(u, "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": ts[u]["id"], "action": "complete"}))
    rows = {t["driver"]: t for t in acc()}
    assert set(rows) == {"Second Driver (fictional)", "Lorry Driver (fictional)"}
    assert [h["id"] for h in rows["Second Driver (fictional)"]["horses"]] == [h1["id"]] and rows["Second Driver (fictional)"]["staff"] == [staff[0]["name"]]  # confirmed only
    assert [h["id"] for h in rows["Lorry Driver (fictional)"]["horses"]] == [h2["id"]] and rows["Lorry Driver (fictional)"]["driver_km"]["value"] == 240
    assert all(h3["id"] not in {h["id"] for h in r["horses"]} for r in rows.values())  # h3 never confirmed, never charged
