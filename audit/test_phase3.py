"""Phase 3 (2026-12-22): interrupted-confirmation recovery, concurrent medication cancellation, the completed intelligence engine
(comparison logic, consolidation, corrections, media, confidentiality of the complete outgoing packet) and the AI spending ledger.
Isolated fictional audit database only (python audit/audit_env.py test). No provider request is ever made: the simulated provider
captures the exact request instead of sending it."""
import io
import json
import threading
import uuid
import zipfile

import pytest

from test_journeys import DB, D, call, cid, horse, meds_rows, structured, today
from test_audit_findings import LOOP

ADMIN = "demo_admin_demo"
OLD = "2000-01-01T00:00:00+00:00"


def _native(text, channel="Work", user="demo_staff_a", attachment_ids=None):
    r = call(user, "POST", f"/api/channels/{cid(channel)}/messages", json={"text": text, "client_id": f"AUDIT_{uuid.uuid4()}", "attachment_ids": attachment_ids or []})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _events(ref_id, etype=None):
    return DB.events.count_documents({"ref.id": ref_id, **({"type": etype} if etype else {})})


def _recover():
    r = call(ADMIN, "POST", "/api/admin/recover")
    assert r.status_code == 200, r.text
    return r.json()


# ======================================================================= 1. interrupted portal confirmations
PORTALS = [("vet", "vet_board", {"procedure": "Bloods", "status": "Requested"}, "audit_visiting_vet", "vet_jobs", 5),
           ("farrier", "farrier", {"activity": "Front shoes", "status": "Requested"}, "audit_farrier", "farrier_jobs", 6),
           ("clipping", "clipping", {"status": "Needs clipping", "clip": "Hunter"}, "audit_clipper", "clipping_jobs", 7)]


def _portal_row(kind, form, values, user, skip):
    h = horse("D", skip)
    assert structured("demo_barn_c", form, [{"horse_id": h["id"], "values": {**values, "date": today()}}]).status_code == 200
    rows = [x for x in call(user, "GET", f"/api/portal/{kind}?date={today()}").json()["rows"] if h["name"] in x["horses"] and not x["done"]]
    return h, rows[0]


def _interrupt_tick(kind, coll, row, user):
    """The exact database state left when the process stops right after the tick is saved, before any follow-on write."""
    DB[coll].update_one({"date": today(), "row_id": row["row_id"]}, {"$set": {
        "date": today(), "row_id": row["row_id"], "op_id": row["op_id"], "title": row["title"], "horses": row["horses"], "horse_ids": row["horse_ids"],
        "done": True, "done_by": user, "done_by_name": "Interrupted", "done_at": "2026-01-01T10:00:00+00:00",
        "effects": f"AUDIT_{uuid.uuid4()}", "effects_at": OLD, "effects_by": user, "effects_by_name": "Interrupted"}}, upsert=True)


def _source_state(row):
    op = DB.operations.find_one({"id": row["op_id"]}, {"_id": 0, "links": 1}) or {}
    plan = next((DB[l["collection"]].find_one({"id": l["id"]}) for l in op.get("links") or [] if l["collection"] in ("plans", "service_requests")), None)
    return (plan or {}).get("status")


@pytest.mark.parametrize("kind,form,values,user,coll,skip", PORTALS)
def test_interrupted_portal_tick_is_repaired_by_the_repeat(kind, form, values, user, coll, skip):
    h, row = _portal_row(kind, form, values, user, skip)
    _interrupt_tick(kind, coll, row, user)
    assert _events(row["row_id"], f"{kind}.done") == 0 and _source_state(row) == "planned"  # the conflicting state the review found
    r = call(user, "POST", f"/api/portal/{kind}/done", json={"date": today(), "row_id": row["row_id"]})
    assert r.status_code == 200 and r.json().get("repeat")
    assert _events(row["row_id"], f"{kind}.done") == 1 and _source_state(row) == "reported_completed"  # repaired, not just "success"
    assert "effects" not in DB[coll].find_one({"date": today(), "row_id": row["row_id"]})
    call(user, "POST", f"/api/portal/{kind}/done", json={"date": today(), "row_id": row["row_id"]})
    assert _events(row["row_id"], f"{kind}.done") == 1  # repeated again: still one history entry
    d = call("demo_trainer", "GET", f"/api/dailies2?date={today()}").json()
    assert [x for g in d["groups"].values() for x in g if x["row_id"] == row["row_id"] and x.get("portal_done")]


@pytest.mark.parametrize("kind,form,values,user,coll,skip", PORTALS)
def test_interrupted_tick_is_repaired_without_any_repeat(kind, form, values, user, coll, skip):
    h, row = _portal_row(kind, form, values, user, skip + 3)
    _interrupt_tick(kind, coll, row, user)
    assert _recover()["portal_ticks"] >= 1
    assert _events(row["row_id"], f"{kind}.done") == 1 and _source_state(row) == "reported_completed"


def test_interrupted_untick_is_repaired():
    h, row = _portal_row("vet", "vet_board", {"procedure": "X-ray", "status": "Requested"}, "audit_visiting_vet", 11)
    assert call("audit_visiting_vet", "POST", "/api/portal/vet/done", json={"date": today(), "row_id": row["row_id"], "result": "AUDIT no fracture"}).status_code == 200
    DB.vet_jobs.update_one({"date": today(), "row_id": row["row_id"]}, {"$set": {"done": False, "undone_at": "2026-01-01T11:00:00+00:00", "undone_by_name": "Interrupted",
                                                                               "effects": f"AUDIT_{uuid.uuid4()}", "effects_at": OLD, "effects_by": "audit_visiting_vet"}})
    assert _source_state(row) == "reported_completed"
    r = call("audit_visiting_vet", "POST", "/api/portal/vet/done", json={"date": today(), "row_id": row["row_id"], "done": False})
    assert r.status_code == 200 and _source_state(row) == "planned" and _events(row["row_id"], "vet.undone") == 1


def test_interrupted_lorry_tick_reaches_the_horse_record_once():
    from test_phase2 import declare, tick, trip
    h = horse("D", 12)
    declare(h, "Tramore")
    structured("demo_racing", "going_racing", [{"horse_id": h["id"], "race_date": today(), "racecourse": "Tramore"}], channel="Racing")
    t = trip("Tramore")
    tok = f"AUDIT_{uuid.uuid4()}"
    DB.transport_trips.update_one({"id": t["id"]}, {"$set": {f"horses.{h['id']}.went": True, f"horses.{h['id']}.weight_kg": 501.0, "date": today(), "racecourse": "Tramore"},
                                                    "$push": {"pending": {"token": tok, "at": OLD, "horse_id": h["id"], "went": True, "weight_kg": 501.0, "by": "audit_driver",
                                                                          "by_name": "Driver", "date": today(), "racecourse": "Tramore"}}}, upsert=True)
    assert not DB.measurements.find_one({"client_id": f"trip|{t['id']}|{h['id']}"})
    _recover()
    m = list(DB.measurements.find({"client_id": f"trip|{t['id']}|{h['id']}"}))
    assert len(m) == 1 and m[0]["value"] == "501.0"
    assert DB.events.count_documents({"type": "transport.travelled", "horse_ids": h["id"], "ref.id": t["id"]}) == 1
    assert not DB.transport_trips.find_one({"id": t["id"]}).get("pending")
    assert tick(t, "horse", h["id"], went=True, weight_kg=501).status_code == 200  # the driver repeats the same tick
    assert DB.measurements.count_documents({"client_id": f"trip|{t['id']}|{h['id']}"}) == 1
    assert DB.events.count_documents({"type": "measurement.weight", "ref.id": m[0]["id"]}) == 1


# ======================================================================= 2. medication: interruption and concurrency
def _course(h, start=None, last=None, kind="antepsin"):
    assert structured("demo_trainer", kind, [{"horse_id": h["id"], "start_date": start or today(), "last_date": last or D(2)}]).status_code == 200
    return [x for x in meds_rows(today()) if x["horse"]["id"] == h["id"] and x.get("instruction_id")][0]["instruction_id"]


def _confirm(user, ins, client=None, **kw):
    return call(user, "POST", "/api/meds/confirm", json={"client_id": client or f"AUDIT_{uuid.uuid4()}", "instruction_id": ins, "date": today(), "status": "given", **kw})


def test_interrupted_administration_is_completed_by_the_retry():
    ins = _course(horse("B", 20))
    c = f"AUDIT_{uuid.uuid4()}"
    r = _confirm("demo_staff_a", ins, c)
    assert r.status_code == 200
    a = DB.administrations.find_one({"client_id": c})
    DB.events.delete_many({"ref.id": a["id"]})  # simulate: saved, then the process stopped before the horse history was written
    DB.administrations.update_one({"id": a["id"]}, {"$set": {"effects": "pending"}})
    assert _events(a["id"]) == 0
    again = _confirm("demo_staff_a", ins, c)
    assert again.status_code == 200 and again.json()["repeat"] and _events(a["id"]) == 1
    assert "effects" not in DB.administrations.find_one({"id": a["id"]})
    _confirm("demo_staff_a", ins, c)
    assert _events(a["id"]) == 1 and DB.administrations.count_documents({"instruction_id": ins, "status": "given"}) == 1


def test_interrupted_administration_is_repaired_without_retry():
    ins = _course(horse("B", 21))
    r = _confirm("demo_staff_a", ins)
    a = DB.administrations.find_one({"id": r.json()["administration"]["id"]})
    DB.events.delete_many({"ref.id": a["id"]})
    DB.administrations.update_one({"id": a["id"]}, {"$set": {"effects": "pending", "recorded_at": OLD}})
    assert _recover()["administrations"] >= 1 and _events(a["id"]) == 1


def test_claim_left_by_a_lost_request_is_released():
    ins = _course(horse("B", 22))
    i = DB.treatment_instructions.find_one({"id": ins})
    key = f"{ins}:{today()}"
    lost = f"AUDIT_{uuid.uuid4()}"
    DB.treatment_instructions.update_one({"id": ins}, {"$set": {f"course.claims.{key}": {"c": lost, "at": OLD}}})  # claimed, then the phone lost signal
    assert _confirm("demo_barn_a", ins).status_code == 409  # someone else is mid-way through this dose
    assert _confirm("demo_staff_a", ins, lost).status_code == 200  # the same phone's retry completes it
    DB.administrations.delete_many({"client_id": lost})  # (fictional reset for the second half)
    DB.treatment_instructions.update_one({"id": ins}, {"$set": {f"course.claims.{key}": {"c": lost, "at": OLD}}})
    _recover()
    assert key not in (DB.treatment_instructions.find_one({"id": ins})["course"].get("claims") or {})
    assert _confirm("demo_barn_a", ins).status_code == 200 and i


@pytest.mark.parametrize("round_", range(4))
def test_concurrent_cancellation_and_administration(round_):
    """Cancellation and confirmations fired at the same moment: every dose is either recorded (claimed while the course was still
    scheduled) or refused; none is ever recorded against an already-cancelled course, and history matches the Dailies."""
    hs = [horse("B", 24 + round_ * 4 + k) for k in range(4)]
    inss = [_course(h) for h in hs]
    results, gate = {}, threading.Barrier(len(inss) * 3)

    def go(fn, key):
        gate.wait()
        results[key] = fn()
    th = []
    for ins in inss:
        th.append(threading.Thread(target=go, args=(lambda i=ins: call("demo_trainer", "POST", f"/api/meds/courses/{i}/cancel", json={"reason": "AUDIT vet stopped it"}), ("c", ins))))
        for u in ("demo_staff_a", "demo_barn_a"):
            th.append(threading.Thread(target=go, args=(lambda i=ins, u=u: _confirm(u, i), (u, ins))))
    [t.start() for t in th]
    [t.join() for t in th]
    for ins in inss:
        assert results[("c", ins)].status_code == 200
        course = DB.treatment_instructions.find_one({"id": ins})["course"]
        adms = list(DB.administrations.find({"instruction_id": ins, "status": "given"}))
        ok = [u for u in ("demo_staff_a", "demo_barn_a") if results[(u, ins)].status_code == 200]
        assert all(results[(u, ins)].status_code in (200, 409) for u in ("demo_staff_a", "demo_barn_a"))
        assert len(adms) == len(ok) <= 1  # one dose a day: never two, never a phantom
        for a in adms:
            assert (course.get("claims") or {}).get(a["med_key"], {}).get("c") == a["client_id"]  # claimed before the cancellation
            assert _events(a["id"]) == 1
        assert course["status"] == "cancelled"
        assert _confirm("demo_staff_a", ins).status_code == 409  # an outdated offline tick after the cancellation is refused


# ======================================================================= 3. intelligence comparison, consolidation, corrections
def _sim(mid, items):
    DB.intelligence_simulated.update_one({"message_id": mid}, {"$set": {"findings": items}}, upsert=True)


def _run():
    DB.intelligence_state.delete_one({"_id": "checkpoint"})
    r = call(ADMIN, "POST", "/api/admin/intelligence/run").json()
    assert r["status"] == "done", r
    return r


def _on(**kw):
    s = {"enabled": True, "provider": "simulated", "settle_minutes": 0, "lookback_hours": 3, "daily_cap_usd": 50, "monthly_cap_usd": 500, **kw}
    assert call(ADMIN, "PUT", "/api/admin/intelligence", json=s).status_code == 200


def _sugs(mids):
    return [s for s in call("demo_trainer", "GET", "/api/intelligence/suggestions").json() if set(s["message_ids"]) & set(mids)]


def _item(h, cat, subject, status, **kw):
    return {"horse_id": h["id"], "horse_mention": h["name"], "category": cat, "subject": subject, "activity": kw.pop("activity", f"{subject} {status}"), "status": status,
            "dates": kw.pop("dates", {"planned" if status == "planned" else "actual": today()}), **kw}


@pytest.fixture(autouse=False)
def intel():
    DB.intelligence_budget.delete_many({})
    _on()
    yield
    call(ADMIN, "PUT", "/api/admin/intelligence", json={"enabled": False, "provider": "none"})


def test_peptizole_record_does_not_suppress_antepsin_and_exam_does_not_suppress_xray(intel):
    h = horse("C", 20)
    assert structured("demo_trainer", "peptizole", [{"horse_id": h["id"], "start_date": today(), "last_date": D(3)}]).status_code == 200
    assert structured("demo_barn_c", "vet_board", [{"horse_id": h["id"], "values": {"procedure": "Bloods", "status": "Requested", "date": today()}}]).status_code == 200
    m = _native(f"{h['name']} to start peptizole and antepsin today, and the vet will take bloods and x-ray the near fore")
    _sim(m, [_item(h, "medication", "Peptizole", "planned", dates={"start": today()}), _item(h, "medication", "Antepsin", "planned", dates={"start": today()}),
             _item(h, "veterinary", "bloods", "planned"), _item(h, "veterinary", "x-ray near fore", "planned")])
    r = _run()
    got = {s["subject"] for s in _sugs([m])}
    assert got == {"Antepsin", "x-ray near fore"}, (got, r)  # the recorded Peptizole and bloods cover only themselves
    assert r["already_recorded"] >= 2


def test_two_procedures_in_one_message_are_two_suggestions_and_repeats_consolidate(intel):
    h = horse("C", 21)
    m1 = _native(f"{h['name']} was scoped and had bloods taken this morning")
    _sim(m1, [_item(h, "veterinary", "stomach scope", "completed"), _item(h, "veterinary", "bloods", "completed")])
    _run()
    s1 = _sugs([m1])
    assert len(s1) == 2 and len({s["fp"] for s in s1}) == 2
    m2 = _native(f"Just to say again {h['name']} was scoped today")
    _sim(m2, [_item(h, "veterinary", "stomach scope", "completed")])
    r = _run()
    s2 = _sugs([m1, m2])
    assert len(s2) == 2 and r["kept"] == 0  # the repeat joined the existing suggestion
    scope = next(s for s in s2 if s["subject"] == "stomach scope")
    assert set(scope["message_ids"]) == {m1, m2}


def test_plan_does_not_suppress_its_completion_or_cancellation(intel):
    h, g = horse("C", 22), horse("C", 23)
    for x in (h, g):  # each has a structured, recorded clipping request (a plan)
        assert structured("demo_barn_c", "clipping", [{"horse_id": x["id"], "values": {"status": "Needs clipping", "clip": "Full", "date": today()}}]).status_code == 200
    m = _native(f"{h['name']} was clipped this afternoon. {g['name']}'s clip is cancelled")
    _sim(m, [_item(h, "clipping", "full clip", "completed"), _item(g, "clipping", "full clip", "cancelled")])
    _run()
    got = {(s["horse_id"], s["finding_status"]) for s in _sugs([m])}
    assert got == {(h["id"], "completed"), (g["id"], "cancelled")}  # the plan records neither the completion nor the cancellation


def test_later_completion_updates_and_cancellation_invalidates(intel):
    h, k = horse("C", 24), horse("C", 25)
    m1 = _native(f"Can the vet scan {h['name']} and {k['name']} today")
    _sim(m1, [_item(h, "veterinary", "scan", "planned"), _item(k, "veterinary", "scan", "planned")])
    _run()
    first = {s["horse_id"]: s for s in _sugs([m1])}
    m2 = _native(f"{h['name']} scanned, all clear. {k['name']}'s scan called off")
    _sim(m2, [_item(h, "veterinary", "scan", "completed", prior_id=first[h["id"]]["fp"]), _item(k, "veterinary", "scan", "cancelled")])
    r = _run()
    now = {s["horse_id"]: s for s in _sugs([m1, m2])}
    assert now[h["id"]]["fp"] == first[h["id"]]["fp"] and now[h["id"]]["finding_status"] == "completed" and set(now[h["id"]]["message_ids"]) == {m1, m2}
    assert k["id"] not in now and DB.intelligence_suggestions.find_one({"fp": first[k["id"]]["fp"]})["status"] == "invalidated" and r["invalidated"] >= 1


def test_horse_correction_and_recording_close_the_old_suggestion(intel):
    h, k = horse("C", 26), horse("C", 27)
    m1 = _native(f"{h['name']} lost a shoe in the field")
    _sim(m1, [_item(h, "farrier", "lost shoe", "reported")])
    _run()
    old = _sugs([m1])[0]
    m2 = _native(f"Sorry not {h['name']}, it was {k['name']} that lost the shoe")
    _sim(m2, [_item(k, "farrier", "lost shoe", "reported", prior_id=old["fp"])])
    _run()
    assert DB.intelligence_suggestions.find_one({"fp": old["fp"]})["status"] == "invalidated"
    new = [s for s in _sugs([m2]) if s["horse_id"] == k["id"]]
    assert len(new) == 1
    assert structured("demo_barn_c", "farrier", [{"horse_id": k["id"], "values": {"activity": "Lost shoe", "status": "Observed", "date": today()}}]).status_code == 200
    _run()  # the re-check finds it is recorded now
    assert DB.intelligence_suggestions.find_one({"fp": new[0]["fp"]})["status"] == "covered_by_record"


def test_unsupported_items_are_rejected_not_guessed(intel):
    h = horse("C", 28)
    m = _native(f"{h['name']} temp normal")
    _sim(m, [{**_item(h, "medication", "Antepsin", "planned"), "sources": ["not-in-window"]},
             _item(h, "veterinary", "", "planned"), {**_item(h, "veterinary", "scope", "completed"), "dates": {"actual": "2026-13-40"}},
             {**_item(h, "veterinary", "scope", "completed"), "media": [{"attachment_id": "nope", "quote": "x"}]}])
    r = _run()
    assert r["rejected"] >= 4 and not _sugs([m])


# ======================================================================= 4. media, transcripts and the complete outgoing packet
def _pdf(text):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)


def _docx(paras):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document><w:body>" + "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras) + "</w:body></w:document>")
    return b.getvalue()


def _png():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 220, 240)).save(b, "PNG")
    return b.getvalue()


def _upload(name, data, mime, channel="Work", user="demo_staff_a"):
    r = call(user, "POST", "/api/attachments", files={"file": (name, data, mime)}, data={"channel_id": cid(channel), "scope": "channel"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _last_request():
    return list(DB.intelligence_captured_requests.find({}, {"_id": 0}).sort("at", -1).limit(1))[0]["request"]


def test_photos_vet_board_pdf_word_and_voice_reach_the_review(intel):
    h = horse("C", 29)
    tag = uuid.uuid4().hex[:6]
    img, pdf, doc = _upload("board.png", _png(), "image/png"), _upload("vet.pdf", _pdf(f"{h['name']} scope grade 2 {tag}"), "application/pdf"), \
        _upload("plan.docx", _docx([f"{h['name']} start antepsin {tag}"]), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    m = _native(f"Vet board and notes for {h['name']}", attachment_ids=[img, pdf, doc])
    v = _native("(voice note)")
    DB.messages.update_one({"id": v, "kind": {"$ne": "structured"}}, {"$set": {"transcript": f"{h['name']} had his teeth done {tag}"}})
    _sim(m, [{**_item(h, "veterinary", "stomach scope", "completed"), "media": [{"attachment_id": pdf, "page": 1, "quote": f"scope grade 2 {tag}"}]},
             {**_item(h, "medication", "Antepsin", "planned", dates={"start": today()}), "media": [{"attachment_id": doc, "paragraph": 1, "quote": f"start antepsin {tag}"}]},
             {**_item(h, "veterinary", "board row", "reported"), "media": [{"attachment_id": img, "region": "second row", "quote": "row for the horse"}]}])
    _sim(v, [_item(h, "veterinary", "dentistry teeth", "completed")])
    _run()
    req = _last_request()
    content = req["messages"][0]["content"]
    packet = json.loads(content[0]["text"])
    assert any(c["type"] == "image" for c in content) and req["max_tokens"] <= 32000 and req["system"].startswith("You review")
    assert any(p.get("page") == 1 and tag in p["text"] for p in packet["attachment_text"][pdf])
    assert any(tag in p["text"] for p in packet["attachment_text"][doc]) and packet["attachment_text"][img][0]["image_index"] >= 1
    assert next(x for x in packet["messages"] if x["id"] == v)["voice_transcript"].endswith(tag)
    sug = {s["subject"]: s for s in _sugs([m, v])}
    assert {"stomach scope", "Antepsin", "board row", "dentistry teeth"} <= set(sug)
    assert any("attachment" in u.lower() for u in sug["stomach scope"]["uncertainty"]) and any("voice" in u.lower() for u in sug["dentistry teeth"]["uncertainty"])
    assert "owner" not in content[0]["text"].lower() and "price" not in json.dumps(packet["roster"]).lower()


def test_confidential_material_never_enters_the_outgoing_packet(intel):
    h = horse("C", 30)
    secret = f"AUDIT-CONFIDENTIAL-{uuid.uuid4().hex[:8]} {h['name']} fell in the horsebox and cut his knee"
    conf_ch = cid("Knockeen Accidents")
    cm = _native(secret, channel="Knockeen Accidents", user="demo_trainer")
    catt = _upload("accident.pdf", _pdf("AUDIT-CONF-PDF knee wound"), "application/pdf", channel="Knockeen Accidents", user="demo_trainer")
    _native("photo", channel="Knockeen Accidents", user="demo_trainer", attachment_ids=[catt])
    # derived records of the confidential chat, made through the normal structured forms: a bandage entry and a medication course
    r = structured("demo_trainer", "bandages", [{"horse_id": h["id"], "note": "AUDIT-CONF-NOTE", "values": {"type": "Poultice", "status": "Applied", "start": today()}}], channel="Knockeen Accidents")
    assert r.status_code == 200, r.text
    assert structured("demo_trainer", "other_medication", [{"horse_id": h["id"], "values": {"product": "AUDIT-CONF-DRUG", "start": today(), "last": D(1), "dose": "1", "frequency": "once daily", "status": "Instructed"}}],
                      channel="Knockeen Accidents").status_code == 200
    # an ordinary-chat message that quotes the confidential wording is derived content too
    leak = _native(f"FWD: {secret}")
    ok = _native(f"{h['name']} trotted up sound")
    _sim(ok, [_item(h, "trot_up", "trot up", "completed")])
    _sim(cm, [_item(h, "other", "MUST NEVER APPEAR", "reported")])
    DB.intelligence_suggestions.insert_one({"fp": f"AUDIT_conf_{uuid.uuid4().hex[:6]}", "status": "open", "category": "other", "subject": "AUDIT-CONF-PRIOR", "summary": "x",
                                            "message_ids": [cm], "channel_ids": [conf_ch], "day": today(), "created_at": "2026-12-22T09:00:00+00:00"})
    _run()
    blob = json.dumps(_last_request())
    for bad in (secret, "AUDIT-CONFIDENTIAL", "AUDIT-CONF-PDF", "AUDIT-CONF-DRUG", "AUDIT-CONF-NOTE", "AUDIT-CONF-PRIOR", conf_ch, cm, catt, leak, "Knockeen Accidents"):
        assert bad not in blob, bad
    assert ok in blob  # the ordinary message was reviewed normally
    assert not [s for s in call("demo_trainer", "GET", "/api/intelligence/suggestions").json() if "MUST NEVER" in s["summary"]]


def test_final_guard_refuses_to_build_a_request_containing_confidential_ids():
    import intelligence_context as ctxm
    scope = {"channels": {"C1"}, "messages": {"M1"}, "attachments": {"A1"}, "texts": {"a confidential sentence long enough"}}
    clean = {"model": "m", "max_tokens": 10, "system": "s", "messages": [{"role": "user", "content": [{"type": "text", "text": "{\"messages\":[]}"}]}]}
    ctxm.assert_clean(clean, scope)
    for dirty in ("M1", "A1", "C1", "x a confidential sentence long enough y"):
        with pytest.raises(ctxm.ConfidentialLeak):
            ctxm.assert_clean({**clean, "messages": [{"role": "user", "content": [{"type": "text", "text": dirty}]}]}, scope)


# ======================================================================= 5. AI spending: reservation and settlement
def test_spend_cap_refuses_before_any_request(intel):
    _on(daily_cap_usd=0.0001, monthly_cap_usd=1)
    m = _native(f"{horse('C', 31)['name']} looks well")
    _sim(m, [])
    n = DB.intelligence_captured_requests.count_documents({})
    DB.intelligence_state.delete_one({"_id": "checkpoint"})
    r = call(ADMIN, "POST", "/api/admin/intelligence/run").json()
    assert r["status"] == "budget_reached" and DB.intelligence_captured_requests.count_documents({}) == n  # nothing was sent
    assert DB.intelligence_state.find_one({"_id": "checkpoint"}) is None  # the window is read later, not skipped


def test_settlement_uses_actual_usage_and_releases_the_reservation(intel):
    m = _native(f"{horse('C', 32)['name']} looks well")
    _sim(m, [])
    _run()
    row = DB.intelligence_budget.find_one({"_id": "intelligence"})
    req = _last_request()
    used_in = len(req["messages"][0]["content"][0]["text"]) // 4
    spent = sum(row["daily"].values())
    assert spent == used_in * 3 + 200 * 15  # microdollars from the simulated provider-reported usage (3 / 15 USD per million tokens)
    assert not row.get("pending") and not row.get("hold")


def test_concurrent_reservations_never_exceed_the_cap():
    import intelligence_budget as b
    DB.intelligence_budget.delete_many({})
    caps = {"daily_usd": 1.0, "monthly_usd": 10.0}

    async def many():
        import asyncio

        async def one(i):
            try:
                return await b.reserve(0.3, "test", f"AUDIT_att_{uuid.uuid4()}", caps)
            except b.BudgetExhausted:
                return None
        return await asyncio.gather(*[one(i) for i in range(12)])
    keys = [k for k in LOOP.run_until_complete(many()) if k]
    assert len(keys) == 3  # 3 x 0.30 fits in 1.00; the fourth would not, whatever the timing
    LOOP.run_until_complete(b.settle(keys[0], 0.05))
    row = DB.intelligence_budget.find_one({"_id": "intelligence"})
    assert sum(row["daily"].values()) == 50_000 and len(row["pending"]) == 2
    LOOP.run_until_complete(b.settle(keys[1], 0.9))  # an overrun puts spending on hold for review
    assert DB.intelligence_budget.find_one({"_id": "intelligence"})["hold"] is True
    with pytest.raises(b.BudgetExhausted):
        LOOP.run_until_complete(b.reserve(0.01, "test", None, caps))
    LOOP.run_until_complete(b.settle(keys[2], None))  # unknown usage is charged at the full reservation
    assert sum(DB.intelligence_budget.find_one({"_id": "intelligence"})["daily"].values()) == 50_000 + 900_000 + 300_000
    DB.intelligence_budget.delete_many({})


def test_paid_provider_cannot_send_without_approval_and_key():
    import intelligence_context as ctxm
    with pytest.raises(PermissionError):
        LOOP.run_until_complete(ctxm.send_anthropic({"model": "x", "max_tokens": 10, "system": "s", "messages": []}))
    st = call(ADMIN, "GET", "/api/admin/intelligence").json()
    assert st["paid_ai_approved"] is False and st["anthropic_key_configured"] is False and "anthropic" in st["providers"]


def test_per_message_extraction_pauses_while_the_review_is_on(intel):
    import jobs
    from core import db as cdb

    async def go():
        await cdb.config.update_one({"key": "ai_processing"}, {"$set": {"key": "ai_processing", "value": {"enabled": True}}}, upsert=True)
        try:
            return await jobs.claim("AUDIT_worker")
        finally:
            await cdb.config.update_one({"key": "ai_processing"}, {"$set": {"value": {"enabled": False}}})
    assert LOOP.run_until_complete(go()) is None
