"""HRI race times for declarations (no network): the declarations list has no off-time, so each meeting's racecard
(InformationSearch/GetMeetingInformation) supplies it, matched by HRI's race id. Payload shapes copied from the live HRI response (2026-12-26)."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import hri_client  # noqa: E402
import hri_declarations as hd  # noqa: E402

DECL = [  # live shape: no time field at all
    {"HorseName": "AUDIT Coexist", "RaceCourseName": "Leopardstown", "DateMeeting": "2026-12-26T00:00:00", "RaceLetter": "C", "RaceDivision": 0,
     "EncRaceID": "o2GteqQV3gSgf7VB6K2_yw2", "EncRaceMeetingID": "B73chpQb9j6zs-FuigUR0w2", "RaceName": "Juvenile Hurdle"},
    {"HorseName": "AUDIT Coral Sunset", "RaceCourseName": "Leopardstown", "DateMeeting": "2026-12-26T00:00:00", "RaceLetter": "B", "RaceDivision": 0,
     "EncRaceID": "3jhTpn2z-GHEkfV80zKkhA2", "EncRaceMeetingID": "B73chpQb9j6zs-FuigUR0w2", "RaceName": "Maiden Hurdle"},
    {"HorseName": "AUDIT Cancelled Race", "RaceCourseName": "Leopardstown", "DateMeeting": "2026-12-26T00:00:00", "RaceLetter": "G", "RaceDivision": 0,
     "EncRaceID": "cancelled_race", "EncRaceMeetingID": "B73chpQb9j6zs-FuigUR0w2", "RaceName": "Bumper"},
    {"HorseName": "AUDIT Unread Card", "RaceCourseName": "Limerick", "DateMeeting": "2026-12-26T00:00:00", "RaceLetter": "E", "RaceDivision": 0,
     "EncRaceID": "x", "EncRaceMeetingID": "unreadable_meeting", "RaceName": "Steeplechase"},
]
CARD = {"RacesForMeetingList": [
    {"EncRaceID": "3jhTpn2z-GHEkfV80zKkhA2", "RaceLetter": "B", "RaceDivision": 0, "OffTimeScheduled": "12:35:00", "OffTimeString": "12:35 pm", "IsRaceCancelled": False},
    {"EncRaceID": "o2GteqQV3gSgf7VB6K2_yw2", "RaceLetter": "C", "RaceDivision": 0, "OffTimeScheduled": "13:10:00", "OffTimeString": "1:10 pm", "IsRaceCancelled": False},
    {"EncRaceID": "cancelled_race", "RaceLetter": "G", "RaceDivision": 0, "OffTimeScheduled": "15:30:00", "IsRaceCancelled": True}]}


def run(monkeypatch, card=CARD):
    async def fake(request, path, params, headers, label):
        assert path == hri_client.MEETING_PATH and params["isPast"] == "false"
        if params["encRaceMeetingID"] == "unreadable_meeting":
            raise hri_client.HRIError("HRI racecard request failed (HTTP 500)")
        return card
    monkeypatch.setattr(hri_client, "_get_json", fake)
    rows = [dict(r) for r in DECL]
    asyncio.run(hri_client._add_off_times(None, rows, {}))
    return {g["horse_name"]: g for g in hd.parse(rows)[0]}


def test_racecard_time_is_matched_by_race_id_and_stored(monkeypatch):
    g = run(monkeypatch)
    assert g["AUDIT Coexist"]["off_time"] == "13:10" and g["AUDIT Coral Sunset"]["off_time"] == "12:35"
    assert g["AUDIT Coexist"]["race"] == "C"  # the race letter, never turned into a time


def test_no_time_is_invented(monkeypatch):
    g = run(monkeypatch)
    assert g["AUDIT Cancelled Race"]["off_time"] is None  # cancelled race: TBC
    assert "off_time" not in g["AUDIT Unread Card"]  # racecard unreadable: a time already known is kept, none is guessed


def test_amended_time_replaces_the_old_one(monkeypatch):
    card = {"RacesForMeetingList": [dict(CARD["RacesForMeetingList"][1], OffTimeScheduled="13:25:00")]}
    assert run(monkeypatch, card)["AUDIT Coexist"]["off_time"] == "13:25"


def test_time_matched_by_letter_when_hri_gives_no_race_id(monkeypatch):
    card = {"RacesForMeetingList": [dict(CARD["RacesForMeetingList"][1], EncRaceID="different")]}
    assert run(monkeypatch, card)["AUDIT Coexist"]["off_time"] == "13:10"


def test_only_real_clock_times_are_kept():
    assert hd._hhmm("13:10:00") == "13:10" and hd._hhmm("9:05") == "09:05"
    assert hd._hhmm("C") is None and hd._hhmm("0001-01-01T00:00:00") is None and hd._hhmm("25:00") is None and hd._hhmm(None) is None
