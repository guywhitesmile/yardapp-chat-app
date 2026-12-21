import os, re, subprocess, uuid, pytest, requests
from datetime import datetime, timezone
from dotenv import dotenv_values
from pymongo import MongoClient

FE = dotenv_values("/app/frontend/.env")
BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or FE["REACT_APP_BACKEND_URL"]).rstrip("/")
BE = dotenv_values("/app/backend/.env")
for _k in ("MONGO_URL", "DB_NAME", "CLERK_PUBLISHABLE_KEY"):
    os.environ.setdefault(_k, BE.get(_k) or "")
import sys as _sys  # noqa: E402
_sys.path.insert(0, "/app/backend")
from safety import unsafe_reasons  # noqa: E402
if unsafe_reasons():
    raise SystemExit("REFUSED: tests only run against the local preview database: " + "; ".join(unsafe_reasons()))
_TOK = {}
# Automated tests run in their OWN database (<DB_NAME>_autotest), selected per request with the X-Yard-Env header; the
# demonstration database (DB_NAME) is only ever read once per session to copy a fresh starting state.
MAIN_DB = MongoClient(BE["MONGO_URL"])[BE["DB_NAME"]]
TEST_DB_NAME = BE["DB_NAME"] + "_autotest"
DB = MongoClient(BE["MONGO_URL"])[TEST_DB_NAME]
assert DB.name.endswith("_autotest") and DB.name != MAIN_DB.name
os.environ["DB_NAME"] = TEST_DB_NAME  # test modules that open their own client also land in the test database
SKIP_COPY = {"ai_usage", "audit", "processing_jobs", "write_journal", "outbox", "jobs", "task_transitions"}
_orig_request = requests.Session.request


def _env_request(self, method, url, *a, **kw):
    if str(url).startswith(BASE_URL):
        kw["headers"] = {"X-Yard-Env": "autotest", **(kw.get("headers") or {})}
    return _orig_request(self, method, url, *a, **kw)


requests.Session.request = _env_request


def _fresh_test_db():
    """Empty every collection in the test database (indexes and validators kept) and copy the demonstration data in."""
    for c in DB.list_collection_names():
        DB[c].delete_many({})
    for c in MAIN_DB.list_collection_names():
        if c not in SKIP_COPY:
            docs = list(MAIN_DB[c].find({}))
            if docs:
                DB[c].insert_many(docs, bypass_document_validation=True)

# ---------- Self-contained TEST_ fixture data (replaces the removed demo seed; never runs seed.py) ----------
# The suites refer to horses by these stand-in aliases (deliberately NOT names from the replayed chats, so
# tests never write to the customer's replay horses). Each TEST_ horse has a fixed id so xdist workers agree.
TEST_HORSES = {  # alias -> (fixed id, barn)
    "Helvick Dancer": ("TEST_horse_helvick_dancer", "A"),   # was Minella Machine
    "Clonea Whisper": ("TEST_horse_clonea_whisper", "B"),   # was Minella Mist
    "Portlaw Breeze": ("TEST_horse_portlaw_breeze", "C"),   # was Knockeen Lantern
    "Ardmore Flyer": ("TEST_horse_ardmore_flyer", "D"),     # was Copper Tide
    "Kilmeadan Quest": ("TEST_horse_kilmeadan_quest", "A"),  # invoice matching only (was Suir Whisper)
}
TEST_ACCOUNTS = [("TEST_acct_syndicate", "TEST_Fictional Racing Syndicate"), ("TEST_acct_partner_a", "TEST_Partner A (demo)"),
                 ("TEST_acct_partner_b", "TEST_Partner B (demo)")]
SPLIT_HORSE = "Portlaw Breeze"  # 50/50 split ownership (was Knockeen Lantern)
HID = {a: v[0] for a, v in TEST_HORSES.items()}
TEST_BARNS = [("A", "TEST_Top Yard"), ("B", "TEST_Bottom Yard"), ("C", "TEST_New Barn"), ("D", "TEST_Paddock Barn")]
# demo Clerk users from seed.py STAFF (user ids from config.demo_accounts, as used by scripts/demo_token.py)
TEST_USERS = {"trainer": ("TEST_Henry (demo trainer)", "trainer", ["A", "B", "C", "D"]), "accounts": ("TEST_Heather (demo accounts)", "accounts", []),
              "barn_a": ("TEST_Siobhan (demo barn mgr)", "barn_manager", ["A", "B"]), "staff_a": ("TEST_Aoife (demo staff)", "yard_staff", ["A"]),
              "racing": ("TEST_Sean (demo racing)", "racing_office", []), "vet": ("TEST_Orla (demo vet)", "vet", []),
              "hs": ("TEST_Declan (demo H&S)", "hs_manager", []), "admin_demo": ("TEST_Demo Admin", "admin", [])}
RESTRICTED = {"trainer", "barn_a", "hs", "admin_demo"}
TEST_RULES = [("CLIP", "TEST_ Full clip (synthetic rate)", "clipping", "45.00", True, "per_service"),
              ("CHIRO", "TEST_ Chiropractor session (synthetic rate)", "chiropractor", "60.00", True, "per_service"),
              ("MED-ADMIN", "TEST_ Medication administration fee (not signed off)", "administration", None, False, "per_administration")]
FIX = "test_fixture"


CREATED = {}  # collection -> [ids] created by tests in THIS process; deleted by id at session end (any field via (field, value))


def track(coll, *ids, field="id"):
    CREATED.setdefault((coll, field), []).extend(i for i in ids if i)


def _cleanup_created():
    for (coll, field), ids in CREATED.items():
        if ids:
            DB[coll].delete_many({field: {"$in": ids}})
    CREATED.clear()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _setup_fixtures():
    ids = (DB.config.find_one({"key": "demo_accounts"}) or {}).get("value") or {}
    t0 = _now()
    for bid, name in TEST_BARNS:
        if not DB.barns.find_one({"id": bid}):
            DB.barns.insert_one({"id": bid, "name": name, "manager_id": ids.get("barn_a"), FIX: True})
    for key, (name, role, barns) in TEST_USERS.items():
        u = ids.get(key)
        if not u:
            continue
        cur = DB.users.find_one({"user_id": u}) or {}
        if cur and not cur.get(FIX) and cur.get("role") not in (None, "", "pending"):
            continue  # a real (non-fixture) user doc: never touch
        DB.users.update_one({"user_id": u}, {"$set": {"user_id": u, "id": u, "name": name, "role": role, "barn_ids": barns, "active": True, FIX: True,
                                                     "email": f"{key.replace('_', '')}+clerk_test@example.com", "incident_access": role == "hs_manager",
                                                     "created_at": cur.get("created_at") or t0, "yard_id": "knockeen"}}, upsert=True)
        for ch in DB.channels.find({"type": "group"}, {"id": 1, "restricted": 1}):
            if ch.get("restricted") and key not in RESTRICTED:
                continue
            DB.memberships.update_one({"channel_id": ch["id"], "user_id": u},
                                      {"$setOnInsert": {"id": "TEST_" + uuid.uuid4().hex, "channel_id": ch["id"], "user_id": u, "pinned": False,
                                                        "archived": False, "favorite": False, "last_read_at": None, FIX: True}}, upsert=True)
    for alias, (hid, barn) in TEST_HORSES.items():
        DB.horses.update_one({"id": hid}, {"$setOnInsert": {"id": hid, "yard_id": "knockeen", "name": f"TEST_{alias}", "stable_name": "", "aliases": [alias],
                                                            "external_yardman_id": "", "external_id_verified": False, "sex": "gelding", "date_of_birth": "2020-01-01",
                                                            "status": "active", "barn_id": barn, "location": {"type": "yard", "label": "Knockeen (home)"},
                                                            "monitoring": [], "created_at": t0, "updated_at": t0, "version": 1, FIX: True}}, upsert=True)
    for aid, name in TEST_ACCOUNTS:
        DB.accounts.update_one({"id": aid}, {"$setOnInsert": {"id": aid, "name": name, "external_ref": aid, FIX: True}}, upsert=True)
    for alias, hid in HID.items():
        owners = [("TEST_acct_partner_a", "0.5"), ("TEST_acct_partner_b", "0.5")] if alias == SPLIT_HORSE else [("TEST_acct_syndicate", "1")]
        for aid, share in owners:
            DB.horse_owners.update_one({"id": f"TEST_own_{hid}_{aid}"}, {"$setOnInsert": {"id": f"TEST_own_{hid}_{aid}", "horse_id": hid, "account_id": aid,
                                                                                          "share": share, "from": "2020-01-01", "to": None, FIX: True}}, upsert=True)
    for code, name, st, price, ok, basis in TEST_RULES:
        DB.charge_rules.update_one({"id": f"TEST_rule_{code}"}, {"$setOnInsert": {
            "id": f"TEST_rule_{code}", "code": code, "name": name, "service_type": st, "unit": "each", "unit_price": price, "vat_rate": "0.23",
            "tax_treatment": "standard", "basis": basis, "effective_from": "2026-01-01", "effective_to": None, "account_ids": [],
            "external_code": f"YMSVC-{code}", "office_signed_off": ok, "status": "active", "version": 1, "created_at": t0, "synthetic": True, FIX: True}}, upsert=True)


def _teardown_fixtures():
    ids = (DB.config.find_one({"key": "demo_accounts"}) or {}).get("value") or {}
    hids = list(HID.values())
    on_h = {"$or": [{"horse_id": {"$in": hids}}, {"horse_ids": {"$in": hids}}]}
    adm = [a["id"] for a in DB.administrations.find(on_h, {"id": 1})]
    evs = [e["id"] for e in DB.events.find(on_h, {"id": 1})]
    DB.jobs.delete_many({"payload.administration_id": {"$in": adm}})
    DB.outbox.delete_many({"payload.event_id": {"$in": evs}})
    for c in ("plans", "events", "charge_candidates", "service_requests", "observations", "measurements", "treatment_instructions",
              "administrations", "movements", "tasks"):
        DB[c].delete_many(on_h)
    DB.horses.delete_many({"id": {"$in": hids}, FIX: True})
    DB.horse_owners.delete_many({"horse_id": {"$in": hids}, FIX: True})
    DB.accounts.delete_many({"id": {"$in": [a for a, _ in TEST_ACCOUNTS]}, FIX: True})
    DB.charge_rules.delete_many({"id": {"$in": [f"TEST_rule_{c[0]}" for c in TEST_RULES]}, FIX: True})
    DB.barns.delete_many({"id": {"$in": [b for b, _ in TEST_BARNS]}, FIX: True})
    uids = [ids[k] for k in TEST_USERS if k in ids]
    DB.memberships.delete_many({"user_id": {"$in": uids}, FIX: True})
    DB.users.delete_many({"user_id": {"$in": uids}, FIX: True})
    # outbox rows written during this session for events that the suites have since deleted (orphans of test data only)
    live = {e["id"] for e in DB.events.find({"occurred_at": {"$exists": True}}, {"id": 1})}
    orphan = [o["id"] for o in DB.outbox.find({"created_at": {"$gte": _SESSION_T0[0]}, "payload.event_id": {"$exists": True}}, {"id": 1, "payload": 1})
              if o["payload"]["event_id"] not in live]
    DB.outbox.delete_many({"id": {"$in": orphan}})


_SESSION_T0 = [None]


def pytest_configure(config):
    config.addinivalue_line("markers", "ai: depends on live AI interpretation (reported separately from deterministic results)")
    _SESSION_T0[0] = _now()
    if not hasattr(config, "workerinput"):  # controller (or -n 0) only; runs before xdist workers start collecting
        lock = "/tmp/yardapp_autotest.lock"
        if os.path.exists(lock):
            try:
                os.kill(int(open(lock).read()), 0)
                raise SystemExit("REFUSED: another test session is using the test database")
            except (ProcessLookupError, ValueError):
                pass
        open(lock, "w").write(str(os.getpid()))
        config.add_cleanup(lambda: os.path.exists(lock) and os.remove(lock))
        _fresh_test_db()
        _setup_fixtures()


def _revoke_test_sessions():
    import base64, json as _j, urllib.request as _u
    for t in _TOK.values():
        try:
            sid = _j.loads(base64.urlsafe_b64decode(t.split(".")[1] + "==")).get("sid")
            if sid and t.count(".") == 2:
                _u.urlopen(_u.Request(f"https://api.clerk.com/v1/sessions/{sid}/revoke", data=b"{}", method="POST",
                                      headers={"Authorization": "Bearer " + BE["CLERK_SECRET_KEY"], "Content-Type": "application/json", "User-Agent": "t"}), timeout=10)
        except Exception:
            pass


def _drop_orphan_operations():
    """Test-created operations only: every linked record removed by test cleanup, or only TEST_ horses; plus their journal entries."""
    for o in DB.operations.find({}, {"_id": 0, "id": 1, "links": 1, "horse_ids": 1}):
        recs = [ln for ln in o.get("links") or [] if ln["collection"] not in ("charge_candidates", "invoice_lines", "administrations")]
        test_only = o.get("horse_ids") and all(str(h).startswith("TEST_") for h in o["horse_ids"])
        if test_only or (recs and not any(DB[ln["collection"]].find_one({"id": ln["id"]}, {"_id": 1}) for ln in recs)):
            DB.operations.delete_one({"id": o["id"]})
    for j in DB.write_journal.find({"at": {"$gte": _SESSION_T0[0]}}, {"_id": 0, "id": 1, "collection": 1, "record_id": 1}):
        if not DB[j["collection"]].find_one({"id": j["record_id"]}, {"_id": 1}):
            DB.write_journal.delete_one({"id": j["id"]})


def pytest_sessionfinish(session, exitstatus):
    _cleanup_created()  # every process (xdist workers track their own ids)
    _revoke_test_sessions()
    if not hasattr(session.config, "workerinput"):
        _drop_orphan_operations()
    if not hasattr(session.config, "workerinput") and os.environ.get("KEEP_TEST_FIXTURES") != "1":
        _teardown_fixtures()


def token(key):
    if key not in _TOK:
        _TOK[key] = subprocess.check_output(["python", "/app/scripts/demo_token.py", key], cwd="/app").decode().strip()
    return _TOK[key]


class Api:
    def __init__(self, key):
        self.s = requests.Session()
        if key:
            self.s.headers["Authorization"] = f"Bearer {token(key)}"

    def __getattr__(self, m):
        def f(path, **kw):
            kw.setdefault("timeout", 60)
            # like the app, older tests decide against the charge's current version (the API now requires it)
            hit = re.match(r"^/api/accounts/candidates/([^/]+)/(decision|already-in-yardman)$", path)
            if m == "post" and hit and isinstance(kw.get("json"), dict) and "version" not in kw["json"] and not kw.pop("no_version", False):
                c = DB.charge_candidates.find_one({"id": hit.group(1)}, {"version": 1})
                if c:
                    kw["json"] = {**kw["json"], "version": c.get("version")}
            kw.pop("no_version", None)
            return self.s.request(m.upper(), BASE_URL + path, **kw)
        return f


@pytest.fixture(scope="session")
def api():
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = Api(key)
        return cache[key]
    return get


@pytest.fixture(scope="session")
def inbound_secret():
    return BE["INBOUND_EMAIL_SECRET"]
