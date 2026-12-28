"""Restore verification cleanup: always cleans up, one check at a time, and recovers after an interrupted process.
Runs only in a throwaway database of its own."""
import time

import pytest

import security

SCRATCH = "test_database_restorecheck_audit"


@pytest.fixture
def scratch():
    dbh = security._sync[SCRATCH]
    security._sync.drop_database(SCRATCH)
    dbh.horses.insert_many([{"i": i} for i in range(1200)])
    dbh.notes.insert_many([{"i": i} for i in range(7)])
    dbh.create_collection("empty_one")
    raw, counts = security._dump(SCRATCH)
    yield dbh, raw, counts
    security._sync.drop_database(SCRATCH)


def left(dbh):
    return dbh[security.RESTORE_HOLD].count_documents({}), dbh[security.RESTORE_LOCK].count_documents({})


def test_normal_check_counts_and_leaves_nothing(scratch):
    dbh, raw, counts = scratch
    assert counts == {"empty_one": 0, "horses": 1200, "notes": 7}
    assert security._restore_check(raw, SCRATCH) == counts
    assert left(dbh) == (0, 0)


def test_cleanup_runs_when_verification_raises(scratch, monkeypatch):
    dbh, raw, _ = scratch
    import bson
    real = bson.decode_file_iter

    def boom(f):
        for n, rec in enumerate(real(f)):
            if n == 1100:
                raise RuntimeError("interrupted part-way")
            yield rec
    monkeypatch.setattr(bson, "decode_file_iter", boom)
    with pytest.raises(RuntimeError, match="interrupted"):
        security._restore_check(raw, SCRATCH)
    assert left(dbh) == (0, 0)


def test_cleanup_runs_when_a_write_fails(scratch, monkeypatch):
    dbh, raw, _ = scratch
    from pymongo.collection import Collection
    real, n = Collection.insert_many, {"c": 0}

    def flaky(self, docs, *a, **k):
        n["c"] += 1
        if n["c"] == 2:
            raise RuntimeError("write failed")
        return real(self, docs, *a, **k)
    monkeypatch.setattr(Collection, "insert_many", flaky)
    with pytest.raises(RuntimeError, match="write failed"):
        security._restore_check(raw, SCRATCH)
    assert left(dbh) == (0, 0)


def test_concurrent_check_is_refused_and_does_not_touch_the_running_one(scratch):
    dbh, raw, counts = scratch
    dbh[security.RESTORE_LOCK].insert_one({"_id": "lock", "run": "other", "until": time.time() + 600})
    dbh[security.RESTORE_HOLD].insert_many([{"c": "horses", "d": {}, "run": "other"} for _ in range(500)])
    with pytest.raises(security.RestoreBusy):
        security._restore_check(raw, SCRATCH)
    assert left(dbh) == (500, 1), "the running check's records and lock are untouched"
    assert security.sweep_restore_leftovers(SCRATCH) == 0 and left(dbh) == (500, 1)
    dbh[security.RESTORE_LOCK].delete_one({"_id": "lock", "run": "other"})
    dbh[security.RESTORE_HOLD].delete_many({"run": "other"})
    assert security._restore_check(raw, SCRATCH) == counts and left(dbh) == (0, 0)


def test_two_checks_at_once_one_runs_one_waits(scratch):
    import threading
    dbh, raw, counts = scratch
    out = []

    def go():
        try:
            out.append(security._restore_check(raw, SCRATCH))
        except security.RestoreBusy:
            out.append("busy")
        except Exception as e:
            out.append(repr(e))
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(out) == 2 and all(o == counts or o == "busy" for o in out) and counts in out, out
    assert left(dbh) == (0, 0)


def test_interrupted_process_leftovers_are_swept(scratch):
    """Exactly what was seen: 500 untagged records left behind and the process gone (lock expired or never written)."""
    dbh, raw, counts = scratch
    dbh[security.RESTORE_HOLD].insert_many([{"c": "horses", "d": {"i": i}} for i in range(500)])
    assert security.sweep_restore_leftovers(SCRATCH) == 500 and left(dbh) == (0, 0)
    dbh[security.RESTORE_HOLD].insert_many([{"c": "horses", "d": {}, "run": "dead"} for _ in range(500)])
    dbh[security.RESTORE_LOCK].insert_one({"_id": "lock", "run": "dead", "until": time.time() - 1})
    assert security._restore_check(raw, SCRATCH) == counts, "an expired lock is taken over and the dead run's records don't skew the counts"
    assert left(dbh) == (0, 0)


def test_backups_never_include_the_restore_check_collections(scratch):
    dbh, _, _ = scratch
    dbh[security.RESTORE_HOLD].insert_one({"c": "x", "d": {}})
    dbh[security.RESTORE_LOCK].insert_one({"_id": "lock", "run": "r", "until": time.time() + 60})
    _, counts = security._dump(SCRATCH)
    assert security.RESTORE_HOLD not in counts and security.RESTORE_LOCK not in counts
