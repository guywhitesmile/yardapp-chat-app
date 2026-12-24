# Iteration 58: open-ended confirm history text, clarify-after-start (no earlier overdue days), multi-dose course log keys,
# Recent activity data, dated Peptizole regression. Needs /tmp/iter58.json from iter58_setup.py. Serial only: it clarifies and confirms.
import json, os, uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
CFG = json.load(open("/tmp/iter58.json")) if os.path.exists("/tmp/iter58.json") else None
pytestmark = pytest.mark.skipif(not CFG, reason="run iter58_setup.py first")


@pytest.fixture(scope="module")
def s():
    x = requests.Session()
    x.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})
    yield x
    x.post(f"{BASE_URL}/api/preview-role", json={"role": "trainer"})


def rows(s, day, hid):
    d = s.get(f"{BASE_URL}/api/meds/day", params={"date": day}).json()
    return [r for sec in d["sections"] for r in sec["rows"] if r["horse"]["id"] == hid], d


def course(s, hid):
    h = s.get(f"{BASE_URL}/api/horses/{hid}").json()
    return h, [t for t in h.get("treatments") or [] if t.get("course")]


# open-ended confirm -> timeline '(day 1, ongoing)', never 'of None'
def test_open_confirm_history_text(s):
    hid = CFG["horses"]["TEST_Once58"]
    rs, _ = rows(s, CFG["today"], hid)
    assert len(rs) == 1 and rs[0]["open_ended"]
    r = s.post(f"{BASE_URL}/api/meds/confirm", json={"client_id": str(uuid.uuid4()), "instruction_id": rs[0]["instruction_id"], "date": CFG["today"]})
    assert r.status_code == 200, r.text
    h = s.get(f"{BASE_URL}/api/horses/{hid}").json()
    txt = json.dumps(h)
    assert "of None" not in txt
    assert "(day 1, ongoing)" in txt, [e for e in h.get("timeline") or []][:3]


# clarified today, started 2 days ago: no rows / overdue before today; earlier confirm refused; today has 2 doses
def test_clarify_after_start(s):
    hid = CFG["horses"]["TEST_Clar58"]
    d = s.get(f"{BASE_URL}/api/meds/day", params={"date": CFG["today"]}).json()
    c = [x for x in d["clarify"] if x["horse"]["id"] == hid]
    assert c, "clarify card missing"
    ins = c[0]["instruction_id"]
    r = s.post(f"{BASE_URL}/api/meds/courses/{ins}/clarify", json={"frequency": "Twice daily"})
    assert r.status_code == 200 and r.json()["doses_per_day"] == 2
    for day in (CFG["d2"], CFG["yest"]):
        rs, dd = rows(s, day, hid)
        assert rs == [], (day, rs)
        assert not [x for x in dd.get("clarify", []) if x["horse"]["id"] == hid]
        rc = s.post(f"{BASE_URL}/api/meds/confirm", json={"client_id": str(uuid.uuid4()), "instruction_id": ins, "date": day})
        assert rc.status_code in (409, 422), rc.text
    rs, _ = rows(s, CFG["today"], hid)
    assert len(rs) == 2 and all(r["state"] != "overdue" for r in rs) and all(r["can_confirm"] for r in rs)
    assert all(r["open_ended"] and r["total"] is None for r in rs)


# horse course log for the clarified course: no earlier days listed as not confirmed
def test_clarified_course_log(s):
    h, cs = course(s, CFG["horses"]["TEST_Clar58"])
    log = cs[0]["course_log"]
    early = [x for x in log["days"] if x.get("date", "9") < CFG["today"]]
    assert early == [], early
    assert "Administration not confirmed" not in json.dumps(log)


# multi-dose log: confirm dose 1 and 2 today -> 2 day entries with distinct dose numbers
def test_multidose_log(s):
    hid = CFG["horses"]["TEST_Clar58"]
    rs, _ = rows(s, CFG["today"], hid)
    for r in rs:
        rr = s.post(f"{BASE_URL}/api/meds/confirm", json={"client_id": str(uuid.uuid4()), "instruction_id": r["instruction_id"], "date": CFG["today"], "dose": r.get("dose") or 1})
        assert rr.status_code == 200, rr.text
    h, cs = course(s, hid)
    log = cs[0]["course_log"]
    td = [x for x in log["days"] if x.get("date") == CFG["today"]]
    print(td)
    assert len(td) == 2 and log["given"] == 2
    keys = {(x.get("date"), x.get("dose")) for x in td}
    assert len(keys) == 2
    txt = json.dumps(h)
    assert "(dose 1 of 2)" in txt and "(dose 2 of 2)" in txt and "of None" not in txt


# unclear course: course_log status frequency_unclear, no days
def test_unclear_log(s):
    h, cs = course(s, CFG["horses"]["TEST_Unclr58"])
    log = cs[0]["course_log"]
    assert log["status"] == "frequency_unclear" and log["days"] == [] and log["given"] == 0


# antibiotic with no last date is open-ended daily
def test_abx_open(s):
    for day in (CFG["today"], CFG["tomorrow"]):
        rs, _ = rows(s, day, CFG["horses"]["TEST_Abx58"])
        assert len(rs) == 1 and rs[0]["open_ended"] and rs[0]["total"] is None


# regression: dated Peptizole Day N/M
def test_pepti_dated(s):
    rs, _ = rows(s, CFG["today"], CFG["horses"]["TEST_Pepti58"])
    assert len(rs) == 1 and rs[0]["day_no"] == 2 and rs[0]["total"] == 3 and rs[0]["open_ended"] is False


# bandages / trot-up are in the horse record (chat-only entries for Recent activity)
def test_bandy_entries(s):
    h = s.get(f"{BASE_URL}/api/horses/{CFG['horses']['TEST_Bandy58']}").json()
    st = h.get("structured")
    se = st if isinstance(st, list) else (st or {}).get("structured_entries", [])
    types = {e.get("structured_type") or e.get("type") for e in se if isinstance(e, dict)}
    assert {"bandages", "trot_up"} <= types, types
