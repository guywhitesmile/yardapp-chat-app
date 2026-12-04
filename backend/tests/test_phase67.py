"""Phase 6/7 + reliability corrections (deterministic unless marked ai). Autotest database only; the replay database is never
touched here (replay endpoints follow the autotest header, and nothing here resets or loads reference data)."""
import io
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from conftest import DB, HID, BASE_URL, TEST_DB_NAME

sys.path.insert(0, "/app/backend")
TODAY = datetime.now(timezone.utc).date().isoformat()
KQ, HD = HID["Kilmeadan Quest"], HID["Helvick Dancer"]
AUTO = {"X-Yard-Env": "autotest"}


def csv_invoice(api, rows, number=None, supplier="TEST_Clippers Ltd", doc_type="invoice", ref=""):
    n = number or "TEST-" + uuid.uuid4().hex[:6]
    head = "supplier,invoice_number,invoice_date,doc_type,references_invoice,invoice_net,invoice_vat,invoice_gross,description,horse,service_date,quantity,unit_price,net,vat,gross\n"
    body = "".join(f"{supplier},{n},{TODAY},{doc_type},{ref},,,,{d},{h},{TODAY},1,{net},{net},0,{net}\n" for d, h, net in rows)
    r = api("accounts").post("/api/invoices/upload", files={"file": (f"TEST_{uuid.uuid4().hex[:6]}.csv", (head + body).encode(), "text/csv")})
    assert r.status_code == 200, r.text
    inv = api("accounts").get(f"/api/invoices/{r.json()['id']}").json()
    return inv, inv["lines"]


def candidate(horse, code="CLIP", status="pending", amount="45.00", **kw):
    cid = "TEST_c_" + uuid.uuid4().hex[:8]
    DB.charge_candidates.insert_one({"id": cid, "idempotency_key": cid, "horse_id": horse, "account_id": "TEST_acct", "status": status, "service_date": TODAY,
                                     "service_code": code, "description": "TEST_ charge", "amount": amount, "version": 1, "ready": True, "history": [],
                                     "source": {}, "created_at": datetime.now(timezone.utc).isoformat(), **kw})
    return cid


class TestProcessingQueue:
    def test_ordering_leases_recovery_identity(self):
        out = subprocess.run([sys.executable, "/app/backend/tests/jobs_harness.py"], capture_output=True, text=True, timeout=90,
                             env={**os.environ, "DB_NAME": TEST_DB_NAME + "_jobs"})
        res = json.loads(out.stdout.strip().splitlines()[-1])
        assert res and all(res.values()), res

    def test_item_identity_keeps_distinct_same_type_items(self):
        from ai import item_fp
        a = {"type": "administration", "horses": [{"horse_id": KQ}], "product": "bute", "dose": "2g", "occurred_local": "2026-10-24T08:00", "title": "bute 2g"}
        b = {**a, "occurred_local": "2026-10-24T18:00"}
        assert item_fp(a) != item_fp(b) and item_fp(a) == item_fp(dict(a))
        c = {"type": "service_request", "horses": [{"horse_id": KQ}], "service": "clipping", "title": "clip"}
        d = {**c, "service": "farrier", "title": "farrier"}
        assert item_fp(c) != item_fp(d)


class TestInvoiceReconciliation:
    def test_after_approval_attaches_evidence_never_alters(self, api):
        cid = candidate(KQ, code="DENT", status="approved", amount="50.00")
        inv, lines = csv_invoice(api, [("Dental rasp", "Kilmeadan Quest", "45.00")])
        l0 = lines[0]
        c = DB.charge_candidates.find_one({"id": cid})
        assert l0["status"] == "matched_after_approval" and l0["matched_candidate_id"] == cid
        assert c["amount"] == "50.00" and c["status"] == "approved" and l0["id"] in c["invoice_line_ids"]
        assert l0["amount_difference"] == {"invoice_net": "45.00", "charge_amount": "50.00"} and any("not changed" in f for f in l0["flags"])
        assert api("accounts").post(f"/api/invoices/{inv['id']}/lines/{l0['id']}", json={"action": "create_candidate"}).status_code == 409

    def test_second_invoice_for_same_service_flags_duplicate_billing(self, api):
        candidate(HD, code="PHYSIO", amount="80.00")
        _, l1 = csv_invoice(api, [("Physio session", "Helvick Dancer", "80.00")])
        _, l2 = csv_invoice(api, [("Physio session", "Helvick Dancer", "80.00")])
        assert l1[0]["status"] == "matched_candidate" and l2[0]["status"] == "possible_duplicate_billing"

    def test_ambiguous_match_goes_to_office_without_new_charge(self, api):
        pb = HID["Portlaw Breeze"]
        candidate(pb, code="CHIRO", amount=None)
        candidate(pb, code="CHIRO", amount=None)
        _, lines = csv_invoice(api, [("Chiro session", "Portlaw Breeze", "60.00")])
        assert lines[0]["status"] == "ambiguous_match" and lines[0]["review"] == "office" and len(lines[0]["match_options"]) == 2
        assert DB.charge_candidates.count_documents({"horse_id": pb, "service_code": "CHIRO", "source.invoice_line_id": lines[0]["id"]}) == 0

    def test_duplicate_number_lines_credit_note_multi_horse_and_unclear(self, api):
        num = "TEST-" + uuid.uuid4().hex[:6]
        inv1, lines = csv_invoice(api, [("Haylage", "", "30.00"), ("Haylage", "", "30.00"), ("Clip", "Kilmeadan Quest & Helvick Dancer", "90.00"),
                                        ("Consultancy", "", "100.00")], number=num)
        assert any("possible duplicate of line 1" in f for f in lines[1]["flags"])
        assert lines[0]["charge_class"] == "yard_expense"
        assert any("covers 2 horses" in f for f in lines[2]["flags"]) and lines[2]["charge_class"] == "unclear"
        assert lines[3]["charge_class"] == "unclear" and lines[3].get("review") == "office"
        inv2, _ = csv_invoice(api, [("Haylage", "", "31.00")], number=num)
        assert any("DUPLICATE invoice number" in f for f in inv2["flags"])
        cn, cl = csv_invoice(api, [("Credit haylage", "", "-30.00")], number=num + "-CN", doc_type="credit_note", ref=num)
        assert cn["doc_type"] == "credit_note" and cl[0]["classification"] == "credit_adjustment" and any("credits invoice" in f for f in cn["flags"])


class TestReplayDeterministic:
    def test_parse_multiline_attachments_deleted_and_dst(self):
        from replay import parse_text
        txt = ("25/10/2026, 01:30 - Sean: Lorry booked\nfor Tuesday\n25/10/2026, 07:00 - Siobhan: <attached: 0001-PHOTO.jpg>\n"
               "25/10/2026, 07:05 - Aoife: <Media omitted>\n25/10/2026, 07:06 - Aoife: This message was deleted\n29/03/2026, 01:30 - Sean: gap time\n")
        m = parse_text(txt)
        assert m[0]["text"] == "Lorry booked\nfor Tuesday" and "ambiguous" in m[0]["time_flags"][0]
        assert m[0]["at"].isoformat() == "2026-10-25T00:30:00+00:00"  # earlier (summer-time) occurrence of 01:30
        assert m[1]["attachments"][0] == {"filename": "0001-PHOTO.jpg", "kind": "photo"}
        assert m[2]["attachments"][0]["missing"] == "omitted from export" and m[3]["deleted"] is True
        assert "non-existent" in m[4]["time_flags"][0]

    def test_sample_import_is_idempotent(self, api):
        r1 = api("admin_demo").post("/api/admin/replay/imports/sample", json={"name": "WhatsApp Chat - Racing FICTIONAL.txt", "group": "Racing"})
        r2 = api("admin_demo").post("/api/admin/replay/imports/sample", json={"name": "WhatsApp Chat - Racing FICTIONAL.txt", "group": "Racing"})
        assert r1.status_code == 200 and r2.status_code == 200, r1.text
        assert r2.json()["added"] == 0 and r2.json()["duplicates_skipped"] == r1.json()["added"] + r1.json()["duplicates_skipped"]

    def test_real_upload_refused_before_checkpoint(self, api):
        r = api("admin_demo").post("/api/admin/replay/imports", files={"file": ("chat.txt", b"24/10/2026, 07:02 - X: hi\n", "text/plain")}, data={"group": "Work"})
        assert r.status_code == 403 and "checkpoint" in r.text
        r = api("admin_demo").post("/api/admin/replay/reference", files={"file": ("ref.json", b'{"approved_by":"x"}', "application/json")})
        assert r.status_code == 403

    def test_run_needs_reference_and_non_admin_refused(self, api):
        assert api("trainer").get("/api/admin/replay").status_code == 403
        r = api("admin_demo").post("/api/admin/replay/runs", json={"start": "2026-10-24", "end": "2026-10-24", "stage": "day", "approved_cost_usd": 5})
        assert r.status_code in (409, 422)
        r = api("admin_demo").post("/api/admin/replay/runs", json={"start": "2026-01-01", "end": "2026-12-31", "stage": "six_months", "approved_cost_usd": 5})
        assert r.status_code == 422 and "at most 183" in r.text

    def test_simulated_clock_and_no_notifications(self):
        import asyncio
        from core import SIM_NOW, now_iso, real_now_iso
        from notify import notify
        SIM_NOW.set(datetime(2026, 10, 24, 7, 0, tzinfo=timezone.utc))
        try:
            assert now_iso().startswith("2026-10-24T07:00") and not real_now_iso().startswith("2026-10-24T07:00")
            assert asyncio.run(notify("someone", "t", "b")) is None
        finally:
            SIM_NOW.set(None)


class TestSecurityCheckpoint:
    def test_real_data_env_refuses_auto_login(self):
        assert requests.get(f"{BASE_URL}/api/me", headers={"X-Yard-Env": "replay"}, timeout=20).status_code == 401
        assert requests.get(f"{BASE_URL}/api/preview-login", headers={"X-Yard-Env": "replay"}, timeout=20).json()["enabled"] is False

    def test_replay_view_is_read_only(self):
        r = requests.post(f"{BASE_URL}/api/channels/x/messages", json={"text": "hi"}, headers={"X-Yard-Env": "replay"}, timeout=20)
        assert r.status_code == 403 and "read-only" in r.text

    def test_preview_auto_login_locked_out_once_real_data_exists(self):
        code = """
import asyncio, os, sys, uuid
sys.path.insert(0, '/app/backend')
import replay
from fastapi import HTTPException as H
from core import CURRENT_ENV, db
async def go():
    replay.use_replay()
    assert db.name.endswith('_autotest_replay'), db.name
    iid = 'TEST_imp_' + uuid.uuid4().hex[:8]
    await db.replay_imports.insert_one({'id': iid, 'sample': False, 'group': 'Work'})
    try:
        try:
            await replay.admin({'preview_auto': True, 'user_id': 'x'})
            print('NOT REFUSED')
        except H as e:
            print('refused', e.status_code)
        print('real', (await replay.admin({'user_id': 'real'}))['user_id'])
    finally:
        await db.replay_imports.delete_one({'id': iid})
asyncio.run(go())
"""
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env={**os.environ, "DB_NAME": TEST_DB_NAME})
        assert "refused 403" in out.stdout and "real real" in out.stdout, out.stdout + out.stderr

    def test_heic_converted_copy_original_untouched(self):
        import pillow_heif
        from PIL import Image
        from ai import heic_to_jpeg
        pillow_heif.register_heif_opener()
        buf = io.BytesIO()
        Image.new("RGB", (3000, 2000), (180, 40, 40)).save(buf, "HEIF")
        raw = buf.getvalue()
        out = heic_to_jpeg(raw)
        im = Image.open(io.BytesIO(out))
        assert im.format == "JPEG" and max(im.size) == 2048 and buf.getvalue() == raw

    def test_reference_spreadsheet_template_round_trip(self, api):
        from replay import pack_from_xlsx
        r = api("admin_demo").get("/api/admin/replay/reference/template")
        assert r.status_code == 200 and r.content[:2] == b"PK"
        p = pack_from_xlsx(r.content)
        assert [h["name"] for h in p["horses"]][:2] == ["Kilmeadan Quest", "Helvick Dancer"] and p["horses"][0]["aliases"] == ["Quest"]
        assert p["staff"][1]["grants"] == ["horses.read_all"] and p["approved_by"].startswith("FICTIONAL")
        assert {o["share"] for o in p["horse_owners"]} == {"1", "0.5"} and p["charge_rules"][0]["office_signed_off"] is True
        assert p["horse_owners"][0]["from"] == "2020-01-01"

    def test_context_period_limits(self, api):
        r = api("admin_demo").post("/api/admin/replay/runs", json={"start": "2026-10-24", "end": "2026-10-24", "stage": "day", "context_days": 9, "approved_cost_usd": 5})
        assert r.status_code == 422 and "context" in r.text
        e = api("admin_demo").post("/api/admin/replay/estimate", json={"start": "2026-10-24", "end": "2026-10-24", "context_days": 2})
        assert e.status_code == 200 and e.json()["context_start"] == "2026-10-22"

    def test_sign_off_rules(self, api):
        r = requests.get(f"{BASE_URL}/api/admin/security/checkpoint", headers=AUTO, timeout=20)
        if r.status_code == 200:  # preview auto-login as admin view
            assert r.json()["can_sign_off_here"] is False
            assert requests.post(f"{BASE_URL}/api/admin/security/checkpoint/sign-off", json={"name": "x"}, headers=AUTO, timeout=20).status_code == 403
        r = api("admin_demo").post("/api/admin/security/checkpoint/sign-off", json={"name": "TEST_", "confirmations": {}})
        assert r.status_code == 422 and "unconfirmed" in r.text
        assert api("trainer").get("/api/admin/security/checkpoint").status_code == 403

    def test_cron_requires_secret(self):
        assert requests.post(f"{BASE_URL}/api/cron/backup", timeout=20).status_code == 401
        assert requests.post(f"{BASE_URL}/api/cron/backup", headers={"Authorization": "Bearer wrong"}, timeout=20).status_code == 401

    def test_attachment_access(self, api):
        ch = DB.channels.find_one({"confidential": True})
        aid = "TEST_att_" + uuid.uuid4().hex[:8]
        DB.attachments.insert_one({"id": aid, "channel_id": ch["id"], "filename": "TEST_x.jpg", "mime": "image/jpeg", "size": 1, "path": "none",
                                   "uploaded_by": "someone-else", "created_at": datetime.now(timezone.utc).isoformat()})
        assert api("staff_a").get(f"/api/attachments/{aid}/url").status_code == 404
        exp = int(time.time()) + 60
        assert requests.get(f"{BASE_URL}/api/files/{aid}?exp={exp}&sig=bad", timeout=20).status_code == 403
        assert requests.get(f"{BASE_URL}/api/files/{aid}?exp=1&sig=bad", timeout=20).status_code == 403
        DB.attachments.delete_one({"id": aid})

    def test_confidential_group_never_reaches_ai(self):
        ch = DB.channels.find_one({"confidential": True})
        code = f"""
import asyncio, sys
sys.path.insert(0, '/app/backend')
from invoices import route_chat_documents
print('routed', asyncio.run(route_chat_documents({{'id': 'TEST_m', 'channel_id': '{ch["id"]}', 'attachment_ids': ['x'], 'author_id': 'u'}})))
"""
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env={**os.environ, "DB_NAME": TEST_DB_NAME})
        assert "routed []" in out.stdout, out.stdout + out.stderr
        conf_msgs = [m["id"] for m in DB.messages.find({"channel_id": ch["id"]}, {"id": 1})]
        assert DB.ai_usage.count_documents({"message_id": {"$in": conf_msgs}}) == 0


@pytest.mark.ai
class TestRapidMessages:
    def test_rapid_consecutive_related_messages_processed_in_order(self, api):
        work = DB.channels.find_one({"name": "Work"})["id"]
        ids = []
        for t in ("Clonea Whisper to go on the walker tomorrow", "Actually make that the treadmill for Clonea Whisper tomorrow, not the walker"):
            ids.append(api("trainer").post(f"/api/channels/{work}/messages", json={"text": t, "client_id": "TEST_" + uuid.uuid4().hex}).json()["id"])
        jobs = None
        for _ in range(60):
            jobs = list(DB.processing_jobs.find({"message_id": {"$in": ids}}, {"_id": 0}))
            if len(jobs) == 2 and all(j["status"] == "done" for j in jobs):
                break
            time.sleep(3)
        j = {x["message_id"]: x for x in jobs}
        assert j[ids[0]]["finished_at"] <= j[ids[1]]["started_at"], "second message started before the first finished"
