"""HRI declarations refresh, in-process on the fictional audit database with HRI replaced by recorded live-shaped rows:
reserves keep their horse identity, a reserve becoming a runner updates the same declaration, and a time is never carried
from one race to another."""
import uuid

from test_audit_findings import LOOP
from test_journeys import DB, call

import hri_declarations as hd  # noqa: E402  (backend path set by test_audit_findings)

DAY = "2031-03-17"


def horse(label):
    r = call("demo_admin_demo", "POST", "/api/horses", json={"name": f"{label} {uuid.uuid4().hex[:5]}", "barn_id": "A"})
    assert r.status_code < 300, r.text
    return r.json()


def refresh(monkeypatch, rows):
    async def fetch(creds):
        return [dict(r) for r in rows]

    class Sync:
        async def _load_credentials(self):
            return {"username": "audit", "password": "audit"}
    monkeypatch.setattr(hd, "fetch_declarations", fetch)
    monkeypatch.setattr(hd, "hri_routes_sync", lambda: Sync())
    monkeypatch.setattr(hd, "today_local", lambda: "2031-03-18")  # the withdrawn sweep never touches other tests' declarations
    return LOOP.run_until_complete(hd.refresh("manual"))


def row(name, rid, t, **kw):
    return {"HorseName": name, "RaceCourseName": "Leopardstown", "DateMeeting": DAY + "T00:00:00", "RaceLetter": "F", "RaceDivision": 0,
            "EncRaceID": rid, "EncRaceMeetingID": "m1", "RaceName": "Steeplechase", "IsReserve": False, "ReserveNumber": None,
            "_race_time": {"status": "verified", "raw": t, "source": "racecard", "reason": None} if t else {"status": "unresolved", "raw": None, "reason": "official race id not on the racecard"}, **kw}


def doc(name):
    return DB.hri_declarations.find_one({"date": DAY, "racecourse": "Leopardstown", "horse_name": name}, {"_id": 0})


def test_reserve_matches_the_register_horse_and_becomes_a_runner(monkeypatch):
    h = horse("AUDIT Raglan Reserve")
    st = refresh(monkeypatch, [row(f"{h['name']}  | R2", "race-f", "15:10:00", IsReserve=True, ReserveNumber=2)])
    d = doc(h["name"])
    assert d["horse_id"] == h["id"] and d["reserve"] == 2 and d["off_time"] == "15:10" and h["name"] not in st["unmatched"]
    refresh(monkeypatch, [row(h["name"], "race-f", "15:10:00")])  # declared runner now
    assert DB.hri_declarations.count_documents({"date": DAY, "horse_id": h["id"], "active": True}) == 1
    d = doc(h["name"])
    assert d["reserve"] is None and d["horse_id"] == h["id"]
    assert DB.horses.count_documents({"name": h["name"]}) == 1  # no duplicate horse


def test_time_kept_for_same_race_never_carried_to_another(monkeypatch):
    h = horse("AUDIT Carry Check")
    refresh(monkeypatch, [row(h["name"], "race-1", "13:10:00")])
    refresh(monkeypatch, [row(h["name"], "race-1", None)])  # same race, lookup failed this time: the verified time stays
    assert doc(h["name"])["off_time"] == "13:10"
    refresh(monkeypatch, [row(h["name"], "race-2", None)])  # moved to another race, time not established: no old time
    assert doc(h["name"])["off_time"] is None
    refresh(monkeypatch, [row(h["name"], "race-2", "14:55:00")])
    assert doc(h["name"])["off_time"] == "14:55"


def test_status_reports_coverage_and_reasons(monkeypatch):
    h1, h2 = horse("AUDIT Cov One"), horse("AUDIT Cov Two")
    st = refresh(monkeypatch, [row(h1["name"], "race-a", "12:35:00"), row(h2["name"], "race-b", None)])
    assert st["race_times"]["verified"] == 1 and st["race_times"]["unresolved"] == 1
    assert any(h2["name"] in x and "racecard" in x for x in st["race_time_issues"])
