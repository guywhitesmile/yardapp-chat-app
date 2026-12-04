"""YardApp v2 core regression suite (security, chat, tasks, treatments, services, accounts, invoices, ops, roster, admin)."""
import base64, hashlib, time, uuid, re
from datetime import date, timedelta
import pytest
from flags import requires_tasks
from conftest import track, DB

WORK = None


def chan(api, name="Work"):
    r = api("trainer").get("/api/channels")
    return next(c for c in r.json() if c["name"] == name)


def horses(api, role="trainer"):
    return {n: h for h in api(role).get("/api/horses").json() for n in [h["name"]] + list(h.get("aliases") or [])}


# ---------- Security / RBAC ----------
class TestSecurity:
    def test_no_token_401(self, api):
        from conftest import BE
        if BE.get("PREVIEW_AUTO_LOGIN_EMAIL") or __import__("os").environ.get("PREVIEW_AUTO_LOGIN_EMAIL"):  # preview auto-login: no-token = owner
            return
        assert api(None).get("/api/channels").status_code == 401

    def test_seven_groups(self, api):
        names = [c["name"] for c in api("trainer").get("/api/channels").json() if c["type"] == "group"]
        for n in ["Work", "Racing", "Horses for clipping", "Ted / Chiropractor", "Gallops and Entries", "H de B Travel", "Knockeen Accidents"]:
            assert n in names

    def test_staff_barn_a_only(self, api):
        hs = api("staff_a").get("/api/horses").json()
        assert hs and all(h["barn_id"] == "A" for h in hs)

    def test_staff_accounts_403(self, api):
        assert api("staff_a").get("/api/accounts/candidates").status_code == 403

    def test_admin_no_rates_no_incidents(self, api):
        assert api("admin_demo").get("/api/accounts/rules").status_code == 403
        r = api("admin_demo").get("/api/incidents")
        assert r.status_code == 403 or r.json() == [] or all("description" not in i for i in r.json())

    def test_staff_cannot_activate(self, api):
        hid = horses(api, "vet")["Helvick Dancer"]["id"]  # self-contained: a TEST_ draft instead of seeded treatments
        d = api("vet").post("/api/treatments", json={"horse_id": hid, "product": "TEST_Altrenogest", "start_date": date.today().isoformat()})
        assert d.status_code == 200, d.text
        r = api("staff_a").post(f"/api/treatments/{d.json()['id']}/activate", json={})
        assert r.status_code == 403


# ---------- Chat ----------
class TestChat:
    def test_send_idempotent_react_ack_read(self, api):
        c = chan(api)
        cid = "TEST_" + uuid.uuid4().hex
        r1 = api("trainer").post(f"/api/channels/{c['id']}/messages", json={"text": "TEST_ hello lads", "client_id": cid, "analyse": False})
        r2 = api("trainer").post(f"/api/channels/{c['id']}/messages", json={"text": "TEST_ hello lads", "client_id": cid, "analyse": False})
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json()["id"] == r2.json()["id"], "client_id dedupe"
        mid = r1.json()["id"]
        track("messages", mid)
        rr = api("staff_a").post(f"/api/channels/{c['id']}/messages", json={"text": "TEST_ reply", "client_id": "TEST_" + uuid.uuid4().hex, "reply_to": mid, "analyse": False})
        track("messages", rr.json().get("id"))
        assert rr.status_code == 200 and rr.json()["reply_to"] == mid
        assert api("staff_a").post(f"/api/messages/{mid}/react", json={"emoji": "👍"}).status_code == 200
        assert api("staff_a").post(f"/api/messages/{mid}/ack", json={}).status_code == 200
        assert api("staff_a").post(f"/api/channels/{c['id']}/read", json={}).status_code == 200
        msgs = api("trainer").get(f"/api/channels/{c['id']}/messages").json()
        ml = msgs if isinstance(msgs, list) else msgs.get("items") or msgs.get("messages")
        m = next(x for x in ml if x["id"] == mid)
        assert m["acks"] and m["reactions"]

    def test_flags_archive_pin(self, api):
        c = chan(api, "Ted / Chiropractor")
        r = api("barn_a").post(f"/api/channels/{c['id']}/flags", json={"archived": True})
        assert r.status_code == 200
        ch = next(x for x in api("barn_a").get("/api/channels").json() if x["id"] == c["id"])
        assert ch["archived"] is True
        api("barn_a").post(f"/api/channels/{c['id']}/flags", json={"archived": False, "pinned": True})
        ch = next(x for x in api("barn_a").get("/api/channels").json() if x["id"] == c["id"])
        assert ch["archived"] is False and ch["pinned"] is True
        api("barn_a").post(f"/api/channels/{c['id']}/flags", json={"pinned": False})

    def test_signed_url_tamper(self, api):
        files = {"file": ("TEST_note.png", base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="), "image/png")}
        r = api("trainer").post("/api/attachments", files=files)
        assert r.status_code == 200, r.text
        aid = r.json()["id"]
        track("attachments", aid)
        u = api("trainer").get(f"/api/attachments/{aid}/url").json()["url"]
        assert api(None).get(u).status_code == 200
        assert api(None).get(re.sub(r"sig=\w", "sig=0", u)).status_code == 403
        assert api(None).get(re.sub(r"exp=\d+", "exp=1000", u)).status_code == 403


# ---------- Ask YardApp ----------
class TestAsk:
    def test_treated_today(self, api):
        r = api("trainer").post("/api/ask", json={"q": "Was Helvick Dancer treated today?", "question": "Was Helvick Dancer treated today?"}, timeout=120)
        assert r.status_code == 200, r.text
        assert "Helvick Dancer" in str(r.json())

    def test_staff_accounts_refused(self, api):
        r = api("staff_a").post("/api/ask", json={"q": "accounts pending", "question": "accounts pending"}, timeout=120)
        assert r.status_code in (200, 403)
        if r.status_code == 200:
            assert "45.00" not in str(r.json())


# ---------- Tasks ----------
@requires_tasks
class TestTasks:
    def test_staff_lifecycle(self, api):
        hs = horses(api, "staff_a")
        aoife = api("staff_a").get("/api/me").json()["user_id"]
        due = (date.today() + timedelta(days=2)).isoformat() + "T10:00:00+00:00"
        r = api("barn_a").post("/api/tasks", json={"title": "TEST_ trot", "horse_ids": [hs["Helvick Dancer"]["id"]], "assignee_id": aoife, "due_at": due})
        assert r.status_code == 200, r.text
        t = r.json()
        tid = t["id"] if "id" in t else t["tasks"][0]["id"]
        st = lambda a, reason="": api("staff_a").post(f"/api/tasks/{tid}/transition", json={"action": a, "reason": reason})
        assert st("acknowledge").json()["status"] == "acknowledged"
        assert st("block").status_code == 400
        assert st("block", "TEST_ lame").json()["status"] == "blocked"
        assert st("start").json()["status"] == "in_progress"
        new = (date.today() + timedelta(days=3)).isoformat() + "T11:00:00+00:00"
        p = api("barn_a").patch(f"/api/tasks/{tid}", json={"due_at": new})
        assert p.status_code == 200, p.text
        jobs = api("barn_a").get(f"/api/tasks/{tid}").json()["jobs"]
        assert any(j["status"] == "cancelled" for j in jobs) and any(j["status"] == "queued" for j in jobs)
        assert st("complete").json()["status"] == "completed"
        api("barn_a").post(f"/api/tasks/{tid}/transition", json={"action": "cancel", "reason": "TEST_ cleanup"})

    def test_staff_cannot_see_triage(self, api):
        r = api("staff_a").get("/api/tasks?scope=triage").json()
        assert not any("Clonea Whisper" in x["title"] for v in r.values() for x in v)


# ---------- Treatments ----------
class TestTreatments:
    def test_draft_cannot_activate(self, api):
        hid = horses(api, "vet")["Helvick Dancer"]["id"]  # self-contained incomplete TEST_ draft (no dose/route/frequency)
        api("vet").post("/api/treatments", json={"horse_id": hid, "product": "TEST_Altrenogest", "start_date": date.today().isoformat()})
        ins = [i for i in api("vet").get("/api/treatments").json() if i["status"] == "draft" and "TEST_Altrenogest" in i["product"]]
        assert ins
        r = api("vet").post(f"/api/treatments/{ins[0]['id']}/activate", json={})
        assert r.status_code == 422 and "missing" in r.json()["detail"]

    def test_full_course(self, api):
        hs = horses(api, "vet")
        tom = (date.today() + timedelta(days=1)).isoformat()
        r = api("vet").post("/api/treatments", json={"horse_id": hs["Portlaw Breeze"]["id"], "product": "TEST_Bute", "dose": "1", "unit": "g", "route": "oral",
                                                     "frequency": "twice daily", "times_local": ["08:00", "18:00"], "start_date": date.today().isoformat(), "end_date": tom, "prescriber": "TEST_ Dr Vet"})
        assert r.status_code == 200, r.text
        iid = r.json()["id"]
        a = api("vet").post(f"/api/treatments/{iid}/activate", json={})
        assert a.status_code == 200, a.text
        assert a.json()["occurrences_created"] == 4
        assert api("vet").post(f"/api/treatments/{iid}/activate", json={}).status_code == 409
        occ = api("vet").get(f"/api/administrations?instruction_id={iid}").json()
        occ = occ if isinstance(occ, list) else occ.get("items", [])
        mine = sorted([o for o in occ if o.get("instruction_id") == iid], key=lambda o: o["due_at"])
        assert len(mine) == 4
        o1 = mine[0]["id"]
        assert api("vet").post(f"/api/administrations/{o1}/record", json={"status": "given"}).status_code == 422
        g = api("vet").post(f"/api/administrations/{o1}/record", json={"status": "given", "actual_dose": "1", "unit": "g", "route": "oral",
                                                                    "administered_at": f"{date.today()}T08:05:00+00:00"})
        assert g.status_code == 200, g.text
        assert api("vet").post(f"/api/administrations/{mine[1]['id']}/record", json={"status": "refused"}).status_code == 422
        assert api("vet").post(f"/api/administrations/{mine[1]['id']}/record", json={"status": "refused", "reason": "TEST_ spat out"}).status_code == 200
        assert api("vet").post(f"/api/treatments/{iid}/stop", json={"reason": ""}).status_code in (400, 422)
        s = api("vet").post(f"/api/treatments/{iid}/stop", json={"reason": "TEST_ done"})
        assert s.status_code == 200 and s.json()["cancelled_occurrences"] >= 1


# ---------- Services & charges ----------
class TestServices:
    def test_clip_done_one_candidate(self, api):
        hs = horses(api, "barn_a")
        hid = hs["Clonea Whisper"]["id"]
        r = api("barn_a").post("/api/services/requests", json={"service": "clipping", "horse_ids": [hid], "notes": "TEST_ clip"})
        assert r.status_code == 200, r.text
        rid = (r.json()[0] if isinstance(r.json(), list) else r.json().get("items", [r.json()])[0])["id"]
        before = [c for c in api("accounts").get("/api/accounts/candidates").json()["items"] if c["source"].get("service_request_id") == rid]
        assert before == []
        d1 = api("barn_a").post(f"/api/services/requests/{rid}/complete", json={"outcome": "TEST_ done"})
        assert d1.status_code == 200, d1.text
        api("barn_a").post(f"/api/services/requests/{rid}/complete", json={"outcome": "TEST_ again"})
        c = [x for x in api("accounts").get("/api/accounts/candidates").json()["items"] if x["source"].get("service_request_id") == rid]
        assert len(c) >= 1
        assert sum(float(x["share"]) for x in c) == pytest.approx(1.0), "completing twice must not duplicate"
        assert all(x["unit_price"] == "45.00" for x in c)


# ---------- Accounts ----------
class TestAccounts:
    @pytest.mark.skip(reason="Requires the removed demo seed charge marked already_in_yardman (demo data deleted 2026-12-04)")
    def test_dup_block_and_decisions(self, api):
        items = api("accounts").get("/api/accounts/candidates").json()["items"]
        dup = [c for c in items if c.get("dup_status") == "already_in_yardman"]
        assert dup, "seeded duplicate expected"
        assert api("accounts").post(f"/api/accounts/candidates/{dup[0]['id']}/decision", json={"action": "approve"}).status_code == 409
        unk = [c for c in items if c["amount"] is None]
        if unk:
            assert api("accounts").post(f"/api/accounts/candidates/{unk[0]['id']}/decision", json={"action": "approve"}).status_code == 409
        for a in ("decline", "query", "defer"):
            assert api("accounts").post(f"/api/accounts/candidates/{dup[0]['id']}/decision", json={"action": a}).status_code == 400

    def test_staff_cannot_decide(self, api):
        items = api("accounts").get("/api/accounts/candidates").json()["items"]
        assert api("staff_a").post(f"/api/accounts/candidates/{items[0]['id']}/decision", json={"action": "approve"}).status_code == 403

    def test_rule_version(self, api):
        r = api("accounts").post("/api/accounts/rules", json={"code": "TEST_RULE", "name": "TEST_ rule", "service_type": "chiropractor", "unit_price": "10.00", "vat_rate": "0.23", "effective_from": "2026-01-01"})
        assert r.status_code == 200, r.text
        r2 = api("accounts").post("/api/accounts/rules", json={"code": "TEST_RULE", "name": "TEST_ rule", "service_type": "chiropractor", "unit_price": "12.00", "vat_rate": "0.23", "effective_from": "2026-06-01"})
        track("charge_rules", r.json().get("id"), r2.json().get("id"))
        assert r2.json().get("version", 0) >= 2


# ---------- Invoices ----------
class TestInvoices:
    CSV = ("supplier,invoice_number,invoice_date,invoice_net,invoice_vat,invoice_gross,description,horse,service_date,quantity,unit_price,net,vat,gross\n"
           "TEST_Clippers Ltd,TEST-INV-{n},2026-12-03,100.00,23.00,150.00,Full clip,Kilmeadan Quest,{d},1,45.00,45.00,10.35,55.35\n"
           "TEST_Clippers Ltd,TEST-INV-{n},2026-12-03,100.00,23.00,150.00,Clip,Unknown Horse ZZZ,{d},1,40.00,40.00,9.20,49.20\n"
           "TEST_Clippers Ltd,TEST-INV-{n},2026-12-03,100.00,23.00,150.00,haylage,,{d},1,15.00,15.00,3.45,18.45\n")

    def test_upload_flags_and_dup(self, api):
        n = uuid.uuid4().hex[:6]
        d = (date.today() - timedelta(days=1)).isoformat()
        # self-contained: a completed TEST_ clip on the invoice horse gives the candidate the line should match
        hid = horses(api, "barn_a")["Kilmeadan Quest"]["id"]
        sr = api("barn_a").post("/api/services/requests", json={"service": "clipping", "horse_ids": [hid], "notes": "TEST_ inv clip"}).json()
        api("barn_a").post(f"/api/services/requests/{sr[0]['id']}/complete", json={"outcome": "TEST_ done"})
        raw = self.CSV.format(n=n, d=d).encode()
        r = api("accounts").post("/api/invoices/upload", files={"file": (f"TEST_{n}.csv", raw, "text/csv")})
        assert r.status_code == 200, r.text
        iid = r.json()["id"]
        track("invoices", iid); track("invoice_lines", iid, field="invoice_id")
        inv = api("accounts").get(f"/api/invoices/{iid}").json()
        for _ in range(10):
            if inv.get("status") not in ("processing", "received"):
                break
            time.sleep(3)
            inv = api("accounts").get(f"/api/invoices/{iid}").json()
        print("INV", {k: v for k, v in inv.items() if k not in ("lines",)}); print("LINES", [(l.get("description"), l.get("status"), l.get("flags"), l.get("classification")) for l in inv.get("lines", [])])
        s = str(inv).lower()
        assert inv["flags"] and "unknown_horse" in s and "yard_overhead" in s and "matched_candidate" in s
        r2 = api("accounts").post("/api/invoices/upload", files={"file": (f"TEST_{n}.csv", raw, "text/csv")})
        assert r2.status_code in (200, 409) and ("duplicate" in r2.text.lower())

    def test_inbound_webhook(self, api, inbound_secret):
        mid = "TEST_" + uuid.uuid4().hex
        body = {"message_id": mid, "from": "TEST_sup@example.com", "subject": "TEST inv",
                "attachments": [{"filename": "TEST_x.csv", "content_type": "text/csv", "content_base64": base64.b64encode(self.CSV.format(n=mid[-6:], d="2026-12-01").encode()).decode()}]}
        assert api(None).post("/api/invoices/inbound", json=body, headers={"x-inbound-secret": "bad"}).status_code == 401
        r = api(None).post("/api/invoices/inbound", json=body, headers={"x-inbound-secret": inbound_secret})
        track("mailbox_ingestions", mid, field="message_id")
        for i in (r.json().get("invoices") or []):
            track("invoices", i["id"]); track("invoice_lines", i["id"], field="invoice_id")
        assert r.status_code == 200 and r.json()["invoices"]
        r = api(None).post("/api/invoices/inbound", json=body, headers={"x-inbound-secret": inbound_secret})
        assert r.json().get("duplicate") is True


# ---------- Racing / Travel / Incidents ----------
class TestOps:
    @pytest.mark.skip(reason="Requires removed demo seed race entries (demo data deleted 2026-12-04); race creation is covered in iter2 TestRacing")
    def test_racing_validate_gate(self, api):
        races = api("racing").get("/api/racing/races").json()
        entries = [e for r in races for e in r.get("entries", [])]
        assert entries, races[:1]
        e = entries[0]
        r = api("trainer").post(f"/api/racing/entries/{e['id']}/enter", json={})
        if not e.get("validated_by_office"):
            assert r.status_code == 409
        assert api("racing").post(f"/api/racing/entries/{e['id']}/withdraw", json={}).status_code == 400

    def test_trip_lifecycle(self, api):
        hs = horses(api)
        hid = hs["Ardmore Flyer"]["id"]
        loc0 = api("trainer").get(f"/api/horses/{hid}").json()["location"]
        r = api("racing").post("/api/trips", json={"name": "TEST_ trip", "destination": "Leopardstown", "horse_ids": [hid], "staff_ids": [],
                                                   "depart_at": f"{date.today()}T09:00:00+00:00", "return_at": f"{date.today()}T18:00:00+00:00",
                                                   "bookings": [{"type": "ferry", "ref": "TEST_REF123"}]})
        assert r.status_code == 200, r.text
        tid = r.json()["id"]
        track("trips", tid)
        assert api("trainer").get(f"/api/horses/{hid}").json()["location"] == loc0
        assert api("racing").post(f"/api/trips/{tid}/depart", json={}).status_code == 200
        assert "travel" in str(api("trainer").get(f"/api/horses/{hid}").json()["location"]).lower()
        assert api("racing").post(f"/api/trips/{tid}/arrive", json={}).status_code == 200
        rr = api("racing").post(f"/api/trips/{tid}/return", json={})
        assert rr.status_code == 200, rr.text
        assert "home" in str(api("trainer").get(f"/api/horses/{hid}").json()["location"]).lower()
        st = [t for t in api("staff_a").get("/api/trips").json() if t["id"] == tid]
        assert not st or "TEST_REF123" not in str(st)

    def test_incident_confidential(self, api):
        r = api("staff_a").post("/api/incidents", json={"occurred_at": f"{date.today()}T08:00:00+00:00", "location": "TEST_ yard",
                                                        "description": "TEST_ slipped", "injured_person": "TEST_ person"})
        assert r.status_code == 200, r.text
        iid = r.json()["id"]
        track("incidents", iid)
        assert api("staff_a").get(f"/api/incidents/{iid}").status_code == 404
        assert api("trainer").get(f"/api/incidents/{iid}").status_code == 404
        assert api("admin_demo").get(f"/api/incidents/{iid}").status_code == 404
        h = api("hs").get(f"/api/incidents/{iid}")
        assert h.status_code == 200 and h.json()["description"] == "TEST_ slipped"


# ---------- Roster import ----------
class TestRoster:
    def test_dry_run_commit_recommit(self, api):
        n = uuid.uuid4().hex[:5]
        csv = ("name,stable_name,aliases,external_yardman_id,sex,date_of_birth,barn_id,unnamed_id\n"
               f"TEST_Horse{n},,,,gelding,2020-01-01,A,\nTEST_Horse{n},,,,gelding,2020-01-01,A,\n"
               f"TEST_Bad{n},,,X12,mare,2020-01-01,A,\nTEST_Barn{n},,,,mare,2020-01-01,ZZ,\n")
        r = api("admin_demo").post("/api/imports/roster/dry-run", files={"file": ("TEST_roster.csv", csv.encode(), "text/csv")})
        assert r.status_code == 200, r.text
        b = r.json()
        track("import_batches", b.get("id"))
        assert b["summary"] == {"create": 1, "skip_existing": 0, "error": 3}
        c = api("admin_demo").post(f"/api/imports/roster/{b['id']}/commit")
        track("horses", *[h["id"] for h in DB.horses.find({"name": f"TEST_Horse{n}"}, {"id": 1})])
        assert c.status_code == 200 and c.json()["created"] == 1
        assert api("admin_demo").post(f"/api/imports/roster/{b['id']}/commit").status_code == 409


# ---------- Dailies / Admin ----------
class TestDailiesAdmin:
    def test_dailies_accounts_visibility(self, api):
        t = api("trainer").get("/api/dailies").json()
        s = api("staff_a").get("/api/dailies").json()
        assert "accounts" in str(t).lower()
        assert not s.get("accounts")

    def test_admin_endpoints(self, api):
        for p in ("/api/users", "/api/admin/health", "/api/admin/config", "/api/admin/audit"):
            assert api("admin_demo").get(p).status_code == 200, p
        assert api("staff_a").get("/api/admin/health").status_code == 403
        assert api("admin_demo").post("/api/admin/demo-reset", json={"confirm": "nope"}).status_code in (400, 422)
