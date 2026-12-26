"""Independent adversarial tests, fictional isolated database only."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from test_t63_transport_workflow import (A,B,OFFICE,TRAINER,second_driver,course,declare,go_racing,trips,tick,post,acc,events,staff,json_ok,call,today,DB)

def make(tag,n=2,driver=A):
    second_driver()
    c=course(tag)
    hs=declare(c,n)
    go_racing(c,hs,driver=driver)
    return hs,trips(c=c)[0]

def test_no_silent_unconfirmed_horses_at_completion():
    hs,t=make("IND pending")
    json_ok(tick(A,t,"horse",hs[0]["id"],went=True))
    r=post(A,"action",t,action="complete")
    assert r.status_code in (409,422), "Completion allowed while another planned horse has no travel decision"

def test_clear_reason():
    hs,t=make("IND clear")
    json_ok(tick(A,t,"horse",hs[0]["id"],went=False,reason="Wrong reason"))
    json_ok(tick(A,t,"horse",hs[0]["id"],went=False,reason=""))
    h=next(h for h in trips(c=t["racecourse"])[0]["horses"] if h["id"]==hs[0]["id"])
    assert not h.get("reason"), h

def test_duplicate_parallel_same_operation():
    hs,t=make("IND duplicate",1)
    cid=str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=8) as pool:
        res=list(pool.map(lambda _:tick(A,t,"horse",hs[0]["id"],went=True,client_id=cid).status_code,range(8)))
    assert all(x==200 for x in res),res
    assert len([e for e in events(hs[0]["id"]) if e.startswith("Travelled")])==1

def test_office_and_driver_same_staff_concurrent():
    hs,t=make("IND staff",1)
    s=staff(1)[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        res=list(pool.map(lambda u:post(u,"staff",t,action="add",staff_id=s["user_id"]).status_code,[A,OFFICE]))
    x=trips(c=t["racecourse"])[0]
    assert sum(y["id"]==s["user_id"] for y in x["staff"])==1
    assert sum(y["action"]=="staff_add" for y in x["history"])==1,res

def test_same_client_id_different_trip_not_silent_success():
    hs,t=make("IND cid one",1)
    hs2,t2=make("IND cid two",1)
    cid=str(uuid.uuid4())
    json_ok(tick(A,t,"horse",hs[0]["id"],went=True,client_id=cid))
    r=tick(A,t2,"horse",hs2[0]["id"],went=True,client_id=cid)
    assert r.status_code in (409,422) or trips(c=t2["racecourse"])[0]["horses"][0]["went"] is True

def test_cancel_after_completion_no_duplicate():
    hs,t=make("IND completed",1)
    json_ok(tick(A,t,"horse",hs[0]["id"],went=True))
    json_ok(post(A,"action",t,action="complete"))
    assert post(OFFICE,"action",t,action="cancel",reason="error").status_code==409
    assert len(acc(t["id"]))==1

def test_legacy_lorry_endpoint_cannot_move_other_drivers_horse():
    hs,t=make("IND legacy",1)
    r=call(B,"POST","/api/portal/transport/journey",json={"date":today(),"racecourse":t["racecourse"],"horse_id":hs[0]["id"],"journey":3})
    assert r.status_code in (403,404,409,410,422), "Removed UI still exposes a writable legacy endpoint"

def test_later_instruction_does_not_move_completed_horse_to_new_trip():
    hs,t=make("IND stable",1)
    json_ok(tick(A,t,"horse",hs[0]["id"],went=True))
    json_ok(post(A,"action",t,action="complete"))
    before=acc(t["id"])
    assert len(before)==1
    go_racing(t["racecourse"],hs,driver=B)
    after=acc(t["id"])
    assert len(after)==1 and after[0]["driver"]==before[0]["driver"], "New chat instruction rewrote completed travel"
    current=trips(c=t["racecourse"])
    assert all(not x.get("completed") or (x.get("assigned_driver") or {}).get("id")==A for x in current), "Completed journey inherited new planned driver"

def test_completed_trip_plan_staff_snapshot():
    hs,t=make("IND snapshot",1)
    people=staff(2)
    json_ok(post(A,"staff",t,action="add",staff_id=people[0]["user_id"]))
    json_ok(tick(A,t,"staff",people[0]["user_id"],went=True))
    json_ok(tick(A,t,"horse",hs[0]["id"],went=True))
    json_ok(post(A,"action",t,action="complete"))
    before=trips(c=t["racecourse"])[0]
    go_racing(t["racecourse"],hs,driver=B,people=people[1:])
    after=next(x for x in trips(c=t["racecourse"]) if x["id"]==t["id"])
    assert after["staff"]==before["staff"], "Later chat instruction changed completed journey staff list"

def test_custom_remove_readd_original_horse_once():
    import uuid
    h1,h2=declare(course("IND custom fixture"),2)
    body={"client_id":str(uuid.uuid4()),"date":today(),"destination":"AUDIT readd original","horse_ids":[h1["id"],h2["id"]]}
    t=next(x for x in json_ok(call(A,"POST","/api/portal/transport/custom",json=body))["trips"] if x.get("destination")==body["destination"])
    json_ok(post(A,"horse",t,action="remove",horse_id=h1["id"]))
    json_ok(post(A,"horse",t,action="add",horse_id=h1["id"]))
    current=next(x for x in trips() if x["id"]==t["id"])
    assert sorted(x["id"] for x in current["horses"])==sorted([h1["id"],h2["id"]])

def test_closed_office_added_staff_name_stays_historical():
    hs,t=make("IND corrected staff name",1)
    person=staff(1)[0]
    json_ok(tick(A,t,"horse",hs[0]["id"],went=True))
    json_ok(post(A,"action",t,action="complete"))
    json_ok(post(OFFICE,"staff",t,action="add",staff_id=person["user_id"]))
    json_ok(tick(OFFICE,t,"staff",person["user_id"],went=True))
    before=acc(t["id"])[0]["staff"]
    assert before==[person["name"]]
    try:
        DB.users.update_one({"user_id":person["user_id"]},{"$set":{"name":"AUDIT renamed after correction"}})
        assert acc(t["id"])[0]["staff"]==before, "Directory rename rewrote a completed journey's corrected staff"
    finally:
        DB.users.update_one({"user_id":person["user_id"]},{"$set":{"name":person["name"]}})

def test_cancelled_trip_keeps_assignment_when_original_instruction_withdrawn():
    hs,t=make("IND cancelled withdrawn",1)
    json_ok(post(OFFICE,"action",t,action="cancel",reason="Meeting abandoned"))
    before=next(x for x in trips(c=t["racecourse"]) if x["id"]==t["id"])
    DB.structured_entries.update_many({"type":"going_racing","horse_id":hs[0]["id"]},{"$set":{"withdrawn":True}})
    after=next(x for x in trips(c=t["racecourse"]) if x["id"]==t["id"])
    assert after["assigned_driver"]==before["assigned_driver"], "Cancelled journey lost its historical assigned driver"
    assert not acc(t["id"])

def test_only_assignment_reassigned_away_removes_portal_entitlement():
    uid="audit_only_assignment_revoked"
    DB.users.update_one({"user_id":uid},{"$set":{"name":"Audit temporary driver","role":"yard_staff","active":True,"extra_roles":[]}},upsert=True)
    hs,t=make("IND revoke sole assignment",1,driver=uid)
    assert json_ok(call(uid,"GET","/api/me"))["transport_assigned"] is True
    assert len(json_ok(call(uid,"GET",f"/api/portal/transport?date={today()}"))["trips"])==1
    json_ok(post(OFFICE,t=t,path="action",action="reassign",driver_id=B,reason="Replacement"))
    assert tick(uid,t,"horse",hs[0]["id"],went=True).status_code==403
    r=call(uid,"GET",f"/api/portal/transport?date={today()}")
    assert r.status_code==403 or not r.json()["trips"]
    assert json_ok(call(uid,"GET","/api/me"))["transport_assigned"] is False, "Former assignee retains Driver Portal link despite having no journeys"
