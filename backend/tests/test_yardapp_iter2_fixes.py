"""Iteration 2: retest of fixes from iteration_1 (validation, medication safety, accounts dup/reverse/export, trips, racing, AI reply context, roster)."""
import time, uuid, threading
from datetime import date, datetime, timedelta
import pytest
from dotenv import dotenv_values
from pymongo import MongoClient

E = dotenv_values("/app/backend/.env")
DB = MongoClient(E["MONGO_URL"])[__import__("os").environ["DB_NAME"]]
import os as _os
from pymongo import MongoClient as _MC
from dotenv import load_dotenv as _ld
_ld("/app/backend/.env")
MM = _MC(_os.environ["MONGO_URL"])[_os.environ["DB_NAME"]].horses.find_one({"aliases": "Helvick Dancer"})["id"]
CREATED = {}  # collection -> [ids]  (deleted by id at module end)


def track(coll, *ids):
    CREATED.setdefault(coll, []).extend([i for i in ids if i])


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    # tasks/jobs/etc. spawned from tracked records
    tids = CREATED.get("tasks", [])
    for ins in CREATED.get("treatment_instructions", []):
        occ = list(DB.administrations.find({"instruction_id": ins}, {"id": 1, "task_id": 1}))
        track("administrations", *[o["id"] for o in occ]); tids += [o.get("task_id") for o in occ if o.get("task_id")]
    for eid in CREATED.get("race_entries", []):
        tids += [t["id"] for t in DB.tasks.find({"link.race_entry_id": eid}, {"id": 1})]
        tids += [t["id"] for t in DB.tasks.find({"source.race_entry_id": eid}, {"id": 1})]
    for rid in CREATED.get("service_requests", []):
        cs = list(DB.charge_candidates.find({"source.service_request_id": rid}, {"id": 1, "reversal_id": 1, "export_batch_id": 1}))
        track("charge_candidates", *[c["id"] for c in cs], *[c.get("reversal_id") for c in cs])
        track("export_batches", *[c.get("export_batch_id") for c in cs])
    for pid in CREATED.get("proposals", []):
        p = DB.proposals.find_one({"id": pid}) or {}
        for it in p.get("items", []):
            ref = it.get("ref") or {}
            if ref.get("collection") == "tasks" and ref.get("id") not in tids and it.get("type") == "task":
                tids.append(ref["id"])
            if ref.get("collection") == "service_requests":
                track("service_requests", *ref.get("ids", []))
    CREATED["tasks"] = tids
    for t in tids:
        DB.jobs.delete_many({"payload.task_id": t}); DB.task_transitions.delete_many({"task_id": t}); DB.notifications.delete_many({"task_id": t})
    for coll, ids in CREATED.items():
        if ids:
            DB[coll].delete_many({"id": {"$in": list(set(ids))}})
    for b in CREATED.get("import_batches", []):
        DB.horses.delete_many({"import_batch_id": b})


def tomorrow_iso(h=10):
    return (date.today() + timedelta(days=2)).isoformat() + f"T{h:02d}:00:00+00:00"


def bucket_ids(resp):
    return [t["id"] for v in resp.values() for t in v]


# ---------- Tasks validation ----------
from flags import requires_tasks


@requires_tasks
class TestTaskValidation:
    def test_bad_due_at_422_not_saved(self, api):
        title = "TEST_bad_due_" + uuid.uuid4().hex[:6]
        r = api("trainer").post("/api/tasks", json={"title": title, "due_at": "tomorrow"})
        assert r.status_code == 422, r.text
        assert DB.tasks.count_documents({"title": title}) == 0

    def test_scopes_load(self, api):
        for s in ("issued", "team", "triage", "mine"):
            r = api("trainer").get(f"/api/tasks?scope={s}")
            assert r.status_code == 200, (s, r.text[:200])

    def test_patch_bad_due_422(self, api):
        r = api("trainer").post("/api/tasks", json={"title": "TEST_patch", "due_at": tomorrow_iso()})
        assert r.status_code == 200; track("tasks", r.json()["id"])
        assert api("trainer").patch(f"/api/tasks/{r.json()['id']}", json={"due_at": "half four"}).status_code == 422

    def test_recurrence_bad_time_rejected(self, api):
        # recurrence time_local / start_date are not validated (series saved, materialize crashes)
        title = "TEST_rec_" + uuid.uuid4().hex[:6]
        r = api("trainer").post("/api/tasks", json={"title": title, "recurrence": {"freq": "daily", "start_date": date.today().isoformat(), "time_local": "4pm"}})
        s = DB.task_series.find_one({"template.title": title})
        if s:
            track("task_series", s["id"])
        assert r.status_code in (400, 422), f"{r.status_code} {r.text[:200]}"


# ---------- Medication safety ----------
@requires_tasks
class TestAdministrationGuards:
    def test_staff_blocked_on_admin_task(self, api):
        d = (date.today() + timedelta(days=3)).isoformat()
        i = api("vet").post("/api/treatments", json={"horse_id": MM, "product": "TEST_Guard", "dose": "1", "unit": "g", "route": "oral",
                                                     "frequency": "once", "times_local": ["09:00"], "start_date": d, "end_date": d, "prescriber": "TEST_"}).json()
        track("treatment_instructions", i["id"])
        assert api("vet").post(f"/api/treatments/{i['id']}/activate", json={}).status_code == 200
        occ = [o for o in api("vet").get(f"/api/administrations?horse_id={MM}").json() if o.get("instruction_id") == i["id"]][0]
        tid = occ["task_id"]
        aoife = api("staff_a").get("/api/me").json()["user_id"]
        sa = api("staff_a")
        print("staff GET task:", sa.get(f"/api/tasks/{tid}").status_code)
        assert sa.post(f"/api/tasks/{tid}/transition", json={"action": "cancel", "reason": "TEST_"}).status_code == 403
        assert sa.patch(f"/api/tasks/{tid}", json={"due_at": tomorrow_iso(14)}).status_code == 403
        assert sa.post(f"/api/tasks/{tid}/transition", json={"action": "reassign", "assignee_id": aoife}).status_code == 403
        # vet (treat.authorise) is allowed to reschedule
        assert api("vet").patch(f"/api/tasks/{tid}", json={"due_at": tomorrow_iso(15)}).status_code == 200
        api("vet").post(f"/api/treatments/{i['id']}/stop", json={"reason": "TEST_ cleanup"})


# ---------- Treatment schedule validation ----------
class TestTreatmentValidation:
    @pytest.mark.parametrize("patch", [{"times_local": ["8am"]}, {"start_date": "05/12/2026"}, {"times_local": "08:00"}])
    def test_create_invalid_422(self, api, patch):
        body = {"horse_id": MM, "product": "TEST_Val", "dose": "1", "unit": "g", "route": "oral", "frequency": "daily",
                "times_local": ["08:00"], "start_date": date.today().isoformat(), "prescriber": "TEST_", **patch}
        r = api("vet").post("/api/treatments", json=body)
        if r.status_code == 200:
            track("treatment_instructions", r.json()["id"])
        assert r.status_code == 422, r.text

    def test_activate_invalid_stored_stays_draft(self, api):
        good = api("vet").post("/api/treatments", json={"horse_id": MM, "product": "TEST_Stored", "dose": "1", "unit": "g", "route": "oral",
                                                        "frequency": "daily", "times_local": ["08:00"], "start_date": date.today().isoformat(), "prescriber": "TEST_"}).json()
        track("treatment_instructions", good["id"])
        DB.treatment_instructions.update_one({"id": good["id"]}, {"$set": {"times_local": ["8am"]}})
        a = api("vet").post(f"/api/treatments/{good['id']}/activate", json={})
        assert a.status_code == 422, a.text
        doc = DB.treatment_instructions.find_one({"id": good["id"]})
        assert doc["status"] == "draft" and DB.administrations.count_documents({"instruction_id": good["id"]}) == 0

    def test_end_before_start(self, api):
        # end_date before start_date -> active course with zero occurrences
        d = date.today() + timedelta(days=3)
        r = api("vet").post("/api/treatments", json={"horse_id": MM, "product": "TEST_EndBefore", "dose": "1", "unit": "g", "route": "oral", "frequency": "daily",
                                                     "times_local": ["08:00"], "start_date": d.isoformat(), "end_date": (d - timedelta(days=2)).isoformat(), "prescriber": "TEST_"})
        if r.status_code == 200:
            track("treatment_instructions", r.json()["id"])
            a = api("vet").post(f"/api/treatments/{r.json()['id']}/activate", json={})
            assert a.status_code in (400, 422), f"activated with {a.json().get('occurrences_created')} occurrences"


# ---------- Accounts: split dup, reverse, export ----------
class TestAccountsFixes:
    def test_split_ownership_reverse_export(self, api):
        hs = {n: h for h in api("barn_a").get("/api/horses").json() for n in [h["name"]] + list(h.get("aliases") or [])}
        kl = hs["Portlaw Breeze"]["id"]
        r = api("barn_a").post("/api/services/requests", json={"service": "clipping", "horse_ids": [kl], "notes": "TEST_ split"})
        assert r.status_code == 200, r.text
        rid = r.json()[0]["id"]; track("service_requests", rid)
        assert api("barn_a").post(f"/api/services/requests/{rid}/complete", json={"outcome": "TEST_ done"}).status_code == 200
        cs = [c for c in api("accounts").get("/api/accounts/candidates").json()["items"] if c["source"].get("service_request_id") == rid]
        track("charge_candidates", *[c["id"] for c in cs])
        assert len(cs) == 2, [(c["share"], c["account_id"]) for c in cs]
        sib = {c["id"] for c in cs}
        for c in cs:
            assert not any(m.get("id") in sib for m in c.get("dup_matches", [])), c["dup_matches"]
        print("dup_status:", [c["dup_status"] for c in cs])
        c0 = cs[0]
        # reverse on pending -> 409
        assert api("accounts").post(f"/api/accounts/candidates/{c0['id']}/decision", json={"action": "reverse", "reason": "TEST_"}).status_code == 409
        # export with only non-approved ids -> 409 Nothing to export
        api("accounts").post("/api/yardman/mock/sync")
        e = api("accounts").post("/api/accounts/exports", json={"ids": [c0["id"], "TEST_nonexistent"]})
        assert e.status_code == 409 and "Nothing to export" in e.text, e.text
        # approve (no 'duplicate' reason needed if dup_status ready)
        ap = api("accounts").post(f"/api/accounts/candidates/{c0['id']}/decision", json={"action": "approve", "reason": "TEST_ ok"})
        assert ap.status_code == 200, ap.text
        ex = api("accounts").post("/api/accounts/exports", json={"ids": [c0["id"]]})
        assert ex.status_code == 200, ex.text
        track("export_batches", ex.json()["id"])
        assert ex.json()["item_ids"] == [c0["id"]]
        rv = api("accounts").post(f"/api/accounts/candidates/{c0['id']}/decision", json={"action": "reverse", "reason": "TEST_ wrong"})
        assert rv.status_code == 200, rv.text
        rev_id = rv.json()["reversal_id"]; track("charge_candidates", rev_id)
        rev = api("accounts").get(f"/api/accounts/candidates/{rev_id}").json()
        rev = rev.get("candidate", rev)
        assert rev["share"] == c0["share"] and rev.get("rule_version") is not None, rev
        assert rev["amount"].startswith("-")
        assert api("accounts").post(f"/api/accounts/candidates/{c0['id']}/decision", json={"action": "reverse", "reason": "TEST_ again"}).status_code == 409
        # sibling recheck after reversal still not dup of reversal
        rc = api("accounts").post(f"/api/accounts/candidates/{cs[1]['id']}/recheck")
        print("sibling recheck", rc.status_code, rc.text[:300])
        if rc.status_code == 200:
            assert not any(m.get("id") in (rev_id, c0["id"]) for m in rc.json().get("dup_matches", []))


# ---------- Trips ----------
class TestTrips:
    def test_trip_model(self, api):
        r = api("racing").post("/api/trips", json={"name": "TEST_ model", "status": "returned", "id": "TEST_fixed", "created_by": "forged", "bookings": []})
        assert r.status_code in (200, 422)
        if r.status_code == 200:
            track("trips", r.json()["id"])
            assert r.json()["id"] != "TEST_fixed" and r.json()["status"] == "planned" and r.json()["created_by"] != "forged"
        assert api("racing").post("/api/trips", json={"name": "TEST_ bad", "bookings": "REF"}).status_code == 422
        assert api("trainer").get("/api/trips").status_code == 200

    def test_trip_change_bad_bookings(self, api):
        r = api("racing").post("/api/trips", json={"name": "TEST_ chg", "bookings": [{"type": "ferry", "ref": "X"}]})
        track("trips", r.json()["id"])
        c = api("racing").post(f"/api/trips/{r.json()['id']}/change", json={"bookings": ["just-a-string"]})
        print("change list-of-str:", c.status_code)
        assert api("staff_a").get("/api/trips").status_code == 200
        assert c.status_code in (200, 422)


# ---------- Racing ----------
class TestRacing:
    def test_entry_validation_and_guards(self, api):
        assert api("racing").post("/api/racing/entries", json={}).status_code == 422
        assert api("racing").post("/api/racing/entries", json={"race_id": "nope", "horse_id": MM}).status_code == 404
        race = api("racing").post("/api/racing/races", json={"course": "TEST_Course", "date": (date.today() + timedelta(days=5)).isoformat(), "race_name": "TEST_ race"})
        assert race.status_code == 200, race.text
        track("races", race.json()["id"])
        e = api("racing").post("/api/racing/entries", json={"race_id": race.json()["id"], "horse_id": MM})
        assert e.status_code == 200; eid = e.json()["id"]; track("race_entries", eid)
        act = lambda a, **b: api("racing").post(f"/api/racing/entries/{eid}/{a}", json=b)
        assert act("validate").status_code == 200
        assert act("enter").status_code == 200
        assert act("enter").status_code == 409
        assert act("declare").status_code == 200
        assert act("declare").status_code == 409
        assert act("ran").status_code == 200
        assert act("withdraw", reason="TEST_").status_code == 409

    def test_add_race_extra_keys(self, api):
        # add_race still spreads raw body: 'status'/'jurisdiction' keys -> TypeError 500
        r = api("racing").post("/api/racing/races", json={"course": "TEST_C", "date": "2026-12-20", "race_name": "TEST_ jur", "jurisdiction": "GB"})
        if r.status_code == 200:
            track("races", r.json()["id"])
        r2 = api("racing").post("/api/racing/races", json={"course": "TEST_C", "date": "2026-12-20", "race_name": "TEST_ st", "status": "x"})
        if r2.status_code == 200:
            track("races", r2.json()["id"])
        assert r.status_code != 500 and r2.status_code != 500, (r.status_code, r2.status_code)


# ---------- Services ----------
class TestServicesEdge:
    def test_complete_bad_completed_at(self, api):
        r = api("barn_a").post("/api/services/requests", json={"service": "clipping", "horse_ids": [MM], "notes": "TEST_ badat"})
        rid = r.json()[0]["id"]; track("service_requests", rid)
        d = api("barn_a").post(f"/api/services/requests/{rid}/complete", json={"completed_at": "yesterday"})
        st = DB.service_requests.find_one({"id": rid})["status"]
        n = DB.charge_candidates.count_documents({"source.service_request_id": rid})
        assert d.status_code in (400, 422) and st != "completed", f"status={d.status_code} req={st} charges={n}"


# ---------- Roster concurrency ----------
class TestRosterConcurrent:
    def test_double_commit(self, api):
        n = uuid.uuid4().hex[:5]
        csv = f"name,stable_name,aliases,external_yardman_id,sex,date_of_birth,barn_id,unnamed_id\nTEST_Conc{n},,,,gelding,2020-01-01,A,\n"
        b = api("admin_demo").post("/api/imports/roster/dry-run", files={"file": ("TEST_c.csv", csv.encode(), "text/csv")}).json()
        track("import_batches", b["id"])
        res = []
        ths = [threading.Thread(target=lambda: res.append(api("admin_demo").post(f"/api/imports/roster/{b['id']}/commit").status_code)) for _ in range(3)]
        [t.start() for t in ths]; [t.join() for t in ths]
        assert sorted(res) == [200, 409, 409], res
        assert DB.horses.count_documents({"name": f"TEST_Conc{n}"}) == 1


# ---------- AI ----------
def wait_proposal(mid, timeout=90):
    for _ in range(timeout // 3):
        p = DB.proposals.find_one({"message_id": mid}, {"_id": 0})
        if p and p["status"] != "processing":
            return p
        time.sleep(3)
    return DB.proposals.find_one({"message_id": mid}, {"_id": 0})


class TestAI:
    @requires_tasks
    def test_reply_move_it_half_four(self, api):
        seeded = DB.messages.find_one({"text": "Helvick Dancer to trot at 4pm"})
        assert seeded
        due = datetime.fromisoformat(tomorrow_iso(16))
        t = api("trainer").post("/api/tasks", json={"title": "TEST_ Trot up Helvick Dancer for Henry", "horse_ids": [MM], "due_at": due.isoformat(), "priority": "high"}).json()
        track("tasks", t["id"])
        m = api("trainer").post(f"/api/channels/{seeded['channel_id']}/messages", json={"text": "Move it to half four", "client_id": "TEST_" + uuid.uuid4().hex, "reply_to": seeded["id"]}).json()
        track("messages", m["id"])
        p = wait_proposal(m["id"]); track("proposals", p["id"])
        print("PROPOSAL", p["status"], [(i["type"], i.get("task_ref"), i.get("new_due_local"), i.get("missing")) for i in p["items"]])
        upd = [i for i in p["items"] if i["type"] == "task_update"]
        linked = {x["id"] for x in DB.tasks.find({"$or": [{"source.message_id": seeded["id"]}, {"title": "Trot up Helvick Dancer for Henry"}]}, {"id": 1})} | {t["id"]}
        assert upd and upd[0]["task_ref"] in linked and upd[0]["new_due_local"].endswith("16:30"), p["items"]

    @pytest.mark.skip(reason="Superseded 2026-12-04: V1 auto-captures clear items, so there is nothing pending to confirm")
    def test_confirm_non_http_failure_resets(self, api):
        work = next(c for c in api("trainer").get("/api/channels").json() if c["name"] == "Work")
        m = api("trainer").post(f"/api/channels/{work['id']}/messages", json={"text": "TEST_ Ardmore Flyer to trot at 5pm tomorrow", "client_id": "TEST_" + uuid.uuid4().hex}).json()
        track("messages", m["id"])
        p = wait_proposal(m["id"]); track("proposals", p["id"])
        it = next(i for i in p["items"] if i["type"] in ("task", "instruction"))
        r = api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": [{"idx": it["idx"], "accept": True, "edits": {"due_local": "not-a-date"}}]})
        assert r.status_code == 200, r.text
        res = r.json()["results"][0]
        assert res["ok"] is False and res.get("error"), res
        st = next(i for i in DB.proposals.find_one({"id": p["id"]})["items"] if i["idx"] == it["idx"])
        assert st["status"] == "pending" and st.get("error"), st
        assert DB.tasks.count_documents({"source.proposal_id": p["id"]}) == 0
        # reject to finish
        api("trainer").post(f"/api/proposals/{p['id']}/confirm", json={"items": [{"idx": it["idx"], "accept": False}]})

    def test_clip_tomorrow_due_local(self, api):
        work = next(c for c in api("trainer").get("/api/channels").json() if c["name"] == "Horses for clipping")
        m = api("trainer").post(f"/api/channels/{work['id']}/messages", json={"text": "clip Ardmore Flyer tomorrow", "client_id": "TEST_" + uuid.uuid4().hex}).json()
        track("messages", m["id"])
        p = wait_proposal(m["id"]); track("proposals", p["id"])
        print("PROPOSAL", p["status"], [(i["type"], i.get("due_local"), i.get("service")) for i in p["items"]])
        sr = [i for i in p["items"] if i["type"] == "service_request"]
        tom = (date.today() + timedelta(days=1)).isoformat()
        assert sr and (sr[0].get("due_local") or "").startswith(tom), p["items"]
