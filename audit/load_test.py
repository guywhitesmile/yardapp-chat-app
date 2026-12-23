"""Shared-Wi-Fi load test against the audit server (real backend, isolated fictional DB).
Every simulated person uses one yard address and their own identity, with mixed foreground activity:
chats list, open chat, horse search, Dailies, medication day, Accounts (trainer), message sends and structured temperatures.
Usage: python audit/load_test.py 59 100 200   (results printed as JSON)"""
import json
import random
import statistics
import sys
import threading
import time
import uuid

import requests

from test_journeys import BASE, DB, cid

IP = "10.99.0.2"


def person(uid, stop, out, horses, chan, lock):
    s = requests.Session()
    h = {"X-Audit-User": uid, "X-Forwarded-For": IP}
    plan = [("GET", "/api/channels"), ("GET", f"/api/channels/{chan}/messages"), ("GET", "/api/horses?status=active"),
            ("GET", "/api/meds/day"), ("GET", "/api/dailies2?date=" + time.strftime("%Y-%m-%d")), ("GET", "/api/channels")]
    while not stop.is_set():
        for m, p in plan:
            t = time.time()
            try:
                c = s.request(m, BASE + p, headers=h, timeout=30).status_code
            except Exception:
                c = 0
            with lock:
                out["reads"].append((c, time.time() - t))
        if random.random() < 0.35:  # someone sends a message
            k = f"load-{uuid.uuid4()}"
            t = time.time()
            for attempt in range(4):  # the app's outbox retries with the same client id
                try:
                    c = s.post(BASE + f"/api/channels/{chan}/messages", headers=h, json={"text": "LOADTEST hello", "client_id": k}, timeout=30).status_code
                except Exception:
                    c = 0
                if c == 200:
                    break
                time.sleep(1 + attempt)
            with lock:
                out["sends"].append((c, time.time() - t, k))
        if random.random() < 0.1:
            t = time.time()
            hz = random.choice(horses)
            c = s.post(BASE + f"/api/channels/{chan}/structured", headers=h, json={"client_id": f"loadT-{uuid.uuid4()}", "type": "temperatures",
                       "entries": [{"horse_id": hz, "temperature": 38.1}]}, timeout=30).status_code
            with lock:
                out["structured"].append((c, time.time() - t))
        time.sleep(random.uniform(2.5, 4.5))  # roughly the app's foreground refresh rhythm


def run(n, secs=40):
    users = [u["user_id"] for u in DB.users.find({"active": {"$ne": False}, "user_id": {"$regex": "^(demo_|audit_)"},
                                                  "role": {"$nin": ["pending", "visiting_vet", "farrier", "clipper", "driver", "chiropractor", "physio"]}}, {"user_id": 1})]
    users = (users * (n // max(1, len(users)) + 1))[:n]
    horses = [x["id"] for x in DB.horses.find({"status": "active"}, {"id": 1}).limit(40)]
    chan = cid()
    out, lock, stop = {"reads": [], "sends": [], "structured": []}, threading.Lock(), threading.Event()
    ts = [threading.Thread(target=person, args=(u, stop, out, horses, chan, lock), daemon=True) for u in users]
    [t.start() or time.sleep(0.02) for t in ts]
    time.sleep(secs)
    stop.set()
    [t.join(60) for t in ts]
    lat = sorted(x[1] for x in out["reads"])
    q = lambda v, p: round(v[min(len(v) - 1, int(len(v) * p))] * 1000) if v else None  # noqa: E731
    keys = [x[2] for x in out["sends"]]
    saved = DB.messages.count_documents({"client_id": {"$in": keys}})
    return {"users": n, "distinct_identities": len(set(users)), "reads": len(lat), "read_errors": sum(1 for c, _ in out["reads"] if c != 200),
            "read_429": sum(1 for c, _ in out["reads"] if c == 429), "read_p50_ms": q(lat, .5), "read_p95_ms": q(lat, .95),
            "sends": len(keys), "sends_failed": sum(1 for c, _, _ in out["sends"] if c != 200), "messages_saved": saved, "duplicates": saved - len(set(keys)),
            "send_p50_ms": q(sorted(x[1] for x in out["sends"]), .5), "send_p95_ms": q(sorted(x[1] for x in out["sends"]), .95),
            "structured": len(out["structured"]), "structured_failed": sum(1 for c, _ in out["structured"] if c != 200),
            "mean_rps": round(len(lat) / secs, 1)}


if __name__ == "__main__":
    res = [run(int(n)) for n in sys.argv[1:] or ["59"]]
    print(json.dumps(res, indent=1))
    DB.messages.delete_many({"text": "LOADTEST hello"})
