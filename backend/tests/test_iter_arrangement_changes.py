# "Changes to arrangements" banner in Henry's Dailies (vet + horse services) — preview public API, TEST_ fictional horses only
import os, uuid
from datetime import date, timedelta
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL") or open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0]
BASE = BASE.rstrip("/")
S = requests.Session()
CREATED_HORSES = []


def call(method, path, **kw):
    return S.request(method, BASE + path, timeout=60, **kw)


def ok(r):
    assert r.status_code == 200, f"{r.status_code} {r.text[:400]}"
    return r.json()


def role(r):
    ok(call("POST", "/api/preview-role", json={"role": r}))


_TODAY = []


def today():
    if not _TODAY:
        _TODAY.append(ok(call("GET", "/api/meds/day"))["date"])
    return _TODAY[0]


def D(n):
    return (date.fromisoformat(today()) + timedelta(days=n)).isoformat()


def work_channel():
    chs = ok(call("GET", "/api/channels"))
    chs = chs.get("channels", chs) if isinstance(chs, dict) else chs
    return next(c["id"] for c in chs if c["name"] == "Work")


def new_horse():
    h = ok(call("POST", "/api/horses", json={"name": "TEST_ARR_" + uuid.uuid4().hex[:8], "barn_id": "A"}))
    CREATED_HORSES.append(h["id"])
    return h


def post(form, h, values, day):
    r = ok(call("POST", f"/api/channels/{work_channel()}/structured",
                json={"client_id": f"TEST_{uuid.uuid4()}", "type": form, "entries": [{"horse_id": h["id"], "values": {"date": day, **values}}]}))
    assert all(e["status"] == "saved" for e in r["structured"]["entries"]), r
    return r


def dailies(day):
    return ok(call("GET", f"/api/dailies2?date={day}"))


def rows_for(h, day):
    return [r for g in dailies(day)["groups"].values() for r in g if h["id"] in r["horse_ids"]]


def changes_for(h, day):
    return [(g, c) for g, cs in dailies(day)["changes"].items() for c in cs if h["name"] in c["horses"]]


def portal_rows(p, h, day):
    return [r for r in ok(call("GET", f"/api/portal/{p}?date={day}"))["rows"] if h["id"] in r["horse_ids"]]


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    role("trainer")
    today()
    yield
    role("trainer")
    from pymongo import MongoClient
    from dotenv import load_dotenv
    load_dotenv("/app/backend/.env")
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    for hid in CREATED_HORSES:
        for c in db.list_collection_names():
            db[c].delete_many({"horse_ids": hid})
            db[c].delete_many({"horse_id": hid})
        db.horses.delete_one({"id": hid})


PORTAL = {"vet_board": ("vet", "visiting_vet", "vet", {"procedure": "Bloods"}, "veterinary"),
          "farrier": ("farrier", "farrier", "farrier", {"activity": "Full set"}, "services"),
          "clipping": ("clipping", "clipper", "clipper", {"clip": "Trace"}, "services"),
          "chiropractor": ("chiropractor", "chiropractor", "chiropractor", {}, "services"),
          "physio": ("physio", "physio", "physio", {}, "services")}


# BUG REPRO: request dated yesterday, vet reschedules today to D+4
def test_bug_repro_yesterday_bloods_rescheduled_by_vet():
    role("trainer")
    h = new_horse()
    y, t, f = D(-1), D(0), D(4)
    post("vet_board", h, {"procedure": "Bloods"}, y)
    role("visiting_vet")
    py, pt = portal_rows("vet", h, y), portal_rows("vet", h, t)
    print("portal rows yesterday:", [(r.get("state"), r.get("date")) for r in py], "today:", [(r.get("state"), r.get("date")) for r in pt])
    pr, pday = (py, y) if py else (pt, t)
    assert pr, "vet portal must list the request"
    op = pr[0]["op_id"]
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "reschedule", "new_date": f, "reason": "TEST owner away"}))
    print("portal after: yesterday", [(r.get("state"), r.get("moved_to")) for r in portal_rows("vet", h, y)], "today", [(r.get("state"), r.get("moved_to")) for r in portal_rows("vet", h, t)], "D+4", [(r.get("state"), r.get("moved_from")) for r in portal_rows("vet", h, f)])
    # ticking the moved job in the vet portal returns 409
    tr = portal_rows("vet", h, t)
    print("vet portal TODAY rows after reschedule:", [(r.get("state"), r.get("moved_to"), r.get("title")) for r in tr])
    role("trainer")
    assert not rows_for(h, t), f"today must show no card for the horse: {rows_for(h, t)}"
    ch = changes_for(h, t)
    assert ch, "today's banner must list the change"
    g, c = ch[-1]
    assert g == "veterinary" or g == "vet", g
    assert c["action"] == "reschedule" and c["from_date"] == y and c["to_date"] == f and c["by_as"] == "vet" and c["reason"] == "TEST owner away"
    assert c["title"] and "blood" in c["title"].lower()
    yr = rows_for(h, y)
    print("yesterday rows:", [(r["state"], r.get("state_on_day"), r.get("moved_to")) for r in yr])
    assert changes_for(h, y), "yesterday's banner must list the change"
    nr = rows_for(h, f)
    assert len(nr) == 1 and nr[0]["moved_from"]["from_date"] == y and nr[0]["state"] in ("planned", "rescheduled")
    assert not changes_for(h, f) or all(c["to_date"] == f for _, c in changes_for(h, f))
    # D+2 between: nothing
    assert not rows_for(h, D(2)) and not changes_for(h, D(2))


def test_bug_repro_yesterday_no_card_on_past_day():
    """Expected per brief: yesterday's Dailies also shows the banner and NO card."""
    role("trainer")
    h = new_horse()
    post("vet_board", h, {"procedure": "Bloods"}, D(-1))
    role("visiting_vet")
    pr = portal_rows("vet", h, D(-1)) or portal_rows("vet", h, D(0))
    ok(call("POST", f"/api/portal/outcome/{pr[0]['op_id']}", json={"action": "reschedule", "new_date": D(4), "reason": "TEST past day"}))
    role("trainer")
    yr = rows_for(h, D(-1))
    assert not yr, f"past day still shows a card: {[(r['state'], r.get('state_on_day'), r.get('moved_to')) for r in yr]}"


@pytest.mark.parametrize("form", list(PORTAL))
def test_due_today_reschedule_then_cancel_by_supplier(form):
    p, prole, by_as, vals, section = PORTAL[form]
    role("trainer")
    h = new_horse()
    post(form, h, vals, D(0))
    assert rows_for(h, D(0)), "planned work shows today before any change"
    role(prole)
    pr = portal_rows(p, h, D(0))
    assert pr
    op = pr[0]["op_id"]
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "reschedule", "new_date": D(3), "reason": "TEST move"}))
    still = portal_rows(p, h, D(0))
    assert still, "supplier portal still shows the moved row on the original day"
    role("trainer")
    assert not rows_for(h, D(0))
    (g, c), = changes_for(h, D(0))
    exp_g = "veterinary" if section == "veterinary" else "services"
    print(form, "group", g)
    assert c["by_as"] == by_as and c["to_date"] == D(3)
    nr = rows_for(h, D(3))
    assert len(nr) == 1 and nr[0]["moved_from"]["from_date"] == D(0)
    # cancel on new date
    role(prole)
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "cancel", "reason": "TEST owner said no"}))
    role("trainer")
    assert not rows_for(h, D(3)), "cancelled work leaves the cards"
    cs = changes_for(h, D(0))
    assert any(c["action"] == "cancel" for _, c in cs), "today's banner also lists the cancel made today"
    # reopen by office: cancel disappears from banner
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "reopen", "reason": "TEST reopen"}))
    cs = changes_for(h, D(0))
    assert not any(c["action"] == "cancel" for _, c in cs), f"reopened cancel still in banner: {cs}"
    assert rows_for(h, D(3)), "reopened work shows again"


def test_office_reschedule_listed_without_by_vet():
    role("trainer")
    h = new_horse()
    post("farrier", h, {"activity": "Trim"}, D(0))
    op = rows_for(h, D(0))[0]["op_id"]
    ok(call("POST", f"/api/portal/outcome/{op}", json={"action": "reschedule", "new_date": D(1), "reason": "TEST office move"}))
    (g, c), = changes_for(h, D(0))
    assert c["by_as"] is None and c["by_name"]
    assert not rows_for(h, D(0))


# Vet portal after rescheduling a past-due request: must not show it as 'planned' today nor allow ticking it today
def test_vet_portal_today_after_rescheduling_past_due_request():
    role("trainer")
    h = new_horse()
    post("vet_board", h, {"procedure": "Bloods"}, D(-1))
    role("visiting_vet")
    pr = portal_rows("vet", h, D(-1))
    ok(call("POST", f"/api/portal/outcome/{pr[0]['op_id']}", json={"action": "reschedule", "new_date": D(4), "reason": "TEST portal check"}))
    tr = portal_rows("vet", h, D(0))
    print("vet portal TODAY:", [(r.get("state"), r.get("moved_to"), r.get("moved_from"), r.get("title")) for r in tr])
    bad = [r for r in tr if r.get("state") in ("planned", "rescheduled", "unconfirmed") and not r.get("moved_to")]
    if bad:
        r2 = call("POST", "/api/portal/vet/done", json={"date": D(0), "row_id": bad[0]["row_id"], "result": "TEST normal"})
        print("tick leftover row today:", r2.status_code, r2.text[:200])
        role("trainer")
        print("henry today rows after tick:", [(r["state"]) for r in rows_for(h, D(0))], "D+4:", [(r["state"], r.get("date")) for r in rows_for(h, D(4))])
        assert r2.status_code == 409, "vet could tick off the moved Bloods as done TODAY"
    assert not bad, "vet portal lists moved Bloods as planned work today"
