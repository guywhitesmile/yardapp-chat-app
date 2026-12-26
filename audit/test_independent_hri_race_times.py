from test_t66_hri_race_times import run, CARD, DECL

def test_independent_conflicting_official_id_never_guesses_by_letter(monkeypatch):
    card={"RacesForMeetingList":[dict(CARD["RacesForMeetingList"][1],EncRaceID="different-official-race",OffTimeScheduled="16:20:00")]}
    g=run(monkeypatch,card)
    assert not g["AUDIT Coexist"].get("off_time"), "Known official race ID mismatch was silently matched by letter"

def test_independent_missing_id_ambiguous_letter_never_guesses(monkeypatch):
    monkeypatch.setitem(DECL[0],"EncRaceID",None)
    card={"RacesForMeetingList":[dict(CARD["RacesForMeetingList"][1],EncRaceID="a",OffTimeScheduled="13:10:00"),dict(CARD["RacesForMeetingList"][1],EncRaceID="b",OffTimeScheduled="16:20:00")]}
    g=run(monkeypatch,card)
    assert not g["AUDIT Coexist"].get("off_time"), "Ambiguous race letter and division returned an arbitrary time"

def test_independent_unexpected_racecard_shape_does_not_break_declarations(monkeypatch):
    g=run(monkeypatch,["unexpected response shape"])
    assert "off_time" not in g["AUDIT Coexist"], "Unreadable card must not erase known time"
