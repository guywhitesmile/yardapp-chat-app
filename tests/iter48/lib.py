# iter48 helpers: separate browser contexts per demo user on the PREVIEW url (Bearer JWT injected into /api calls)
import asyncio, os, subprocess, time, uuid
import requests
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
from pymongo import MongoClient

FE = "https://yardapp-stage--0wdaf3x7.preview.emergentagent.com"
B = FE + "/api"
DB = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
SHOTS = "/app/tests/iter48/shots"
os.makedirs(SHOTS, exist_ok=True)
WORK = "d1c23e60-0f74-4558-9b9d-213337745b52"
_jwt = {}


def jwt(key):
    if key not in _jwt:
        _jwt[key] = subprocess.check_output(["python", "/app/scripts/demo_token.py", key], cwd="/app").decode().strip()
    return _jwt[key]


def call(key, method, path, **kw):
    h = {"Authorization": "Bearer " + jwt(key)} if key != "admin" else {}
    return requests.request(method, B + path, headers=h, timeout=60, **kw)


async def ctx_for(browser, key, mobile=True):
    ctx = await browser.new_context(viewport={"width": 390, "height": 844} if mobile else {"width": 1920, "height": 1080})
    if key != "admin":
        tok = jwt(key)

        async def route(r):
            await r.continue_(headers={**r.request.headers, "authorization": "Bearer " + tok})
        await ctx.route(B + "/**", route)
    page = await ctx.new_page()
    page.on("pageerror", lambda e: print(f"PAGEERROR[{key}]: {e}", flush=True))
    return ctx, page


async def goto(page, path, wait=2500):
    await page.goto(FE + path, wait_until="load")
    await page.wait_for_timeout(wait)


async def has(page, text):
    try:
        return await page.evaluate("(t) => document.body.innerText.includes(t)", text)
    except Exception:
        return None


async def wait_text(page, text, t0, limit=60, gone=False):
    while time.time() - t0 < limit:
        h = await has(page, text)
        if h is not None and h != gone:
            return round(time.time() - t0, 1)
        await asyncio.sleep(0.4)
    return None
