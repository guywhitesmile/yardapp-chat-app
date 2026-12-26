"""Any active, approved employee can be assigned to drive a journey (fictional, yardapp_audit only). They see and record only the
journeys assigned to them, hear about them, and lose access when reassigned; they never get the Driver role or other journeys."""
from test_audit_findings import LOOP
from test_t63_transport_workflow import (A, B, OFFICE, TRAINER, DB, second_driver, course, declare, go_racing, trips, tick, post, acc, events,
                                         json_ok, call, today, relevant)

Y = "audit_yard_driver"  # yard staff, no Driver role at all


def yard():
    DB.users.update_one({"user_id": Y}, {"$set": {"name": "Yard Hand Two (fictional)", "role": "yard_staff", "active": True, "extra_roles": []}}, upsert=True)


def mine(u):
    return json_ok(call(u, "GET", f"/api/portal/transport?date={today()}"))["trips"]


def test_staff_list_offers_every_active_employee_for_driving():
    yard()
    roster = {u["user_id"]: u for u in json_ok(call(TRAINER, "GET", "/api/portal/staff"))}
    assert Y in roster and roster[Y]["is_driver"] is False


def test_non_driver_assigned_records_only_their_journey_then_loses_it_on_reassignment(monkeypatch):
    import notify_ops
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    yard()
    second_driver()
    assert call(Y, "GET", f"/api/portal/transport?date={today()}").status_code == 403  # nothing assigned yet
    assert json_ok(call(Y, "GET", "/api/me"))["transport_assigned"] is False
    c = course("ANY driver")
    h1, h2, h3 = declare(c, 3)
    m = go_racing(c, [h1, h2], driver=Y)
    go_racing(c, [h3], driver=A)  # another driver's journey, same racecourse and day
    LOOP.run_until_complete(notify_ops.work_requested(m["id"], {"user_id": OFFICE}))
    got = list(DB.notifications.find({"dedupe_key": {"$regex": "^req:" + m["id"] + ":transport:"}}, {"_id": 0}))
    assert {n["user_id"] for n in got} == {Y} and all(relevant(n) for n in got)
    me = json_ok(call(Y, "GET", "/api/me"))
    assert me["transport_assigned"] is True and "portal.transport" not in me["perms"] and me["role"] == "yard_staff"
    (t,) = mine(Y)
    other = next(x for x in trips(c=c) if x["id"] != t["id"])
    assert {h["id"] for h in t["horses"]} == {h1["id"], h2["id"]} and t["assigned_driver"]["id"] == Y and t["can_edit"]
    assert other["id"] not in {x["id"] for x in mine(Y)}
    assert tick(Y, other, "horse", h3["id"], went=True).status_code == 403  # never another driver's journey
    assert call(Y, "POST", "/api/portal/transport/custom", json={"date": today(), "destination": "AUDIT x", "horse_ids": [h1["id"]], "client_id": "AUDIT_any_driver_1"}).status_code == 403
    assert post(Y, "action", t, action="reassign", driver_id=Y).status_code == 403  # office actions stay office-only
    json_ok(tick(Y, t, "horse", h1["id"], went=True, weight_kg=505))
    json_ok(tick(Y, t, "horse", h2["id"], went=False, reason="Lame"))
    json_ok(post(Y, "miles", t, km=240))
    json_ok(post(Y, "action", t, action="complete"))
    (t,) = [x for x in trips(c=c) if x["id"] == t["id"]]
    assert t["driver"] == "Yard Hand Two (fictional)" and t["completed"]["by"] == "Yard Hand Two (fictional)"
    (row,) = acc(t["id"])
    assert row["driver"] == "Yard Hand Two (fictional)" and [h["id"] for h in row["horses"]] == [h1["id"]]
    assert any(e.startswith("Travelled to") for e in events(h1["id"])) and any("Lame" in e for e in events(h2["id"]))
    assert tick(Y, t, "horse", h1["id"], went=False).status_code == 409  # completed: only the office corrects it
    assert {x["id"] for x in mine(Y)} == {t["id"]}  # they can still see their own completed journey
    # a second journey reassigned away from them: gone from their portal, refused, and its alert no longer relevant
    c2 = course("ANY reassign")
    (h4,) = declare(c2, 1)
    go_racing(c2, [h4], driver=Y)
    (t2,) = trips(c=c2)
    json_ok(post(OFFICE, "action", t2, action="reassign", driver_id=B, reason="Yard hand needed at home"))
    assert t2["id"] not in {x["id"] for x in mine(Y)}
    assert tick(Y, t2, "horse", h4["id"], went=True).status_code == 403
    # and back: the office reassigns to the non-driver, who is told
    import portals
    o = DB.users.find_one({"user_id": OFFICE}, {"_id": 0})
    LOOP.run_until_complete(portals.journey_action(portals.JourneyActionIn(date=today(), trip_id=t2["id"], action="reassign", driver_id=Y, reason="Back"), o))
    n = DB.notifications.find_one({"user_id": Y, "dedupe_key": {"$regex": f"^tchg:assign:.*{t2['id']}"}}, {"_id": 0})
    assert n and relevant(n)
    assert t2["id"] in {x["id"] for x in mine(Y)}
    assert DB.users.find_one({"user_id": Y})["role"] == "yard_staff" and not DB.users.find_one({"user_id": Y}).get("extra_roles")


def test_two_journeys_same_destination_one_driver_one_non_driver():
    yard()
    second_driver()
    c = course("ANY same dest")
    h1, h2 = declare(c, 2)
    go_racing(c, [h1], driver=A)
    go_racing(c, [h2], driver=Y)
    ts = trips(c=c)
    assert len(ts) == 2 and len({x["id"] for x in ts}) == 2
    (ty,) = [x for x in mine(Y) if x["racecourse"] == c]
    ta = next(x for x in ts if x["id"] != ty["id"])
    json_ok(tick(Y, ty, "horse", h2["id"], went=True))
    json_ok(post(Y, "action", ty, action="complete"))
    json_ok(tick(A, ta, "horse", h1["id"], went=True))
    json_ok(post(A, "action", ta, action="complete"))
    assert acc(ty["id"])[0]["driver"] == "Yard Hand Two (fictional)" and acc(ta["id"])[0]["driver"] == "Lorry Driver (fictional)"
    assert [h["id"] for h in acc(ty["id"])[0]["horses"]] == [h2["id"]] and [h["id"] for h in acc(ta["id"])[0]["horses"]] == [h1["id"]]


def test_unconfirmed_trip_reminder_reaches_the_assigned_non_driver_only_for_their_journey():
    import notify_ops
    yard()
    c = course("ANY reminder")
    (h,) = declare(c, 1)
    go_racing(c, [h], driver=Y)
    o = LOOP.run_until_complete(notify_ops.outstanding(today()))
    lines = LOOP.run_until_complete(notify_ops.reminder_lines(today(), o))
    mine_open = [t for t in o["transport"] if (t.get("assigned_driver") or {}).get("id") == Y]
    assert Y in lines and f"{len(mine_open)} trip{'s' if len(mine_open) != 1 else ''} not confirmed" in lines[Y][0]
    assert sum("trip" in x for x in lines[Y][0]) == 1  # one trip line, for their own journeys only
    assert "demo_accounts" not in lines or not any("trip" in x for x in lines["demo_accounts"][0])



def test_when_i_work_staff_without_login_can_be_chosen_as_driver_like_staff():
    W = "wiw:AUDIT_wiw_driver"
    DB.staff_directory.update_one({"id": W}, {"$set": {"id": W, "name": "AUDIT Rota Driver (fictional)", "source": "wheniwork", "active": True, "positions": ["Yard"]}}, upsert=True)
    roster = {u["user_id"]: u for u in json_ok(call(TRAINER, "GET", "/api/portal/staff"))}
    assert roster[W]["role"] == "wheniwork"
    second_driver()
    c = course("ANY wiw driver")
    (h,) = declare(c, 1)
    m = go_racing(c, [h], driver=W)
    (e,) = DB.structured_entries.find({"message_id": m["id"]}, {"_id": 0, "values.driver": 1})
    assert e["values"]["driver"] == {"id": W, "name": "AUDIT Rota Driver (fictional)"}
    (t,) = trips(c=c)
    assert t["assigned_driver"] == {"id": W, "name": "AUDIT Rota Driver (fictional)"}
    json_ok(post(OFFICE, "action", t, action="reassign", driver_id=A, reason="Swap"))
    (t,) = trips(c=c)
    json_ok(post(OFFICE, "action", t, action="reassign", driver_id=W, reason="Back to the rota driver"))
    assert trips(c=c)[0]["assigned_driver"]["id"] == W
    assert post(OFFICE, "action", t, action="reassign", driver_id="wiw:AUDIT_nobody", reason="x").status_code == 422
