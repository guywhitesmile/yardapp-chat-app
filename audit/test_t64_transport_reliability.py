"""Transport reliability (fictional, yardapp_audit only): atomic operation IDs, permanent journey identity, complete travel
confirmation, concurrent amendments, clearing wrong values, Driver as a secondary role."""
import json
import hashlib
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from test_t63_transport_workflow import (A, B, OFFICE, TRAINER, DB, second_driver, course, declare, go_racing, trips, tick, post, acc, events, staff,
                                         json_ok, call, today, new_horse)

C = "audit_driver_c"  # yard staff whose second role is Driver


def make(tag, n=2, driver=A, people=()):
    second_driver()
    c = course(tag)
    hs = declare(c, n)
    go_racing(c, hs, driver=driver, people=people)
    return hs, trips(c=c)[0]


def parallel(fns):
    with ThreadPoolExecutor(max_workers=len(fns)) as pool:
        return [f.result() for f in [pool.submit(f) for f in fns]]


def secondary_driver():
    d = DB.users.find_one({"user_id": A}, {"_id": 0})
    DB.users.update_one({"user_id": C}, {"$set": {**{k: v for k, v in d.items() if k not in ("user_id", "id", "name", "email", "role", "extra_roles")},
                                                  "user_id": C, "id": C, "name": "Yard Hand Driver (fictional)", "email": f"{C}@example.invalid",
                                                  "role": "yard_staff", "extra_roles": ["driver"]}}, upsert=True)


# 1. atomic operation IDs
def test_same_operation_id_in_parallel_on_every_kind_of_change():
    s = staff(1)[0]
    hs, t = make("REL ids", 2)
    cid = str(uuid.uuid4())
    res = parallel([lambda: post(A, "staff", t, action="add", staff_id=s["user_id"], client_id=cid).status_code for _ in range(8)])
    assert res == [200] * 8, res
    assert sum(x["action"] == "staff_add" for x in trips(c=t["racecourse"])[0]["history"]) == 1
    for h in hs:
        json_ok(tick(A, t, "horse", h["id"], went=True))
    json_ok(tick(A, t, "staff", s["user_id"], went=True))
    cid = str(uuid.uuid4())
    res = parallel([lambda: post(A, "action", t, action="complete", client_id=cid).status_code for _ in range(6)])
    assert res == [200] * 6, res
    assert DB.events.count_documents({"type": "transport.trip_completed", "ref.id": t["id"]}) == 1
    assert sum(x["action"] == "complete" for x in trips(c=t["racecourse"])[0]["history"]) == 1 and len(acc(t["id"])) == 1


def test_operation_id_bound_to_user_journey_operation_and_payload():
    hs, t = make("REL bind", 2)
    second_driver()
    cid = str(uuid.uuid4())
    json_ok(tick(A, t, "horse", hs[0]["id"], went=True, client_id=cid))
    assert tick(A, t, "horse", hs[1]["id"], went=True, client_id=cid).status_code == 409  # other horse
    assert tick(A, t, "horse", hs[0]["id"], went=False, client_id=cid).status_code == 409  # other payload
    assert post(A, "note", t, text="x", client_id=cid).status_code == 409  # other operation
    assert tick(TRAINER, t, "horse", hs[0]["id"], went=True, client_id=cid).status_code == 409  # other user
    assert tick(A, t, "horse", hs[0]["id"], went=True, client_id=cid).status_code == 200  # the true repeat
    assert len([e for e in events(hs[0]["id"]) if e.startswith("Travelled")]) == 1


def test_interrupted_and_failed_requests_can_be_resent():
    import portals
    hs, t = make("REL interrupt", 1)
    # a request that failed inside (refused weight) applied nothing: the same ID resent is processed again, not reported done
    cid = str(uuid.uuid4())
    assert tick(A, t, "horse", hs[0]["id"], weight_kg=900, client_id=cid).status_code == 422
    assert tick(A, t, "horse", hs[0]["id"], weight_kg=900, client_id=cid).status_code == 422
    # a request interrupted mid-way (server stopped) leaves its claim: the resend takes it over once stale and applies it once
    cid = str(uuid.uuid4())
    body = portals.TickIn(date=today(), racecourse=t["racecourse"], trip_id=t["id"], kind="horse", id=hs[0]["id"], went=True, client_id=cid)
    fp = hashlib.sha256(json.dumps(body.model_dump(exclude={"client_id"}), sort_keys=True, default=str).encode()).hexdigest()
    old = (datetime.now(timezone.utc) - timedelta(seconds=40)).isoformat()
    DB.transport_ops.insert_one({"client_id": cid, "by": A, "op": "transport_tick", "trip_id": t["id"], "fp": fp, "status": "running", "lease": old, "at": old})
    assert tick(A, t, "horse", hs[0]["id"], went=True, client_id=cid).status_code == 200
    assert trips(c=t["racecourse"])[0]["horses"][0]["went"] is True and DB.transport_ops.find_one({"client_id": cid})["status"] == "done"
    assert len([e for e in events(hs[0]["id"]) if e.startswith("Travelled")]) == 1


# 3. permanent journey identity
def test_journey_ids_and_completed_travel_survive_later_instructions():
    second_driver()
    c = course("REL identity")
    h1, h2, h3 = declare(c, 3)
    go_racing(c, [h1], driver=A)
    go_racing(c, [h2, h3], driver=B)
    ids = {x["assigned_driver"]["id"]: x["id"] for x in trips(c=c)}
    ta = next(x for x in trips(c=c) if x["id"] == ids[A])
    json_ok(tick(A, ta, "horse", h1["id"], went=True, weight_kg=500))
    json_ok(post(A, "action", ta, action="complete"))
    before = acc(ids[A])
    ev = len(events(h1["id"]))
    # later instructions: h1 now "with B", B's horses moved to A, a new driver order
    go_racing(c, [h1, h2], driver=B)
    go_racing(c, [h3], driver=A)
    now = {x["id"]: x for x in trips(c=c)}
    assert ids[A] in now and [h["id"] for h in now[ids[A]]["horses"]] == [h1["id"]]  # completed travel did not move
    assert now[ids[A]]["completed"]["by_id"] == A and now[ids[A]]["assigned_driver"]["id"] == A and now[ids[A]]["driver"] == "Lorry Driver (fictional)"
    assert acc(ids[A]) == before and len(events(h1["id"])) == ev  # Accounts and horse history unchanged
    assert ids[B] in now and {h["id"] for h in now[ids[B]]["horses"]} == {h2["id"]}  # B's journey keeps its ID
    a2 = [x for x in now.values() if x["id"] not in (ids[A], ids[B])]
    assert len(a2) == 1 and [h["id"] for h in a2[0]["horses"]] == [h3["id"]] and a2[0]["assigned_driver"]["id"] == A  # A's new, separate journey
    # an amendment by the office still works on the completed journey, as a correction
    json_ok(tick(TRAINER, now[ids[A]], "horse", h1["id"], weight_kg=502))
    assert acc(ids[A])[0]["horses"][0]["weight_kg"] == 502 and len(acc(ids[A])) == 1


def test_ticked_horse_stays_with_its_journey_when_plan_changes_before_completion():
    second_driver()
    c = course("REL pinned")
    h1, h2 = declare(c, 2)
    go_racing(c, [h1, h2], driver=A)
    (t,) = trips(c=c)
    json_ok(tick(A, t, "horse", h1["id"], went=True))
    go_racing(c, [h1, h2], driver=B)  # new instruction before completion
    now = {x["id"]: x for x in trips(c=c)}
    assert [h["id"] for h in now[t["id"]]["horses"]] == [h1["id"]] and now[t["id"]]["horses"][0]["went"] is True  # recorded travel kept
    other = [x for x in now.values() if x["id"] != t["id"]]
    assert len(other) == 1 and [h["id"] for h in other[0]["horses"]] == [h2["id"]] and other[0]["assigned_driver"]["id"] == B
    go_racing(c, [h2], driver=A)  # and back again: A's journey keeps its ID
    assert {h["id"] for h in {x["id"]: x for x in trips(c=c)}[t["id"]]["horses"]} == {h1["id"], h2["id"]}


# 4. complete travel confirmation
def test_completion_needs_every_horse_and_person_accounted_for():
    s = staff(2)
    hs, t = make("REL confirm", 2, people=s)
    json_ok(tick(A, t, "horse", hs[0]["id"], went=True))
    r = post(A, "action", t, action="complete")
    assert r.status_code == 409 and hs[1]["name"] in r.text and s[0]["name"] in r.text
    json_ok(tick(A, t, "horse", hs[1]["id"], went=False))
    json_ok(tick(A, t, "staff", s[0]["user_id"], went=True))
    assert post(A, "action", t, action="complete").status_code == 409  # one person still open
    json_ok(tick(A, t, "staff", s[1]["user_id"], went=False))
    json_ok(post(A, "action", t, action="complete"))
    (row,) = acc(t["id"])
    assert [x["id"] for x in row["horses"]] == [hs[0]["id"]] and row["staff"] == [s[0]["name"]]


# 5. concurrent amendments
def test_cancel_and_complete_at_the_same_moment_leave_one_consistent_outcome():
    for i in range(3):
        hs, t = make(f"REL race {i}", 1)
        json_ok(tick(A, t, "horse", hs[0]["id"], went=True))
        res = parallel([lambda: post(A, "action", t, action="complete").status_code, lambda: post(OFFICE, "action", t, action="cancel", reason="Abandoned").status_code])
        x = trips(c=t["racecourse"])[0]
        assert bool(x.get("completed")) != bool(x.get("cancelled")), (res, x.get("completed"), x.get("cancelled"))
        assert len(acc(t["id"])) == (1 if x.get("completed") else 0)
        assert sum(h["action"] in ("complete", "cancel") for h in x["history"]) == 1


def test_parallel_reassignments_staff_removals_and_horse_removals():
    s = staff(2)
    hs, t = make("REL parallel", 1, people=s)
    res = parallel([lambda: post(OFFICE, "action", t, action="reassign", driver_id=B, reason="x").status_code,
                    lambda: post(TRAINER, "action", t, action="reassign", driver_id=B, reason="y").status_code])
    x = trips(c=t["racecourse"])[0]
    assert x["assigned_driver"]["id"] == B and sum(h["action"] == "reassign" for h in x["history"]) == 1, res
    res = parallel([lambda: post(B, "staff", t, action="remove", staff_id=s[0]["user_id"]).status_code,
                    lambda: post(TRAINER, "staff", t, action="remove", staff_id=s[0]["user_id"]).status_code])
    x = trips(c=t["racecourse"])[0]
    assert [y["id"] for y in x["staff"]] == [s[1]["user_id"]] and sum(h["action"] == "staff_remove" for h in x["history"]) == 1, res
    # custom trip: two different horses removed at once never leave it empty; history matches what happened
    h = [new_horse() for _ in range(2)]
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": today(), "destination": "AUDIT REL Clinic", "horse_ids": [y["id"] for y in h]}
    ct = next(y for y in json_ok(call(A, "POST", "/api/portal/transport/custom", json=body))["trips"] if y.get("destination") == "AUDIT REL Clinic")
    res = parallel([lambda i=i: post(A, "horse", ct, action="remove", horse_id=h[i]["id"]).status_code for i in range(2)])
    y = next(z for z in trips() if z["id"] == ct["id"])
    assert len(y["horses"]) == 1 and sum(e["action"] == "horse_remove" for e in y["history"]) == 1, res


def test_offline_change_replayed_after_completion_is_refused_not_lost_silently():
    hs, t = make("REL offline", 1)
    json_ok(tick(A, t, "horse", hs[0]["id"], went=True))
    json_ok(post(A, "action", t, action="complete"))
    r = post(A, "miles", t, km=300, client_id=str(uuid.uuid4()))  # queued while out of signal, sent after the trip was confirmed
    assert r.status_code == 409 and "completed" in r.text
    assert trips(c=t["racecourse"])[0].get("driver_km") is None


# 6. clearing wrong information
def test_clearing_reason_weight_km_and_note_keeps_history():
    hs, t = make("REL clear", 2)
    json_ok(tick(A, t, "horse", hs[1]["id"], went=False, reason="Wrong reason"))
    json_ok(tick(A, t, "horse", hs[1]["id"], went=False, reason=""))
    json_ok(tick(A, t, "horse", hs[0]["id"], went=True, weight_kg=480))
    json_ok(tick(A, t, "horse", hs[0]["id"], weight_kg=None))
    json_ok(post(A, "miles", t, km=210))
    json_ok(post(A, "miles", t, clear=True))
    json_ok(post(A, "note", t, text="Wrong note"))
    json_ok(post(A, "note", t, text=""))
    x = trips(c=t["racecourse"])[0]
    h0, h1 = (next(h for h in x["horses"] if h["id"] == i["id"]) for i in hs)
    assert not h1.get("reason") and h0.get("weight_kg") is None and x.get("driver_km") is None and not x.get("driver_note") and not x["notes"]
    d = [h["detail"] for h in x["history"]]
    assert any("reason cleared" in e for e in d) and any("weight cleared" in e for e in d) and any("cleared" in e and "km" in e for e in d) and "Note cleared" in d
    m = DB.measurements.find_one({"client_id": f"trip|{t['id']}|{hs[0]['id']}"})
    assert m["withdrawn"] is True and [v["value"] for v in m["history"]][-1] is None  # the reading is kept, out of view
    json_ok(post(A, "action", t, action="complete"))
    assert acc(t["id"])[0]["horses"][0]["weight_kg"] is None


# 7. Driver as a secondary role
def test_secondary_role_driver_can_be_assigned_and_record():
    secondary_driver()
    roster = {u["user_id"]: u for u in json_ok(call(TRAINER, "GET", "/api/portal/staff"))}
    assert roster[C]["is_driver"] is True and roster[A]["is_driver"] is True and roster[OFFICE]["is_driver"] is False
    hs, t = make("REL second role", 1)
    json_ok(post(OFFICE, "action", t, action="reassign", driver_id=C, reason="Lorry driver off"))
    x = trips(u=C, c=t["racecourse"])[0]
    assert x["assigned_driver"]["id"] == C and x["can_edit"]
    json_ok(tick(C, x, "horse", hs[0]["id"], went=True))
    json_ok(post(C, "action", x, action="complete"))
    assert acc(t["id"])[0]["driver"] == "Yard Hand Driver (fictional)"
    assert tick(A, x, "horse", hs[0]["id"], went=False).status_code == 409  # completed; and it was never A's


# completed / cancelled journeys keep their historical snapshot
def test_closed_journeys_keep_their_snapshot_against_later_changes():
    s = staff(3)
    hs, t = make("REL snapshot", 2, people=s[:1])
    c = t["racecourse"]
    json_ok(post(A, "note", t, text="Driver note"))
    for h in hs:
        json_ok(tick(A, t, "horse", h["id"], went=True, weight_kg=500))
    json_ok(tick(A, t, "staff", s[0]["user_id"], went=True))
    json_ok(post(A, "miles", t, km=250))
    json_ok(post(A, "action", t, action="complete"))
    before = next(x for x in trips(c=c) if x["id"] == t["id"])
    acc_before = acc(t["id"])
    # later: a new instruction with other staff and a note, the staff member renamed, the course distance changed, the original message withdrawn
    m2 = go_racing(c, hs, driver=B, people=s[1:])
    json_ok(call(TRAINER, "POST", "/api/accounts/racecourses", json={"name": c, "km": 999}))
    DB.users.update_one({"user_id": s[0]["user_id"]}, {"$set": {"name": s[0]["name"] + " (renamed)"}})
    try:
        for mid in before["messages"]:
            DB.structured_entries.update_many({"message_id": mid}, {"$set": {"withdrawn": True}})
        after = next(x for x in trips(c=c) if x["id"] == t["id"])
        for k in ("horses", "staff", "driver", "assigned_driver", "km_one_way", "km_return", "driver_km", "notes", "messages", "completed"):
            assert after[k] == before[k], k
        assert acc(t["id"]) == acc_before
        assert m2["id"] not in after["messages"]
        # the new instruction's horses are already on the completed journey: they are not shown on a second journey for B
        assert not [x for x in trips(c=c) if x["id"] != t["id"] and {h["id"] for h in x["horses"]} & {h["id"] for h in hs}]
    finally:
        DB.users.update_one({"user_id": s[0]["user_id"]}, {"$set": {"name": s[0]["name"]}})
        for mid in before["messages"]:
            DB.structured_entries.update_many({"message_id": mid}, {"$unset": {"withdrawn": ""}})
    # only an authorised correction amends it, with history
    json_ok(post(TRAINER, "staff", t, action="add", staff_id=s[2]["user_id"]))
    json_ok(tick(TRAINER, t, "staff", s[2]["user_id"], went=True))
    x = next(y for y in trips(c=c) if y["id"] == t["id"])
    assert [y["id"] for y in x["staff"]] == [s[0]["user_id"], s[2]["user_id"]] and x["history"][-2]["correction"] is True
    assert sorted(acc(t["id"])[0]["staff"]) == sorted([s[0]["name"], s[2]["name"]])


def test_cancelled_journey_snapshot_and_new_unassigned_horse_after_closed_journey():
    s = staff(2)
    second_driver()
    c = course("REL cancel snap")
    h1, h2, h3 = declare(c, 3)
    go_racing(c, [h1], driver=A, people=s[:1])
    (t,) = trips(c=c)
    json_ok(post(OFFICE, "action", t, action="cancel", reason="Abandoned"))
    go_racing(c, [h1], driver=A, people=s[1:])  # a later instruction for the same horse and driver
    x = next(y for y in trips(c=c) if y["id"] == t["id"])
    assert [y["id"] for y in x["staff"]] == [s[0]["user_id"]] and [y["id"] for y in x["horses"]] == [h1["id"]] and x["cancelled"]
    # unassigned journeys too: once completed, a newly planned unassigned horse starts a new journey instead of vanishing
    go_racing(c, [h2])
    (u,) = [y for y in trips(c=c) if [h["id"] for h in y["horses"]] == [h2["id"]]]
    json_ok(tick(A, u, "horse", h2["id"], went=True))
    json_ok(post(A, "action", u, action="complete"))
    go_racing(c, [h3])
    later = [y for y in trips(c=c) if h3["id"] in [h["id"] for h in y["horses"]]]
    assert len(later) == 1 and later[0]["id"] not in (t["id"], u["id"]) and not later[0].get("completed")
    assert [h["id"] for h in next(y for y in trips(c=c) if y["id"] == u["id"])["horses"]] == [h2["id"]]



def test_cancelled_journey_keeps_everything_against_withdrawal_renames_and_new_instructions():
    s = staff(2)
    hs, t = make("REL cancel full", 1, people=s[:1])
    c = t["racecourse"]
    json_ok(post(A, "note", t, text="Box 3"))
    json_ok(tick(A, t, "horse", hs[0]["id"], weight_kg=510))
    json_ok(post(A, "miles", t, km=260))
    json_ok(post(OFFICE, "action", t, action="cancel", reason="Meeting abandoned"))
    before = next(x for x in trips(c=c) if x["id"] == t["id"])
    assert before["assigned_driver"]["id"] == A and before["cancelled"]["reason"] == "Meeting abandoned"
    go_racing(c, hs, driver=B, people=s[1:])
    DB.users.update_one({"user_id": s[0]["user_id"]}, {"$set": {"name": s[0]["name"] + " (renamed)"}})
    try:
        DB.structured_entries.update_many({"type": "going_racing", "horse_id": hs[0]["id"]}, {"$set": {"withdrawn": True}})
        after = next(x for x in trips(c=c) if x["id"] == t["id"])
        for k in ("staff", "driver", "assigned_driver", "km_one_way", "driver_km", "notes", "messages", "cancelled", "racecourse"):
            assert after[k] == before[k], k
        assert [(h["id"], h["name"], h.get("weight_kg")) for h in after["horses"]] == [(h["id"], h["name"], h.get("weight_kg")) for h in before["horses"]]
        assert after["horses"][0].get("source_withdrawn") and not acc(t["id"])
    finally:
        DB.users.update_one({"user_id": s[0]["user_id"]}, {"$set": {"name": s[0]["name"]}})
        DB.structured_entries.update_many({"type": "going_racing", "horse_id": hs[0]["id"]}, {"$unset": {"withdrawn": ""}})
    json_ok(post(OFFICE, "action", t, action="reinstate", reason="Back on"))
    assert not next(x for x in trips(c=c) if x["id"] == t["id"]).get("cancelled")


def test_office_correction_names_stay_historical_for_staff_and_horses():
    s = staff(1)
    h0, h1 = new_horse(), new_horse()
    body = {"client_id": f"AUDIT_{uuid.uuid4()}", "date": today(), "destination": "AUDIT Name Clinic", "horse_ids": [h0["id"]]}
    ct = next(y for y in json_ok(call(A, "POST", "/api/portal/transport/custom", json=body))["trips"] if y.get("destination") == "AUDIT Name Clinic")
    json_ok(tick(A, ct, "horse", h0["id"], went=True))
    json_ok(call(A, "POST", "/api/portal/transport/custom/action", json={"date": today(), "trip_id": ct["id"], "action": "complete"}))
    json_ok(post(OFFICE, "horse", ct, action="add", horse_id=h1["id"]))
    json_ok(tick(OFFICE, ct, "horse", h1["id"], went=True))
    json_ok(post(OFFICE, "staff", ct, action="add", staff_id=s[0]["user_id"]))
    json_ok(tick(OFFICE, ct, "staff", s[0]["user_id"], went=True))
    before = next(y for y in trips() if y["id"] == ct["id"])
    old = DB.horses.find_one({"id": h1["id"]}, {"_id": 0, "name": 1})["name"]
    DB.horses.update_one({"id": h1["id"]}, {"$set": {"name": old + " RENAMED"}})
    DB.users.update_one({"user_id": s[0]["user_id"]}, {"$set": {"name": "AUDIT renamed"}})
    try:
        after = next(y for y in trips() if y["id"] == ct["id"])
        assert [(h["id"], h["name"]) for h in after["horses"]] == [(h["id"], h["name"]) for h in before["horses"]]
        assert [(x["id"], x["name"]) for x in after["staff"]] == [(x["id"], x["name"]) for x in before["staff"]] == [(s[0]["user_id"], s[0]["name"])]
    finally:
        DB.horses.update_one({"id": h1["id"]}, {"$set": {"name": old}})
        DB.users.update_one({"user_id": s[0]["user_id"]}, {"$set": {"name": s[0]["name"]}})
