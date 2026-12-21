"""Database backup / restore / restore-drill for the preview environment.
  backup:  python scripts/backup_db.py backup            -> /app/backups/<db>_<UTC>.archive.gz (+ object-storage copy), keeps 14
  restore: python scripts/backup_db.py restore <archive> --yes --confirm-db=<DB_NAME>   (replaces the live preview DB)
  drill:   python scripts/backup_db.py drill [<archive>]  -> restores into <db>_restore_drill, compares counts, drops it"""
import asyncio
import glob
import os
import subprocess
import sys
import time

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402
load_dotenv("/app/backend/.env")
from safety import require_preview  # noqa: E402

DIR, KEEP = "/app/backups", 14
URL, DBN = os.environ["MONGO_URL"], os.environ["DB_NAME"]


def backup():
    os.makedirs(DIR, exist_ok=True)
    path = f"{DIR}/{DBN}_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.archive.gz"
    subprocess.run(["mongodump", f"--uri={URL}", f"--db={DBN}", f"--archive={path}", "--gzip", "--quiet"], check=True)
    for old in sorted(glob.glob(f"{DIR}/{DBN}_*.archive.gz"))[:-KEEP]:
        os.remove(old)
    try:
        from storage import put_bytes
        asyncio.run(put_bytes(f"yardapp/backups/{os.path.basename(path)}", open(path, "rb").read(), "application/gzip"))
        off = "object storage copy saved"
    except Exception as e:
        off = f"object storage copy FAILED: {e}"
    print("backup", path, os.path.getsize(path), "bytes;", off)
    return path


def restore(path, target):
    ns = ["--nsFrom", f"{DBN}.*", "--nsTo", f"{target}.*"] if target != DBN else []
    subprocess.run(["mongorestore", f"--uri={URL}", f"--archive={path}", "--gzip", "--drop", "--quiet", *ns], check=True)


def counts(name):
    from pymongo import MongoClient
    d = MongoClient(URL)[name]
    return {c: d[c].count_documents({}) for c in sorted(d.list_collection_names())}


def drill(path=None):
    path = path or backup()
    target = f"{DBN}_restore_drill"
    restore(path, target)
    a, b = counts(DBN), counts(target)
    diff = {c: (a.get(c), b.get(c)) for c in set(a) | set(b) if a.get(c) != b.get(c)}
    from pymongo import MongoClient
    assert target.endswith("_restore_drill")
    MongoClient(URL).drop_database(target)
    print("drill", "PASSED" if not diff else f"DIFFERENCES {diff}", f"({len(a)} collections, {sum(a.values())} documents)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "backup"
    require_preview(f"backup_db {cmd}", destructive=cmd == "restore")
    if cmd == "backup":
        backup()
    elif cmd == "restore":
        restore(sys.argv[2], DBN)
        print("restored", sys.argv[2], "into", DBN)
    elif cmd == "drill":
        drill(sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None)
