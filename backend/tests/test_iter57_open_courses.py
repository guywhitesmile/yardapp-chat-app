# Iteration 57: open-ended Antibiotics / Other Medication courses, undated clarify, horse sections (oats, bandages, trot-up, cancel/postpone)
# Needs /tmp/iter57.json from iter57_setup.py (TEST_ horses in a private TEST_ channel). Serial only (-n 0): it confirms doses and clarifies.
import json, os, uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
CFG = json.load(open("/tmp/iter57.json")) if os.path.exists("/tmp/iter57.json") else None
pytestmark = pytest.mark.skipif(not CFG, reason="run iter57_setup.py first")


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    x.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})
    yield x
    x.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})


def rows(s, day, hid):
    d = s.get(f"{BASE_URL}/api/meds/day", params={"date": day}).json()
    return [r for sec in d["sections"] for r in sec["rows"] if r["horse"]["id"] == hid], d


def ins_of(s, hid):
    h = s.get(f"{BASE_URL}/api/horses/{hid}").json()
    return h, [t for t in (h.get("treatments") or h.get("treatment_instructions") or []) if t.get("course")]


# Other Medication once daily, no last day: a due row today and tomorrow, open-ended, no total
def test_other_once_open_rows(s):
    hid = CFG["horses"]["TEST_Ongo Once"]
    for day in (CFG["today"], CFG["tomorrow"], "2027-02-10"):
        rs, _ = rows(s, day, hid)
        assert len(rs) == 1, (day, rs)
        r = rs[0]
        assert r["open_ended"] is True and r["total"] is None and r["last_date"] is None and r["type"] == "other"
    rs, _ = rows(s, CFG["today"], hid)
    assert rs[0]["phase"] == "starters" and rs[0]["can_confirm"] is True and rs[0]["day_no"] == 1


# confirm a dose on the open course, refuse a future day
def test_other_once_confirm(s):
    hid = CFG["horses"]["TEST_Ongo Once"]
    rs, _ = rows(s, CFG["today"], hid)
    ins = rs[0]["instruction_id"]
    r = s.post(f"{BASE_URL}/api/meds/confirm", json={"client_id": str(uuid.uuid4()), "instruction_id": ins, "date": CFG["today"]})
    assert r.status_code == 200, r.text
    r2 = s.post(f"{BASE_URL}/api/meds/confirm", json={"client_id": str(uuid.uuid4()), "instruction_id": ins, "date": CFG["tomorrow"]})
    assert r2.status_code == 422
    rs, _ = rows(s, CFG["today"], hid)
    assert rs[0]["state"] == "given" and rs[0]["given"] == 1


# the confirmation's horse history text must not say "of None" for an open course
def test_confirm_history_text(s):
    hid = CFG["horses"]["TEST_Ongo Once"]
    h = s.get(f"{BASE_URL}/api/horses/{hid}").json()
    txt = json.dumps(h)
    assert "of None" not in txt, "history line shows 'day 1 of None'"


# Antibiotics with no last date: Doxivet runs daily, open-ended
def test_antibiotic_open(s):
    hid = CFG["horses"]["TEST_Doxi Open"]
    for day in (CFG["today"], CFG["tomorrow"]):
        rs, _ = rows(s, day, hid)
        assert len(rs) == 1 and rs[0]["type"] == "doxivet" and rs[0]["open_ended"] is True and rs[0]["total"] is None


# Peptizole still needs a last date; dated Peptizole shows Day N / total
def test_peptizole_dated(s):
    assert CFG["pepti_nolast"][0] == 422
    rs, _ = rows(s, CFG["today"], CFG["horses"]["TEST_Pepti Dated"])
    assert len(rs) == 1 and rs[0]["total"] == 3 and rs[0]["day_no"] == 2 and rs[0]["open_ended"] is False


# Unclear frequency, no last day: Needs clarification card on today and tomorrow
def test_unclear_open_clarify_card(s):
    hid = CFG["horses"]["TEST_Ongo Unclear"]
    for day in (CFG["today"], CFG["tomorrow"]):
        d = s.get(f"{BASE_URL}/api/meds/day", params={"date": day}).json()
        c = [x for x in d["clarify"] if x["horse"]["id"] == hid]
        assert len(c) == 1 and c[0]["last_date"] is None and c[0]["frequency"] == "as needed" and c[0]["can_clarify"]


# visiting vet / yard staff cannot clarify (403); vet portal still sees the card
@pytest.mark.parametrize("role", ["yard_staff", "visiting_vet"])
def test_clarify_forbidden(s, role):
    hid = CFG["horses"]["TEST_Ongo Unclear"]
    d = s.get(f"{BASE_URL}/api/meds/day", params={"date": CFG["today"]}).json()
    ins = [x for x in d["clarify"] if x["horse"]["id"] == hid][0]["instruction_id"]
    s.post(f"{BASE_URL}/api/preview-role", json={"role": role})
    try:
        r = s.post(f"{BASE_URL}/api/meds/courses/{ins}/clarify", json={"frequency": "Twice daily"})
        assert r.status_code == 403
    finally:
        s.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})


# clarify Twice daily: schedules open-ended, 2 doses, no last day required
def test_clarify_twice_open(s):
    hid = CFG["horses"]["TEST_Ongo Unclear"]
    d = s.get(f"{BASE_URL}/api/meds/day", params={"date": CFG["today"]}).json()
    c = [x for x in d["clarify"] if x["horse"]["id"] == hid]
    if c:
        assert s.post(f"{BASE_URL}/api/meds/courses/{c[0]['instruction_id']}/clarify", json={"frequency": "as needed"}).status_code == 422
        r = s.post(f"{BASE_URL}/api/meds/courses/{c[0]['instruction_id']}/clarify", json={"frequency": "Twice daily"})
        assert r.status_code == 200 and r.json()["doses_per_day"] == 2
    rs, d = rows(s, CFG["today"], hid)
    assert not [x for x in d["clarify"] if x["horse"]["id"] == hid]
    assert len(rs) == 2 and all(r["open_ended"] and r["total"] is None and r["day_no"] == 2 for r in rs)


# horse course log: open-ended, clarified history entry
def test_course_log_open_clarified(s):
    h, cs = ins_of(s, CFG["horses"]["TEST_Ongo Unclear"])
    assert cs, list(h.keys())
    log = cs[0]["course_log"]
    assert log["open_ended"] is True and log["total"] is None
    acts = [x["action"] for x in log["history"]]
    assert "clarified" in acts and "cancelled" not in acts
    cl = [x for x in log["history"] if x["action"] == "clarified"][0]
    assert cl["from"]["frequency"] == "as needed"


# manager adds a last day via amend: course ends on that day
def test_amend_add_last_day(s):
    hid = CFG["horses"]["TEST_Ongo Once"]
    rs, _ = rows(s, CFG["today"], hid)
    ins = rs[0]["instruction_id"]
    r = s.post(f"{BASE_URL}/api/meds/courses/{ins}/amend", json={"start_date": CFG["today"], "last_date": CFG["tomorrow"], "reason": "TEST_ vet set end"})
    assert r.status_code == 200, r.text
    rs, _ = rows(s, CFG["tomorrow"], hid)
    assert len(rs) == 1 and rs[0]["phase"] == "finishers" and rs[0]["total"] == 2 and rs[0]["open_ended"] is False
    rs, _ = rows(s, "2026-12-27", hid)
    assert rs == []


# Peptizole amend without last day still refused
def test_peptizole_amend_needs_last(s):
    rs, _ = rows(s, CFG["today"], CFG["horses"]["TEST_Pepti Dated"])
    r = s.post(f"{BASE_URL}/api/meds/courses/{rs[0]['instruction_id']}/amend", json={"start_date": rs[0]["start_date"], "last_date": None})
    assert r.status_code == 422


# structured entries (bandages / trot-up / oats) are in the horse record with a section
def test_sections_annotated(s):
    h = s.get(f"{BASE_URL}/api/horses/{CFG['horses']['TEST_Bandy57']}").json()
    st = json.dumps(h)
    assert '"section": "health"' in st
    se = [e for e in (h.get("structured") or {}).get("structured_entries", []) if isinstance(e, dict)] if isinstance(h.get("structured"), dict) else []
    types = {e.get("structured_type") or e.get("type") for e in se if e.get("section") == "health"}
    assert {"bandages", "trot_up"} <= types, types


# cancelled / postponed work: operation outcomes carry action, reason and who
def test_cancel_postpone_outcomes(s):
    h = s.get(f"{BASE_URL}/api/horses/{CFG['horses']['TEST_Farry57']}").json()
    st = json.dumps(h)
    assert "TEST_ farrier off sick" in st and "TEST_ too wet next week" in st
    assert '"postpone"' in st and '"cancel"' in st
