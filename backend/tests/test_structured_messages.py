# Structured chat messages (POST /api/channels/{cid}/structured): formatting, validation, records, idempotency, no AI.
# Runs against the <DB>_autotest copy (conftest X-Yard-Env header); uses TEST_ fixture horses; cleans by id.
import uuid
import pytest
from conftest import DB, HID, track

WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
H1, H2, H3 = HID["Helvick Dancer"], HID["Clonea Whisper"], HID["Portlaw Breeze"]
NAME = {h["id"]: h["name"] for h in DB.horses.find({"id": {"$in": [H1, H2, H3]}}, {"_id": 0, "id": 1, "name": 1})}


def cid():
    return "TEST_s" + uuid.uuid4().hex


def _track_msg(mid):
    track("messages", mid)
    track("structured_entries", mid, field="message_id")
    for c in ("measurements", "observations", "treatment_instructions", "charge_candidates", "events", "write_journal"):
        track(c, mid, field="source.message_id")
    track("message_identity", mid, field="message_id")


def post(api, body, key=None):
    r = api(key).post(f"/api/channels/{WORK}/structured", json=body)
    if r.status_code == 200 and r.json().get("id"):
        _track_msg(r.json()["id"])
    return r


class TestStructuredHappy:
    def test_peptizole_two_horses(self, api):
        r = post(api, {"client_id": cid(), "type": "peptizole", "entries": [
            {"horse_id": H1, "start_date": "2026-12-07", "last_date": "2026-12-14"},
            {"horse_id": H2, "start_date": "2026-12-08", "last_date": "2026-12-10"}]})
        assert r.status_code == 200, r.text
        m = r.json()
        assert m["kind"] == "structured"
        assert m["text"] == f"Peptizole\n{NAME[H1]} — 07/12 to 14/12\n{NAME[H2]} — 08/12 to 10/12"
        assert [e["status"] for e in m["structured"]["entries"]] == ["saved", "saved"]
        db_m = DB.messages.find_one({"id": m["id"]})
        assert db_m["analyse"] is False and db_m["structured"]["type"] == "peptizole"
        ins = list(DB.treatment_instructions.find({"source.message_id": m["id"]}))
        assert len(ins) == 2
        i1 = next(i for i in ins if i["horse_id"] == H1)
        assert i1["status"] == "draft" and i1["product"] == "Peptizole" and i1["start_date"] == "2026-12-07" and i1["end_date"] == "2026-12-14"
        assert DB.administrations.count_documents({"source.message_id": m["id"]}) == 0
        ch = list(DB.charge_candidates.find({"source.message_id": m["id"]}))
        assert ch and all(c["status"] == "potential" and c["service_code"] == "MED" for c in ch)
        assert {c["horse_id"] for c in ch} == {H1, H2}
        se = list(DB.structured_entries.find({"message_id": m["id"]}, {"_id": 0}))
        assert len(se) == 2
        for e in se:
            for k in ("horse_id", "horse_name", "type", "values", "reported_at", "sender_id", "channel_id", "message_id"):
                assert e.get(k), k
            assert e["channel_id"] == WORK
        # no AI processing
        assert DB.processing_jobs.count_documents({"message_id": m["id"]}) == 0
        assert DB.jobs.count_documents({"$or": [{"message_id": m["id"]}, {"payload.message_id": m["id"]}]}) == 0
        assert DB.proposals.count_documents({"message_id": m["id"]}) == 0
        g = api(None).get(f"/api/messages/{m['id']}/structured")
        assert g.status_code == 200 and len(g.json()) == 2 and "_id" not in g.json()[0]
        h = api(None).get(f"/api/horses/{H1}").json()
        assert any((ev.get("source") or {}).get("message_id") == m["id"] for ev in h["timeline"])

    def test_temperatures(self, api):
        r = post(api, {"client_id": cid(), "type": "temperatures", "entries": [
            {"horse_id": H1, "temperature": 37.8}, {"horse_id": H2, "temperature": 38}, {"horse_id": H3, "temperature": 38.25}]})
        assert r.status_code == 200, r.text
        m = r.json()
        lines = m["text"].split("\n")
        assert lines[0] == "Temperatures" and lines[1] == f"{NAME[H1]} — 37.8°" and lines[2] == f"{NAME[H2]} — 38°"
        ms = list(DB.measurements.find({"source.message_id": m["id"]}))
        assert len(ms) == 3
        assert all(x["type"] == "temperature" and x["unit"] == "C" for x in ms)
        v = next(x for x in ms if x["horse_id"] == H1)["value"]
        print("measurement value repr:", repr(v), type(v))
        assert float(v) == 37.8

    def test_oats(self, api):
        r = post(api, {"client_id": cid(), "type": "oats_left", "entries": [{"horse_id": H1}, {"horse_id": H2}]})
        assert r.status_code == 200, r.text
        m = r.json()
        assert m["text"] == f"Left their oats behind\n{NAME[H1]}\n{NAME[H2]}"
        obs = list(DB.observations.find({"source.message_id": m["id"]}))
        assert len(obs) == 2 and all(o["text"] == "Left their oats behind" for o in obs)

    def test_antepsin_and_duplicate_client_id(self, api):
        c = cid()
        body = {"client_id": c, "type": "antepsin", "entries": [{"horse_id": H1, "start_date": "2026-12-01", "last_date": "2026-12-01"}]}
        r1 = post(api, body)
        assert r1.status_code == 200, r1.text
        r2 = post(api, body)
        assert r2.status_code == 200 and r2.json().get("duplicate") is True and r2.json()["id"] == r1.json()["id"]
        assert DB.messages.count_documents({"client_id": c}) == 1
        assert DB.structured_entries.count_documents({"message_id": r1.json()["id"]}) == 1
        assert DB.treatment_instructions.count_documents({"source.message_id": r1.json()["id"]}) == 1


class TestStructuredValidation:
    def _n(self):
        return (DB.horses.count_documents({}), DB.messages.count_documents({"channel_id": WORK}))

    @pytest.mark.parametrize("body,code,frag", [
        ({"type": "temperatures", "entries": [{"horse_id": "nonexistent-horse", "temperature": 37.5}]}, 422, "Select each horse"),
        ({"type": "peptizole", "entries": [{"horse_id": H1, "start_date": "2026-12-10", "last_date": "2026-12-05"}]}, 422, "before start"),
        ({"type": "peptizole", "entries": [{"horse_id": H1}]}, 422, "required"),
        ({"type": "temperatures", "entries": [{"horse_id": H1, "temperature": 29.9}]}, 422, "30"),
        ({"type": "temperatures", "entries": [{"horse_id": H1, "temperature": 45.1}]}, 422, "30"),
        ({"type": "temperatures", "entries": [{"horse_id": H1}]}, 422, "temperature"),
        ({"type": "aspirin", "entries": [{"horse_id": H1}]}, 400, "Unknown"),
        ({"type": "oats_left", "entries": []}, 422, "between"),
        ({"type": "peptizole", "entries": [{"horse_id": H1, "start_date": "2026-13-40", "last_date": "2026-12-05"}]}, 422, ""),
    ])
    def test_rejects(self, api, body, code, frag):
        before = self._n()
        r = post(api, {"client_id": cid(), **body})
        assert r.status_code == code, r.text
        assert frag in r.text
        assert self._n() == before

    def test_restricted_staff_cannot_use_other_barn_horse(self, api):
        r = post(api, {"client_id": cid(), "type": "oats_left", "entries": [{"horse_id": H3}]}, key="staff_a")  # barn C; staff_a barn A
        assert r.status_code in (403, 422), r.text

    def test_duplicate_horse_in_same_message(self, api):
        r = post(api, {"client_id": cid(), "type": "oats_left", "entries": [{"horse_id": H1}, {"horse_id": H1}]})
        print("duplicate horse in one message ->", r.status_code, r.text[:200])
        assert r.status_code == 422, "same horse twice in one structured message is accepted (creates 2 records)"


class TestHRI:
    def test_hri_get(self, api):
        r = api(None).get("/api/admin/hri")
        # in the autotest env HRI is intentionally unavailable (409); main env returns settings (verified via curl)
        assert r.status_code in (200, 409), r.text
        if r.status_code == 200:
            assert r.json()["credentials"] is None and r.json()["runs"] == []

    def test_cron_unauth(self):
        import requests
        from conftest import BASE_URL
        r = requests.post(f"{BASE_URL}/api/cron/hri-sync")
        assert r.status_code == 401, r.text
