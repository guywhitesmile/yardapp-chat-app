"""Scheduled HRI declarations check: retries quietly when HRI fails or is busy, keeps the outcome on the cron-run record, separate runs per scheduled time."""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
assert os.environ["DB_NAME"] == "yardapp_audit"
import hri_declarations as hd  # noqa: E402
from core import db  # noqa: E402


LOOP = asyncio.new_event_loop()  # the database client stays on one loop


def run(coro):
    return LOOP.run_until_complete(coro)


def test_retries_quietly_until_success_and_records_outcome(monkeypatch):
    answers = [{"error": "HRI did not answer in time"}, {"skipped": "HRI is busy with another sync"}, {"count": 40}]
    calls = []

    async def fake(trigger):
        calls.append(trigger)
        return answers[len(calls) - 1]

    monkeypatch.setattr(hd, "refresh", fake)
    monkeypatch.setattr(hd, "RETRY_WAIT", 0)

    async def go():
        await db.hri_decl_cron_runs.delete_many({"run_id": "AUDIT_retry"})
        await db.hri_decl_cron_runs.insert_one({"run_id": "AUDIT_retry"})
        res = await hd._scheduled("AUDIT_retry")
        return res, await db.hri_decl_cron_runs.find_one({"run_id": "AUDIT_retry"}, {"_id": 0})
    res, rec = run(go())
    assert res == {"count": 40} and calls == ["scheduled"] * 3
    assert rec["ok"] is True and rec["attempts"] == 3 and rec["outcome"] == "40 declarations"


def test_gives_up_after_four_attempts_without_crashing(monkeypatch):
    calls = []

    async def boom(trigger):
        calls.append(1)
        raise RuntimeError("browser died")

    monkeypatch.setattr(hd, "refresh", boom)
    monkeypatch.setattr(hd, "RETRY_WAIT", 0)

    async def go():
        await db.hri_decl_cron_runs.delete_many({"run_id": "AUDIT_fail"})
        await db.hri_decl_cron_runs.insert_one({"run_id": "AUDIT_fail"})
        await hd._scheduled("AUDIT_fail")
        return await db.hri_decl_cron_runs.find_one({"run_id": "AUDIT_fail"}, {"_id": 0})
    rec = run(go())
    assert len(calls) == 4 and rec["ok"] is False and rec["attempts"] == 4 and "browser died" in rec["outcome"]


def test_crons_check_at_the_four_set_times():
    y = (Path(__file__).resolve().parents[1] / ".emergent" / "crons.yml").read_text()
    assert 'cron: "15 10 * * *"' in y and 'cron: "0 11,13,16 * * *"' in y
    assert y.count("/api/cron/hri-declarations") == 2
