"""Regression tests for defects found in iteration_1 (expected to FAIL until fixed by main agent)."""
from datetime import date, timedelta
from flags import requires_tasks
from conftest import track

import os as _os
from pymongo import MongoClient as _MC
from dotenv import load_dotenv as _ld
_ld("/app/backend/.env")
MM = _MC(_os.environ["MONGO_URL"])[_os.environ["DB_NAME"]].horses.find_one({"aliases": "Helvick Dancer"})["id"]


class TestInputValidation:
    # POST /api/trips spreads raw body into base_doc -> 'status' key causes TypeError 500
    def test_trip_with_status_field_not_500(self, api):
        r = api("racing").post("/api/trips", json={"name": "TEST_ edge", "status": "returned", "horse_ids": []})
        if r.status_code == 200:
            track("trips", r.json().get("id"))
        assert r.status_code in (200, 400, 422)

    # POST /api/racing/entries with empty body -> KeyError 500
    def test_entry_missing_fields_422(self, api):
        assert api("racing").post("/api/racing/entries", json={}).status_code in (400, 422)

    # invalid times_local accepted at create; activation 500s AFTER status flipped to active
    def test_invalid_times_local_rejected(self, api):
        d = (date.today() + timedelta(days=3)).isoformat()
        r = api("vet").post("/api/treatments", json={"horse_id": MM, "product": "TEST_BadTime", "dose": "1", "unit": "g", "route": "oral",
                                                     "frequency": "daily", "times_local": ["8am"], "start_date": d, "prescriber": "TEST_"})
        if r.status_code in (400, 422):
            return
        a = api("vet").post(f"/api/treatments/{r.json()['id']}/activate", json={})
        assert a.status_code in (400, 422)
        st = [i["status"] for i in api("vet").get("/api/treatments").json() if i["id"] == r.json()["id"]]
        assert st == ["draft"], "instruction must not be left active with zero occurrences"


class TestMedicationSafety:
    # yard staff can cancel an administration task; occurrence stays 'due' (inconsistent, bypasses dose recording)
    @requires_tasks
    def test_staff_cannot_cancel_administration_task(self, api):
        d = (date.today() + timedelta(days=3)).isoformat()
        i = api("vet").post("/api/treatments", json={"horse_id": MM, "product": "TEST_Safety2", "dose": "1", "unit": "g", "route": "oral",
                                                     "frequency": "once", "times_local": ["09:00"], "start_date": d, "end_date": d, "prescriber": "TEST_"}).json()
        assert api("vet").post(f"/api/treatments/{i['id']}/activate", json={}).status_code == 200
        occ = [o for o in api("vet").get(f"/api/administrations?horse_id={MM}").json() if o.get("instruction_id") == i["id"]][0]
        r = api("staff_a").post(f"/api/tasks/{occ['task_id']}/transition", json={"action": "cancel", "reason": "TEST_"})
        api("vet").post(f"/api/treatments/{i['id']}/stop", json={"reason": "TEST_ cleanup"})
        assert r.status_code in (403, 409)
