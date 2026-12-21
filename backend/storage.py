import os
import asyncio

import requests

STORAGE_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
STORAGE_URL = STORAGE_BASE.rstrip("/") + "/objstore/api/v1/storage"
APP_NAME = "yardapp"
_key = None


def init_storage(force: bool = False):
    global _key
    if LOCAL_DIR:
        return "local"
    if _key and not force:
        return _key
    resp = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": os.environ.get("EMERGENT_LLM_KEY")}, timeout=30)
    resp.raise_for_status()
    _key = resp.json()["storage_key"]
    return _key


def _put(path, data, ct):
    for attempt in (0, 1):
        r = requests.put(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": init_storage(attempt == 1), "Content-Type": ct}, data=data, timeout=120)
        if r.status_code == 404 and attempt == 0:
            continue
        r.raise_for_status()
        return r.json()


def _get(path):
    for attempt in (0, 1):
        r = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": init_storage(attempt == 1)}, timeout=60)
        if r.status_code == 404 and attempt == 0:
            continue
        r.raise_for_status()
        return r.content


async def put_bytes(path: str, data: bytes, ct: str) -> str:
    if LOCAL_DIR:
        return await asyncio.to_thread(_local_put, f"{APP_NAME}/{path}", data)
    return (await asyncio.to_thread(_put, f"{APP_NAME}/{path}", data, ct))["path"]


async def get_bytes(storage_path: str) -> bytes:
    if LOCAL_DIR:
        return await asyncio.to_thread(lambda: open(_local(storage_path), "rb").read())
    return await asyncio.to_thread(_get, storage_path)


# independent GitHub test runner only: files kept on the runner's temporary disk instead of Emergent object storage
LOCAL_DIR = (os.environ.get("LOCAL_STORAGE_DIR") or "").strip()


def _local(p: str) -> str:
    full = os.path.realpath(os.path.join(LOCAL_DIR, p))
    if not full.startswith(os.path.realpath(LOCAL_DIR) + os.sep):
        raise ValueError("bad storage path")
    return full


def _local_put(p: str, data: bytes) -> str:
    os.makedirs(os.path.dirname(_local(p)), exist_ok=True)
    with open(_local(p), "wb") as f:
        f.write(data)
    return p
