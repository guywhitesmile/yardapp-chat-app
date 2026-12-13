# Horse Dailies (Demo) page backend: POST /api/horse-dailies-demo — records, idempotency, validation (autotest DB, TEST_ horses).
import uuid
import pytest
from conftest import DB, HID, track

H1, H2, H3 = HID["Helvick Dancer"], HID["Clonea Whisper"], HID["Portlaw Breeze"]


def cid():
    return "TEST_hdd" + uuid.uuid4().hex


def _track(c):
    sid = f"dailies-demo:{c}"
    track("structured_entries", c, field="demo_client_id")
    for coll in ("measurements", "observations", "treatment_instructions", "charge_candidates", "events", "write_journal"):
        track(coll, sid, field="source.message_id")


def post(api, body):
    _track(body["client_id"])
    return api(None).post("/api/horse-dailies-demo", json=body)


class TestDemoHappy:
    def test_peptizole_records_and_charges(self, api):
        c = cid()
        r = post(api, {"client_id": c, "type": "peptizole", "entries": [
            {"horse_id": H1, "start_date": "2026-12-07", "last_date": "2026-12-14", "note": "with feed"},
            {"horse_id": H2, "start_date": "2026-12-08", "last_date": "2026-12-10"}]})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["type"] == "peptizole" and d["label"] == "Peptizole" and d["reported_at"]
        assert [e["status"] for e in d["entries"]] == ["saved", "saved"]
        assert d["entries"][0]["values"] == {"start_date": "2026-12-07", "last_date": "2026-12-14", "note": "with feed"}
        sid = f"dailies-demo:{c}"
        ins = list(DB.treatment_instructions.find({"source.message_id": sid}))
        assert len(ins) == 2 and all(i["product"] == "Peptizole" and i["status"] == "draft" for i in ins)
        ch = list(DB.charge_candidates.find({"source.message_id": sid}))
        assert ch and all(x["status"] == "potential" and x["service_code"] == "MED" for x in ch)
        assert {x["horse_id"] for x in ch} == {H1, H2}
        se = list(DB.structured_entries.find({"demo_client_id": c}, {"_id": 0}))
        assert len(se) == 2 and all(e["via"] == "horse_dailies_demo" and e["message_id"] is None for e in se)
        h = api(None).get(f"/api/horses/{H1}")
        assert h.status_code == 200
        assert any((ev.get("source") or {}).get("message_id") == sid for ev in h.json()["timeline"]), "not in horse timeline"

    def test_duplicate_client_id(self, api):
        c = cid()
        body = {"client_id": c, "type": "antepsin", "entries": [{"horse_id": H1, "start_date": "2026-12-07", "last_date": "2026-12-07"}]}
        assert post(api, body).status_code == 200
        r2 = post(api, body)
        assert r2.status_code == 200 and r2.json().get("duplicate") is True
        assert "_id" not in r2.json()["entries"][0]
        assert DB.structured_entries.count_documents({"demo_client_id": c}) == 1
        assert DB.treatment_instructions.count_documents({"source.message_id": f"dailies-demo:{c}"}) == 1

    def test_temperatures(self, api):
        c = cid()
        r = post(api, {"client_id": c, "type": "temperatures", "entries": [{"horse_id": H1, "temperature": 38.25}, {"horse_id": H2, "temperature": 30}]})
        assert r.status_code == 200, r.text
        ms = list(DB.measurements.find({"source.message_id": f"dailies-demo:{c}"}))
        assert len(ms) == 2 and all(m["type"] == "temperature" and m["unit"] == "C" for m in ms)
        h = api(None).get(f"/api/horses/{H1}").json()
        assert any((ev.get("source") or {}).get("message_id") == f"dailies-demo:{c}" for ev in h["timeline"])

    def test_oats(self, api):
        c = cid()
        r = post(api, {"client_id": c, "type": "oats_left", "entries": [{"horse_id": H3, "note": "half"}]})
        assert r.status_code == 200, r.text
        o = list(DB.observations.find({"source.message_id": f"dailies-demo:{c}"}))
        assert len(o) == 1 and o[0]["text"] == "Left their oats behind — half"
        h = api(None).get(f"/api/horses/{H3}").json()
        assert any((ev.get("source") or {}).get("message_id") == f"dailies-demo:{c}" for ev in h["timeline"])


class TestDemoValidation:
    @pytest.mark.parametrize("body,code", [
        ({"type": "temperatures", "entries": [{"horse_id": "nope", "temperature": 38}]}, 422),
        ({"type": "peptizole", "entries": [{"horse_id": H1, "start_date": "2026-12-07"}]}, 422),
        ({"type": "peptizole", "entries": [{"horse_id": H1, "start_date": "2026-12-07", "last_date": "2026-12-01"}]}, 422),
        ({"type": "temperatures", "entries": [{"horse_id": H1, "temperature": 29.9}]}, 422),
        ({"type": "temperatures", "entries": [{"horse_id": H1, "temperature": 45.1}]}, 422),
        ({"type": "temperatures", "entries": [{"horse_id": H1}]}, 422),
        ({"type": "oats_left", "entries": []}, 422),
        ({"type": "oats_left", "entries": [{"horse_id": H1}, {"horse_id": H1}]}, 422),
        ({"type": "bogus", "entries": [{"horse_id": H1}]}, 400),
        ({"type": "peptizole", "entries": [{"horse_id": H1, "start_date": "bad", "last_date": "2026-12-01"}]}, 422),
    ])
    def test_rejects(self, api, body, code):
        c = cid()
        r = post(api, {"client_id": c, **body})
        assert r.status_code == code, r.text
        assert DB.structured_entries.count_documents({"demo_client_id": c}) == 0

    def test_restricted_staff_other_barn(self, api):
        c = cid()
        _track(c)
        r = api("staff_a").post("/api/horse-dailies-demo", json={"client_id": c, "type": "oats_left", "entries": [{"horse_id": H2}]})
        assert r.status_code == 422, r.text
