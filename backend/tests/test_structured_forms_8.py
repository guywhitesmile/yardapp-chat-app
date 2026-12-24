# Structured chat categories 2.0 (8 new forms): validation, hidden-field dropping, record routing, summaries, withdraw on delete.
# Runs against the <DB>_autotest copy (conftest X-Yard-Env header); uses TEST_ fixture horses; cleans by id.
import uuid
from datetime import date
import pytest
from conftest import DB, HID, track

WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
H1, H2 = HID["Helvick Dancer"], HID["Clonea Whisper"]
TODAY = date.today().isoformat()


def cid():
    return "TEST_f" + uuid.uuid4().hex


def _track(mid):
    track("messages", mid)
    track("structured_entries", mid, field="message_id")
    for c in ("measurements", "observations", "treatment_instructions", "charge_candidates", "events", "write_journal"):
        track(c, mid, field="source.message_id")
    track("message_identity", mid, field="message_id")


def post(api, t, entries):
    r = api(None).post(f"/api/channels/{WORK}/structured", json={"client_id": cid(), "type": t, "entries": entries})
    if r.status_code == 200 and r.json().get("id"):
        _track(r.json()["id"])
    return r


class TestTypes:
    def test_types_endpoint(self, api):
        r = api(None).get("/api/structured/types")
        assert r.status_code == 200
        d = r.json()
        assert set(d["forms"]) == {"vet_board", "trot_up", "weights", "bandages", "stomach_scope", "other_medication", "clipping", "farrier", "chiropractor", "physio"}
        assert len(d["top"]) == 4
        assert isinstance(d["products"], list)


class TestValidation:
    @pytest.mark.parametrize("t,vals,frag", [
        ("vet_board", {"status": "Requested", "date": TODAY}, "procedure"),
        ("vet_board", {"procedure": "Bloodz", "status": "Requested", "date": TODAY}, "from the list"),
        ("trot_up", {"mode": "Result", "date": TODAY}, "result"),
        ("weights", {"mode": "Record weight", "kg": 150, "date": TODAY}, "200"),
        ("weights", {"mode": "Record weight", "kg": 850, "date": TODAY}, "200"),
        ("weights", {"mode": "Record weight", "date": TODAY}, "weight"),
        ("weights", {"mode": "Record weight", "kg": "abc", "date": TODAY}, "number"),
        ("bandages", {"type": "Poultice", "status": "Applied", "start": "2026-12-10", "last": "2026-12-05"}, "before"),
        ("other_medication", {"product": "Bute", "status": "Started", "start": "2026-12-10", "last": "2026-12-01"}, "before"),
        ("other_medication", {"status": "Started", "start": TODAY}, "medication"),
        ("clipping", {"status": "Clipped", "date": "not-a-date"}, "date"),
        ("farrier", {"activity": "Lost shoe", "status": "Bogus", "date": TODAY}, "status"),  # a missing status now defaults to Requested; an invalid one is refused
        ("stomach_scope", {"mode": "Record result", "date": TODAY}, "result"),
    ])
    def test_rejects(self, api, t, vals, frag):
        r = post(api, t, [{"horse_id": H1, "values": vals}])
        assert r.status_code == 422, r.text
        assert frag in r.text.lower()

    def test_text_field_non_string_no_500(self, api):
        r = post(api, "bandages", [{"horse_id": H1, "values": {"type": "Bandage", "status": "Applied", "start": TODAY, "frequency": 5}}])
        assert r.status_code in (200, 422), f"{r.status_code} {r.text[:200]}"


class TestHappy:
    def test_trot_up_hidden_when_dropped(self, api):
        r = post(api, "trot_up", [{"horse_id": H1, "values": {"mode": "Result", "when": "Morning", "time": "9am", "result": "Sound", "date": TODAY}, "note": "TEST trot"}])
        assert r.status_code == 200, r.text
        v = r.json()["structured"]["entries"][0]["values"]
        assert "when" not in v and "time" not in v and v["result"] == "Sound" and v["kind"] == "observation"
        assert "Sound" in r.json()["text"] and "TEST trot" in r.json()["text"]

    def test_trot_instruction_specific_time(self, api):
        r = post(api, "trot_up", [{"horse_id": H1, "values": {"mode": "Instruction", "when": "Specific time", "time": "11:30", "result": "Sound", "date": TODAY}}])
        assert r.status_code == 200, r.text
        v = r.json()["structured"]["entries"][0]["values"]
        assert v["time"] == "11:30" and "result" not in v and v["kind"] == "instruction"

    def test_weights_record_comma_to_measurement(self, api):
        r = post(api, "weights", [{"horse_id": H1, "values": {"mode": "Record weight", "kg": "485,5", "date": TODAY}}, {"horse_id": H2, "values": {"mode": "Record weight", "kg": 470, "date": TODAY}}])
        assert r.status_code == 200, r.text
        m = r.json()
        assert "485.5 kg" in m["text"]
        e = m["structured"]["entries"]
        assert [x["status"] for x in e] == ["saved", "saved"]
        ms = list(DB.measurements.find({"source.message_id": m["id"]}))
        assert len(ms) == 2 and {x["type"] for x in ms} == {"weight"}
        assert DB.charge_candidates.count_documents({"source.message_id": m["id"]}) == 0

    def test_weights_request_drops_kg(self, api):
        r = post(api, "weights", [{"horse_id": H1, "values": {"mode": "Request weights", "kg": 150, "date": TODAY}}])
        assert r.status_code == 200, r.text
        assert "kg" not in r.json()["structured"]["entries"][0]["values"]
        assert DB.measurements.count_documents({"source.message_id": r.json()["id"]}) == 0

    def test_other_med_instruction_no_charge(self, api):
        r = post(api, "other_medication", [{"horse_id": H1, "values": {"product": "TEST Bute", "status": "Instructed", "start": TODAY, "dose": "1 sachet", "frequency": "bid"}}])
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        ins = DB.treatment_instructions.find_one({"source.message_id": mid})
        assert ins and ins["product"] == "TEST Bute" and ins["start_date"] == TODAY
        assert DB.charge_candidates.count_documents({"source.message_id": mid}) == 0
        assert DB.tasks.count_documents({"source.message_id": mid}) == 0

    @pytest.mark.parametrize("t,vals,kind", [
        ("vet_board", {"procedure": "Bloods", "status": "Completed", "details": "TEST ok", "date": TODAY}, "reported_completed"),
        ("bandages", {"type": "Poultice", "location": "N/F", "status": "Instruction", "start": TODAY}, "instruction"),
        ("stomach_scope", {"mode": "Record result", "result": "Ulcers reported", "sq": "2", "gl": "1", "date": TODAY}, "observation"),
        ("clipping", {"status": "Postponed", "clip": "Hunter", "date": TODAY}, "update"),
        ("farrier", {"activity": "Lost shoe", "feet": "O/F", "status": "Observed", "date": TODAY}, "observation"),
    ])
    def test_struct_records(self, api, t, vals, kind):
        r = post(api, t, [{"horse_id": H1, "values": vals}, {"horse_id": H2, "values": vals}])
        assert r.status_code == 200, r.text
        m = r.json()
        assert len(m["structured"]["entries"]) == 2 and m["structured"]["entries"][0]["values"]["kind"] == kind
        assert DB.charge_candidates.count_documents({"source.message_id": m["id"]}) == 0
        assert DB.tasks.count_documents({"source.message_id": m["id"]}) == 0
        h = api(None).get(f"/api/horses/{H1}").json()
        assert any(s["message_id"] == m["id"] for s in h["structured"])
        # delete for everyone withdraws
        d = api(None).post(f"/api/messages/{m['id']}/delete", json={"scope": "everyone"})
        assert d.status_code == 200, d.text
        h = api(None).get(f"/api/horses/{H1}").json()
        assert not any(s["message_id"] == m["id"] for s in h["structured"])
