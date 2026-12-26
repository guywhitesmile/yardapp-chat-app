"""Transport amendment and confirmation workflow (fictional, yardapp_audit only). The office plans, the driver records what
happened, Accounts follows confirmed travel only; every change stays on the same journey record with its history."""
import threading
import uuid

from test_journeys import DB, D, call, structured, today
from test_audit_findings import LOOP
from test_independent_portal_matrix import new_horse, json_ok, TRAINER
from test_t60_two_drivers import A, B, second_driver, settle

OFFICE = "demo_racing"
AN, BN = "Lorry Driver (fictional)", "Second Driver (fictional)"


def course(tag, km=120):
    name = f"AUDIT {tag} Park"
    json_ok(call(TRAINER, "POST", "/api/accounts/racecourses", json={"name": name, "km": km}))
    return name


def declare(c, n):
    hs = [new_horse() for _ in range(n)]
    for h in hs:
        DB.hri_declarations.insert_one({"key": f"{today()}|{c}|{h['name'].casefold()}", "date": today(), "racecourse": c, "horse_id": h["id"], "horse_name": h["name"],
                                        "active": True, "fixture": "audit", "race": "1", "off_time": "2:00PM"})
    return hs


def staff(n):
    return list(DB.users.find({"role": {"$nin": ["pending", "visiting_vet", "driver", "admin"]}, "active": {"$ne": False}, "user_id": {"$regex": "^demo_"}},
                              {"_id": 0, "user_id": 1, "name": 1}).sort("user_id", 1).limit(n))


def go_racing(c, hs, driver=None, people=()):
    return json_ok(structured(OFFICE, "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": c, "staff_ids": [s["user_id"] for s in people],
                                                         **({"driver_id": driver} if driver else {})} for h in hs], channel="Racing"))


def trips(u=A, day=None, c=None):
    return [t for t in json_ok(call(u, "GET", f"/api/portal/transport?date={day or today()}"))["trips"] if c is None or t["racecourse"] == c]


def post(u, path, t, **kw):
    return call(u, "POST", f"/api/portal/transport/{path}", json={"date": kw.pop("date", today()), "trip_id": t["id"], **kw})


def tick(u, t, kind, i, **kw):
    return call(u, "POST", "/api/portal/transport/tick", json={"date": today(), "racecourse": t["racecourse"], "trip_id": t["id"], "kind": kind, "id": i, **kw})


def acc(trip_id, day=None):
    return [x for s in json_ok(call(TRAINER, "GET", f"/api/accounts/day?date={day or today()}"))["sections"] if s["key"] == "racing_transport" for x in s["trips"] if x["id"] == f"trip:{trip_id}"]


def events(hid):
    return [e["summary"] for e in DB.events.find({"horse_ids": hid, "type": {"$regex": "^transport"}}, {"_id": 0, "summary": 1}).sort("recorded_at", 1)]


def alerts(prefix, user):
    return list(DB.notifications.find({"user_id": user, "dedupe_key": {"$regex": "^" + prefix}}, {"_id": 0}))


def relevant(n):
    import notify_ops
    u = DB.users.find_one({"user_id": n["user_id"]}, {"_id": 0})
    return LOOP.run_until_complete(notify_ops._work_relevant(n, u))


def office_action(t, **kw):
    """The office action run in-process with notifications on (the audit server keeps them off), so the alert it sends is checked."""
    import portals
    m = DB.users.find_one({"user_id": OFFICE}, {"_id": 0})
    return LOOP.run_until_complete(portals.journey_action(portals.JourneyActionIn(date=kw.pop("date", today()), trip_id=t["id"], **kw), m))


def test_s1_combined_reassign_staff_swap_didnt_travel_non_runner_km_note(monkeypatch):
    """Assigned driver changes, two staff replaced, one horse stays home, one travels then becomes a non-runner, km differ."""
    import notify_ops
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    second_driver()
    c = course("S1", km=120)
    h1, h2, h3 = declare(c, 3)
    s = staff(5)
    m = go_racing(c, [h1, h2, h3], driver=B, people=s[:3])
    LOOP.run_until_complete(notify_ops.work_requested(m["id"], {"user_id": OFFICE}))
    b_alert = alerts(f"req:{m['id']}:transport:", B)
    assert b_alert and relevant(b_alert[0])
    (t,) = trips(c=c)
    assert t["assigned_driver"]["id"] == B and not t["can_edit"]  # A sees it, cannot touch it
    assert tick(A, t, "horse", h1["id"], went=True).status_code == 403
    # B is unavailable: the office reassigns the same journey to A
    r = office_action(t, action="reassign", driver_id=A, reason="Off sick")
    assert r["trips"]
    (t,) = trips(c=c)
    assert t["assigned_driver"]["id"] == A and t["can_edit"]
    assert alerts("tchg:assign:", A) and relevant(alerts("tchg:assign:", A)[-1])
    assert not relevant(b_alert[0])  # B's earlier alert is no longer pushed: the journey is not theirs
    assert tick(B, t, "horse", h1["id"], went=True).status_code == 403  # B had it open: stale, refused, not lost
    assert post(B, "action", t, action="complete").status_code == 403
    # A replaces two staff, records what happened
    for x in s[:2]:
        assert post(A, "staff", t, action="remove", staff_id=x["user_id"]).status_code == 200
    for x in s[3:5]:
        assert post(A, "staff", t, action="add", staff_id=x["user_id"]).status_code == 200
    assert post(A, "staff", t, action="add", staff_id=s[3]["user_id"]).status_code == 409  # no duplicates
    for x in (s[2], s[3], s[4]):
        json_ok(tick(A, t, "staff", x["user_id"], went=True))
    json_ok(tick(A, t, "horse", h1["id"], went=True, weight_kg=505))
    json_ok(tick(A, t, "horse", h2["id"], went=False, reason="Coughing this morning"))
    json_ok(tick(A, t, "horse", h3["id"], went=True, weight_kg=490))
    DB.hri_results.insert_one({"key": f"{today()}|{c}|{h3['name'].casefold()}", "date": today(), "racecourse": c, "horse_name": h3["name"], "non_runner": True})
    DB.hri_result_meetings.update_one({"date": today(), "racecourse": c}, {"$set": {"complete": True}}, upsert=True)
    json_ok(post(A, "miles", t, km=262))
    json_ok(post(A, "note", t, text="Left the yard 7am"))
    assert not acc(t["id"])  # recorded, not yet confirmed
    json_ok(post(A, "action", t, action="complete"))
    json_ok(post(A, "action", t, action="complete"))  # double tap / resend: harmless
    assert post(B, "action", t, action="complete").status_code in (403, 409)  # already completed, and not B's
    assert post(TRAINER, "action", t, action="complete").status_code == 409
    (t,) = trips(c=c)
    assert t["completed"]["by"] == AN and len(trips(c=c)) == 1  # one journey throughout
    (row,) = acc(t["id"])
    assert [x["id"] for x in row["horses"]] == [h1["id"], h3["id"]]  # h2 stayed home; h3 travelled though it did not run
    assert sorted(row["staff"]) == sorted(x["name"] for x in (s[2], s[3], s[4])) and row["driver"] == AN and row["driver_km"]["value"] == 262 and row["km_return"] == 240
    assert "Left the yard 7am" in row["notes"] and row["amount"] is None and row["chargeability"] == "rule_to_agree"
    assert next(h for h in t["horses"] if h["id"] == h3["id"])["hri"]["ran"] is False
    assert any("Did not travel" in e and "Coughing this morning" in e for e in events(h2["id"]))
    assert any(e.startswith("Travelled") for e in events(h3["id"])) and any("completed" in e for e in events(h3["id"]))
    acts = [x["action"] for x in t["history"]]
    assert acts[0] == "reassign" and acts.count("staff_remove") == 2 and acts.count("staff_add") == 2 and {"tick", "km", "note", "complete"} <= set(acts)
    assert "Reassigned from Second Driver (fictional) to Lorry Driver (fictional) — Off sick" in t["history"][0]["detail"]
    # the original instruction is untouched; Dailies show the current journey
    e = DB.structured_entries.find_one({"message_id": m["id"], "horse_id": h1["id"]})
    assert e["values"]["driver"]["id"] == B and [x["id"] for x in e["values"]["staff"]] == [x["user_id"] for x in s[:3]]
    d = next(x for x in json_ok(call(TRAINER, "GET", f"/api/dailies2?date={today()}"))["trips"] if x["id"] == t["id"])
    assert d["driver"] == AN and d["completed"] and next(h for h in d["horses"] if h["id"] == h2["id"])["reason"] == "Coughing this morning"


def test_s2_office_corrects_a_completed_journey():
    second_driver()
    c = course("S2", km=80)
    h1, h2 = declare(c, 2)
    s = staff(2)
    go_racing(c, [h1, h2], driver=A, people=s[:1])
    (t,) = trips(c=c)
    json_ok(tick(A, t, "horse", h1["id"], went=True, weight_kg=500))
    json_ok(tick(A, t, "staff", s[0]["user_id"], went=True))
    json_ok(post(A, "miles", t, km=150))
    settle(A, t["id"])  # h2 marked as not travelled
    json_ok(post(A, "action", t, action="complete"))
    (before,) = acc(t["id"])
    # the driver can no longer change it
    assert tick(A, t, "horse", h1["id"], weight_kg=505).status_code == 409 and post(A, "miles", t, km=1).status_code == 409
    # the office corrects: weight, missing horse, wrong staff, km, driver attribution
    json_ok(tick(TRAINER, t, "horse", h1["id"], weight_kg=507))
    json_ok(tick(TRAINER, t, "horse", h2["id"], went=True))
    json_ok(post(TRAINER, "staff", t, action="add", staff_id=s[1]["user_id"]))
    json_ok(tick(TRAINER, t, "staff", s[1]["user_id"], went=True))
    json_ok(tick(TRAINER, t, "staff", s[0]["user_id"], went=False))
    json_ok(post(TRAINER, "miles", t, km=164))
    json_ok(post(TRAINER, "action", t, action="reassign", driver_id=B, reason="B drove, A was passenger"))
    (t,) = trips(c=c)
    (row,) = acc(t["id"])  # the same row, updated in place
    assert row["id"] == before["id"] and [x["id"] for x in row["horses"]] == [h1["id"], h2["id"]] and row["horses"][0]["weight_kg"] == 507
    assert row["staff"] == [s[1]["name"]] and row["driver_km"]["value"] == 164 and row["driver"] == BN
    fixes = [x for x in t["history"] if x.get("correction")]
    assert len(fixes) >= 6 and all(x["by"] for x in fixes) and t["completed"]["by"] == AN  # the original confirmation stands
    assert any(x["detail"].startswith("Driver corrected from") for x in fixes)
    assert any(e.startswith("Corrected: Travelled") for e in events(h2["id"]))
    w = DB.measurements.find_one({"client_id": f"trip|{t['id']}|{h1['id']}"})
    assert w["value"] in ("507", "507.0") and [x["value"] for x in w.get("history") or []][-1] == w["value"]  # corrected in place, earlier reading kept in its history
    assert len(acc(t["id"])) == 1


def test_s3_cancel_with_outstanding_confirmation_and_reinstate(monkeypatch):
    import notify_ops
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    c = course("S3")
    (h,) = declare(c, 1)
    go_racing(c, [h], driver=A)
    (t,) = trips(c=c)
    json_ok(tick(A, t, "horse", h["id"], went=True))  # the driver has started recording
    assert post(OFFICE, "action", t, action="cancel").status_code == 422  # a reason is needed
    assert post(A, "action", t, action="cancel", reason="x").status_code == 403  # drivers do not cancel racing journeys
    office_action(t, action="cancel", reason="Meeting abandoned (frost)")
    (t,) = trips(c=c)
    assert t["cancelled"]["reason"] == "Meeting abandoned (frost)" and not t["can_edit"]
    assert tick(A, t, "horse", h["id"], went=False).status_code == 409 and post(A, "action", t, action="complete").status_code == 409
    assert not acc(t["id"])
    o = LOOP.run_until_complete(notify_ops.outstanding(today()))
    assert t["id"] not in [x.get("id") for x in o["transport"]]  # no reminder for a cancelled journey
    n = alerts("tchg:cancel:", A)
    assert n and relevant(n[-1])
    assert any("cancelled" in e for e in events(h["id"]))
    json_ok(post(OFFICE, "action", t, action="reinstate", reason="Inspection passed"))
    (t,) = trips(c=c)
    assert not t["cancelled"] and t["horses"][0]["went"] is True  # what the driver recorded is still there
    json_ok(post(A, "action", t, action="complete"))
    assert len(acc(t["id"])) == 1
    assert [x["action"] for x in t["history"]][-2:] == ["cancel", "reinstate"]


def test_s4_custom_trip_amend_reschedule_and_other_driver_blocked(monkeypatch):
    monkeypatch.setenv("NOTIFICATIONS_OFF", "0")
    second_driver()
    h1, h2, h3 = new_horse(), new_horse(), new_horse()
    body = {"client_id": f"AUDIT_S4_{uuid.uuid4()}", "date": today(), "destination": "AUDIT Fethrd Clinic", "horse_ids": [h1["id"], h2["id"]], "total_km": 70}
    t = next(x for x in json_ok(call(A, "POST", "/api/portal/transport/custom", json=body))["trips"] if x.get("destination") == "AUDIT Fethrd Clinic")
    json_ok(call(A, "POST", "/api/portal/transport/custom", json=body))  # resend after lost signal: still one trip
    assert len([x for x in trips() if x["id"] == t["id"]]) == 1
    assert post(B, "note", t, text="mine").status_code == 403 and tick(B, t, "horse", h1["id"], went=True).status_code == 403  # not B's journey
    json_ok(post(A, "destination", t, text="AUDIT Fethard Clinic"))
    assert post(A, "horse", t, action="add", horse_id=h1["id"]).status_code == 409
    json_ok(post(A, "horse", t, action="add", horse_id=h3["id"]))
    json_ok(post(A, "horse", t, action="remove", horse_id=h2["id"]))
    (t,) = [x for x in trips() if x["id"] == t["id"]]
    assert t["destination"] == "AUDIT Fethard Clinic" and {h["id"] for h in t["horses"]} == {h1["id"], h3["id"]}
    assert DB.transport_trips.find_one({"id": t["id"]})["horse_ids"] == [h1["id"], h2["id"]]  # the original plan is kept
    # racing journeys follow the race date; custom ones can move
    assert post(OFFICE, "action", t, action="reschedule", new_date=D(1)).status_code == 422  # reason needed
    office_action(t, action="reschedule", new_date=D(1), reason="Clinic moved the appointment")
    assert not [x for x in trips() if x["id"] == t["id"]]
    (t2,) = [x for x in trips(day=D(1)) if x["id"] == t["id"]]
    assert t2["history"][-1]["action"] == "reschedule" and alerts("tchg:move:", A)
    assert post(A, "action", t2, action="complete", date=D(1)).status_code == 422  # not before its date
    assert any("moved from" in e for e in events(h1["id"]))


def test_s5_many_journeys_one_day_never_merged():
    second_driver()
    c = course("S5")
    hs = declare(c, 2)
    go_racing(c, hs[:1], driver=A)
    go_racing(c, hs[1:], driver=B)
    racing = trips(c=c)
    assert len(racing) == 2 and len({x["id"] for x in racing}) == 2
    ids = []
    for u in (A, A, B):  # A twice to the same place, B too: three separate journeys
        h = new_horse()
        body = {"client_id": f"AUDIT_S5_{uuid.uuid4()}", "date": today(), "destination": "AUDIT S5 Clinic", "horse_ids": [h["id"]]}
        t = next(x for x in json_ok(call(u, "POST", "/api/portal/transport/custom", json=body))["trips"] if [y["id"] for y in x["horses"]] == [h["id"]])
        json_ok(tick(u, t, "horse", h["id"], went=True))
        ids.append(t["id"])
    assert len(set(ids)) == 3
    json_ok(call(A, "POST", "/api/portal/transport/action", json={"date": today(), "trip_id": ids[0], "action": "complete"}))
    done = {x["id"]: bool(x.get("completed")) for x in trips() if x["id"] in ids}
    assert done == {ids[0]: True, ids[1]: False, ids[2]: False}
    for x in racing:
        u = x["assigned_driver"]["id"]
        json_ok(tick(u, x, "horse", x["horses"][0]["id"], went=True))
        json_ok(post(u, "action", x, action="complete"))
    assert all(len(acc(x["id"])) == 1 for x in racing) and len(acc(ids[0])) == 1 and not acc(ids[1])


def test_s6_reliability_races_duplicates_stale_and_permissions():
    second_driver()
    c = course("S6")
    h1, h2 = declare(c, 2)
    s = staff(2)
    go_racing(c, [h1, h2], driver=A)
    (t,) = trips(c=c)
    # the same change resent (lost signal, reconnection): applied once
    cid = f"AUDIT_{uuid.uuid4()}"
    for _ in range(3):
        assert tick(A, t, "horse", h1["id"], went=True, weight_kg=511, client_id=cid).status_code == 200
    assert len([e for e in events(h1["id"]) if e.startswith("Travelled")]) == 1
    # Henry and the driver editing at the same moment: nothing lost
    out = []
    jobs = [lambda: out.append(post(TRAINER, "staff", t, action="add", staff_id=s[0]["user_id"]).status_code),
            lambda: out.append(post(A, "miles", t, km=233).status_code),
            lambda: out.append(tick(A, t, "horse", h2["id"], went=False, reason="Lame").status_code),
            lambda: out.append(post(A, "note", t, text="Two horse trip").status_code)]
    th = [threading.Thread(target=j) for j in jobs]
    [x.start() for x in th]
    [x.join() for x in th]
    assert out.count(200) == 4, out
    (t,) = trips(c=c)
    assert s[0]["user_id"] in {x["id"] for x in t["staff"]} and t["driver_km"]["value"] == 233 and t["driver_note"] == "Two horse trip"
    assert next(h for h in t["horses"] if h["id"] == h2["id"])["reason"] == "Lame"
    # two people confirming at once: one confirmation, one completion event
    settle(A, t["id"])
    res = []
    th = [threading.Thread(target=lambda u=u: res.append(post(u, "action", t, action="complete").status_code)) for u in (A, A, B, TRAINER)]
    [x.start() for x in th]
    [x.join() for x in th]
    assert res.count(200) >= 1 and all(r in (200, 403, 409) for r in res), res
    (t,) = trips(c=c)
    assert t["completed"]["by"] in (AN, "Henry de Bromhead (fictional)", DB.users.find_one({"user_id": TRAINER})["name"])
    assert DB.events.count_documents({"type": "transport.trip_completed", "ref.id": t["id"]}) == 1 and len(acc(t["id"])) == 1
    # removed permissions: a driver who loses the role keeps only the journey assigned to them; a deactivated person has no access at all
    c2 = course("S6b")
    (h3,) = declare(c2, 1)
    go_racing(c2, [h3], driver=B)
    (t2,) = trips(c=c2)
    role = DB.users.find_one({"user_id": B})["role"]
    DB.users.update_one({"user_id": B}, {"$set": {"role": "yard_staff"}})
    try:
        assert [x["id"] for x in json_ok(call(B, "GET", f"/api/portal/transport?date={today()}"))["trips"]] == [x["id"] for x in trips() if (x.get("assigned_driver") or {}).get("id") == B or x.get("driver_id") == B]
        assert tick(B, t, "horse", h2["id"], went=True).status_code in (403, 409)  # someone else's journey
        DB.users.update_one({"user_id": B}, {"$set": {"active": False}})
        assert tick(B, t2, "horse", h3["id"], went=True).status_code in (401, 403)
        assert call(B, "GET", f"/api/portal/transport?date={today()}").status_code in (401, 403)
    finally:
        DB.users.update_one({"user_id": B}, {"$set": {"role": role, "active": True}})
    # office-only actions stay office-only
    assert post(A, "action", t2, action="reassign", driver_id=A).status_code == 403
    assert post(B, "action", t2, action="reschedule", new_date=D(1), reason="x").status_code == 403
    DB.users.update_one({"user_id": "AUDIT_pending_driver"}, {"$set": {"name": "AUDIT Pending", "role": "pending"}}, upsert=True)
    assert post(OFFICE, "action", t2, action="reassign", driver_id="AUDIT_pending_driver").status_code == 422  # only active, approved employees
