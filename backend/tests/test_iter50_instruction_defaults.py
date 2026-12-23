# Iteration 50: posting an instruction is the request itself. Status is preset server-side when missing
# (Vet/Farrier/Chiro/Physio: Requested; Clipping: Needs clipping; Bandages: Instruction; Other Medication: Instructed;
# Stomach scope mode: Request scope) and reaches the portals; completion flows to Dailies, horse record, Accounts.
# Runs against the <DB>_autotest copy (conftest X-Yard-Env header), preview auto-login + preview-role; run with -n 0.
import uuid
from datetime import date
import pytest
from conftest import HID, track

WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
TODAY = date.today().isoformat()


def _track(mid):
    track("messages", mid)
    track("structured_entries", mid, field="message_id")
    for c in ("measurements", "observations", "treatment_instructions", "charge_candidates", "events", "write_journal", "plans", "operations", "service_requests"):
        track(c, mid, field="source.message_id")
    track("message_identity", mid, field="message_id")


def post(api, kind, entries):
    r = api(None).post(f"/api/channels/{WORK}/structured", json={"client_id": "TEST_i50" + uuid.uuid4().hex, "type": kind, "entries": entries})
    if r.status_code == 200 and r.json().get("id"):
        _track(r.json()["id"])
    return r


def vals(r):
    return r.json()["structured"]["entries"][0]["values"]


def role(api, r):
    x = api(None).post("/api/preview-role", json={"role": r})
    assert x.status_code == 200, x.text


def row(api, kind, hid, title=None):
    v = api(None).get(f"/api/portal/{kind}", params={"date": TODAY})
    assert v.status_code == 200, v.text
    rows = [x for x in v.json()["rows"] if hid in x["horse_ids"] and not x["done"] and (not title or title in x["title"])]
    assert rows, f"{hid} not in {kind} portal: {[(x['title'], x['horse_ids']) for x in v.json()['rows']]}"
    return rows[-1]


def daily(api, row_id):
    d = api(None).get("/api/dailies2", params={"date": TODAY}).json()
    return next((x for g in d["groups"].values() for x in g if x.get("row_id") == row_id), None)


def acct(api, key):
    secs = api(None).get("/api/accounts/day", params={"date": TODAY}).json()["sections"]
    return next((s for s in secs if s["key"] == key), None)


@pytest.fixture(scope="module", autouse=True)
def back_to_trainer(api):
    yield
    api(None).post("/api/preview-role", json={"role": "trainer"})


class TestDefaults:
    def test_types_flags(self, api):
        forms = api(None).get("/api/structured/types").json()["forms"]
        exp = {"vet_board": ("status", "Requested"), "farrier": ("status", "Requested"), "chiropractor": ("status", "Requested"), "physio": ("status", "Requested"),
               "clipping": ("status", "Needs clipping"), "bandages": ("status", "Instruction"), "other_medication": ("status", "Instructed"),
               "stomach_scope": ("mode", "Request scope")}
        for k, (fk, dv) in exp.items():
            f = next(x for x in forms[k]["fields"] if x["k"] == fk)
            assert f.get("default") == dv and f.get("advanced") is True, (k, f)
        clip = next(x for x in forms["clipping"]["fields"] if x["k"] == "clip")
        assert clip.get("main") is True
        w = next(x for x in forms["weights"]["fields"] if x["k"] == "mode")
        assert w.get("default") == "Record weight"
        t = next(x for x in forms["trot_up"]["fields"] if x["k"] == "mode")
        assert t.get("default") == "Instruction"

    @pytest.mark.parametrize("kind,values,key,exp", [
        ("vet_board", {"procedure": "Vaccination", "date": TODAY}, "status", "Requested"),
        ("farrier", {"activity": "Feet check", "date": TODAY}, "status", "Requested"),
        ("chiropractor", {"date": TODAY}, "status", "Requested"),
        ("physio", {"date": TODAY}, "status", "Requested"),
        ("clipping", {"clip": "Trace", "date": TODAY}, "status", "Needs clipping"),
        ("bandages", {"type": "Poultice", "start": TODAY}, "status", "Instruction"),
        ("other_medication", {"product": "TEST_Bute", "start": TODAY}, "status", "Instructed"),
        ("stomach_scope", {"date": TODAY}, "mode", "Request scope"),
        ("weights", {"kg": 480, "date": TODAY}, "mode", "Record weight"),
    ])
    def test_default_filled_when_missing(self, api, kind, values, key, exp):
        r = post(api, kind, [{"horse_id": HID["Kilmeadan Quest"], "values": values}])
        assert r.status_code == 200, r.text
        assert vals(r)[key] == exp

    def test_empty_string_status_filled(self, api):
        r = post(api, "farrier", [{"horse_id": HID["Kilmeadan Quest"], "values": {"activity": "Feet check", "status": "", "date": TODAY}}])
        assert r.status_code == 200 and vals(r)["status"] == "Requested"

    def test_bogus_status_rejected(self, api):
        r = post(api, "vet_board", [{"horse_id": HID["Kilmeadan Quest"], "values": {"procedure": "Bloods", "status": "Done!", "date": TODAY}}])
        assert r.status_code == 422

    def test_scope_record_result_requires_result(self, api):
        r = post(api, "stomach_scope", [{"horse_id": HID["Kilmeadan Quest"], "values": {"mode": "Record result", "date": TODAY}}])
        assert r.status_code == 422


class TestEndToEnd:
    def test_vet_bloods_result_flows(self, api):
        h = HID["Helvick Dancer"]
        r = post(api, "vet_board", [{"horse_id": h, "values": {"procedure": "Bloods", "date": TODAY}}])
        assert r.status_code == 200 and vals(r)["status"] == "Requested"
        role(api, "visiting_vet")
        try:
            rw = row(api, "vet", h, "Bloods")
            assert rw["result_required"] is True
            assert api(None).post("/api/portal/vet/done", json={"date": TODAY, "row_id": rw["row_id"]}).status_code == 422
            ok = api(None).post("/api/portal/vet/done", json={"date": TODAY, "row_id": rw["row_id"], "result": "TEST_i50 CK normal"})
            assert ok.status_code == 200, ok.text
        finally:
            role(api, "trainer")
        dl = daily(api, rw["row_id"])
        assert dl and dl["portal_done"]["result"] == "TEST_i50 CK normal"
        hd = api(None).get(f"/api/horses/{h}").json()
        mid = r.json()["id"]
        assert len([s for s in hd["structured"] if s.get("message_id") == mid]) == 1
        plans = [p for p in hd["plans"] if (p.get("source") or {}).get("message_id") == mid]
        assert len(plans) == 1 and plans[0]["status"] == "reported_completed" and plans[0].get("result") == "TEST_i50 CK normal"
        vet = acct(api, "veterinary")
        jobs = [j for j in vet["jobs"] if j["source"]["row_id"] == rw["row_id"]]
        assert len(jobs) == 1 and jobs[0]["amount"] is None and jobs[0]["result"] == "TEST_i50 CK normal"

    def test_farrier_trim_not_chargeable(self, api):
        h = HID["Clonea Whisper"]
        r = post(api, "farrier", [{"horse_id": h, "values": {"activity": "Trim", "date": TODAY}}])
        assert r.status_code == 200 and vals(r)["status"] == "Requested"
        role(api, "farrier")
        try:
            rw = row(api, "farrier", h)
            assert api(None).post("/api/portal/farrier/done", json={"date": TODAY, "row_id": rw["row_id"]}).status_code == 200
        finally:
            role(api, "trainer")
        dl = daily(api, rw["row_id"])
        assert dl and dl.get("portal_done")
        secs = api(None).get("/api/accounts/day", params={"date": TODAY}).json()["sections"]
        assert not [s for s in secs if s["key"] in ("farrier", "farriery")]
        assert not [j for s in secs for j in s.get("jobs", []) if (j.get("source") or {}).get("row_id") == rw["row_id"]]

    def test_clipping_full_shows_clip_type(self, api):
        h = HID["Portlaw Breeze"]
        r = post(api, "clipping", [{"horse_id": h, "values": {"clip": "Full", "date": TODAY}}])
        assert r.status_code == 200 and vals(r)["status"] == "Needs clipping"
        role(api, "clipper")
        try:
            rw = row(api, "clipping", h)
            assert "Full" in rw["title"], rw["title"]
            assert api(None).post("/api/portal/clipping/done", json={"date": TODAY, "row_id": rw["row_id"]}).status_code == 200
        finally:
            role(api, "trainer")
        assert daily(api, rw["row_id"]).get("portal_done")
        assert [j for j in acct(api, "clipping")["jobs"] if j["source"]["row_id"] == rw["row_id"]]

    @pytest.mark.parametrize("kind", ["chiropractor", "physio"])
    def test_professional_visit(self, api, kind):
        h = HID["Ardmore Flyer"]
        r = post(api, kind, [{"horse_id": h, "values": {"date": TODAY}}])
        assert r.status_code == 200 and vals(r)["status"] == "Requested"
        role(api, kind)
        try:
            rw = row(api, kind, h)
            ok = api(None).post(f"/api/portal/{kind}/done", json={"date": TODAY, "row_id": rw["row_id"], "result": f"TEST_i50 {kind} findings"})
            assert ok.status_code == 200, ok.text
        finally:
            role(api, "trainer")
        dl = daily(api, rw["row_id"])
        assert dl and dl["portal_done"]["result"] == f"TEST_i50 {kind} findings"
        seen = api(None).get("/api/visits/last-seen", params={"profession": kind}).json()
        assert seen[h]["date"] == TODAY
        hd = api(None).get(f"/api/horses/{h}").json()
        assert len([s for s in hd["structured"] if s.get("message_id") == r.json()["id"]]) == 1

    def test_retrospective_farrier_completed_no_portal_request(self, api):
        # KNOWN BUG (iter50): a post with status Completed lands in the Farrier portal as an open (unticked) row
        import time
        h = HID["Ardmore Flyer"]
        r = post(api, "farrier", [{"horse_id": h, "values": {"activity": "Remove shoes", "status": "Completed", "date": TODAY}}])
        assert r.status_code == 200 and vals(r)["status"] == "Completed"
        role(api, "farrier")
        try:
            mine = []
            for _ in range(10):  # operations sync can lag the post slightly
                v = api(None).get("/api/portal/farrier", params={"date": TODAY}).json()
                mine = [x for x in v["rows"] if h in x["horse_ids"] and "Remove shoes" in x["title"]]
                if mine:
                    break
                time.sleep(0.5)
            print("MINE", [(x["title"], bool(x["done"]), x["state"]) for x in mine])
            assert all(x["done"] for x in mine), f"retrospective work shows as an open portal job: {mine}"
        finally:
            role(api, "trainer")
