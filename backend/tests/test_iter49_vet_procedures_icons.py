# Iteration 49: new Vet Board procedures (types endpoint, validation), X-ray 'xray_of' text field, results-required rules in the
# Vet portal (Xray back / Xray + treat back / Scope need a result; Cartrophen does not), and the new app icon files.
# Runs against the <DB>_autotest copy (conftest X-Yard-Env header) with preview auto-login; cleans by id via conftest track().
import uuid
from datetime import date
import pytest
import requests
from conftest import BASE_URL, HID, track

WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
TODAY = date.today().isoformat()
NEW = ["Xray back", "Treat back", "Xray + treat back", "Scope", "Heamo - 1 Litre", "Heamo + Duphalyte", "Duphalyte - 500ml",
       "Duphalyte - 1 Litre", "Duphalyte 1 Litre + Heamo", "Cartrophen"]
OLD = ["Stomach scope", "Bloods", "X-ray", "Vaccination", "Antibiotics", "Injection", "Sedation", "Duphalyte", "Tracheal wash", "Other"]


def _track(mid):
    track("messages", mid)
    track("structured_entries", mid, field="message_id")
    for c in ("measurements", "observations", "treatment_instructions", "charge_candidates", "events", "write_journal", "plans", "operations"):
        track(c, mid, field="source.message_id")
    track("message_identity", mid, field="message_id")


def post(api, entries):
    r = api(None).post(f"/api/channels/{WORK}/structured", json={"client_id": "TEST_i49" + uuid.uuid4().hex, "type": "vet_board", "entries": entries})
    if r.status_code == 200 and r.json().get("id"):
        _track(r.json()["id"])
    return r


def role(api, r):
    x = api(None).post("/api/preview-role", json={"role": r})
    assert x.status_code == 200, x.text


@pytest.fixture(scope="module", autouse=True)
def back_to_trainer(api):
    yield
    api(None).post("/api/preview-role", json={"role": "trainer"})


class TestVetBoardOptions:
    def test_types_have_new_and_old_procedures(self, api):
        f = api(None).get("/api/structured/types").json()["forms"]["vet_board"]["fields"]
        proc = next(x for x in f if x["k"] == "procedure")["options"]
        for o in NEW + OLD:
            assert o in proc, o
        xo = next(x for x in f if x["k"] == "xray_of")
        assert xo["placeholder"] == "What do you want to xray?" and xo["show"] == {"procedure": ["X-ray"]} and xo.get("main") is True

    @pytest.mark.parametrize("p", NEW)
    def test_each_new_procedure_accepted(self, api, p):
        r = post(api, [{"horse_id": HID["Helvick Dancer"], "values": {"procedure": p, "status": "Requested", "date": TODAY}}])
        assert r.status_code == 200, r.text
        assert r.json()["structured"]["entries"][0]["values"]["procedure"] == p
        assert p in r.json()["text"]

    def test_xray_of_kept_for_xray_dropped_otherwise(self, api):
        r = post(api, [{"horse_id": HID["Clonea Whisper"], "values": {"procedure": "X-ray", "xray_of": "TEST near fore fetlock", "status": "Requested", "date": TODAY}}])
        assert r.status_code == 200, r.text
        assert r.json()["structured"]["entries"][0]["values"].get("xray_of") == "TEST near fore fetlock"
        assert "TEST near fore fetlock" in r.json()["text"]
        r2 = post(api, [{"horse_id": HID["Clonea Whisper"], "values": {"procedure": "Bloods", "xray_of": "TEST hidden", "status": "Requested", "date": TODAY}}])
        assert r2.status_code == 200 and "xray_of" not in r2.json()["structured"]["entries"][0]["values"]

    def test_bogus_procedure_rejected(self, api):
        assert post(api, [{"horse_id": HID["Helvick Dancer"], "values": {"procedure": "Xray Back!", "status": "Requested", "date": TODAY}}]).status_code == 422


class TestVetPortalResults:
    @pytest.mark.parametrize("p,needs", [("Xray back", True), ("Xray + treat back", True), ("Scope", True), ("Cartrophen", False), ("Heamo + Duphalyte", False)])
    def test_result_rule(self, api, p, needs):
        h = HID["Portlaw Breeze"] if needs else HID["Ardmore Flyer"]
        r = post(api, [{"horse_id": h, "values": {"procedure": p, "status": "Requested", "date": TODAY}}])
        assert r.status_code == 200, r.text
        role(api, "visiting_vet")
        try:
            v = api(None).get("/api/portal/vet", params={"date": TODAY})
            assert v.status_code == 200, v.text
            row = next((x for x in v.json()["rows"] if h in x["horse_ids"] and x["procedure"] == p and not x["done"]), None)
            assert row, f"{p} not in vet portal: {[ (x['procedure'], x['horse_ids']) for x in v.json()['rows']]}"
            assert row["result_required"] is needs
            nr = api(None).post("/api/portal/vet/done", json={"date": TODAY, "row_id": row["row_id"]})
            if needs:
                assert nr.status_code == 422 and "result is required" in nr.text
                ok = api(None).post("/api/portal/vet/done", json={"date": TODAY, "row_id": row["row_id"], "result": "TEST result ok"})
                assert ok.status_code == 200, ok.text
            else:
                assert nr.status_code == 200, nr.text
            v2 = api(None).get("/api/portal/vet", params={"date": TODAY}).json()
            assert next(x for x in v2["rows"] if x["row_id"] == row["row_id"])["done"]
            # untick so nothing lingers as done in the test copy
            api(None).post("/api/portal/vet/done", json={"date": TODAY, "row_id": row["row_id"], "done": False})
        finally:
            role(api, "trainer")


class TestIcons:
    @pytest.mark.parametrize("path,size", [("/icon-512.png", 512), ("/icon-192.png", 192), ("/apple-touch-icon.png", 180)])
    def test_icon(self, path, size):
        r = requests.get(BASE_URL + path, timeout=30)
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = int.from_bytes(r.content[16:20], "big"), int.from_bytes(r.content[20:24], "big")
        assert (w, h) == (size, size)

    def test_index_links(self):
        html = requests.get(BASE_URL + "/", timeout=30).text
        assert "apple-touch-icon.png" in html and "icon-192.png" in html and "manifest.json" in html
