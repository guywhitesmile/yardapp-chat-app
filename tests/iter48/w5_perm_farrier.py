# iter48 W5: permission reduction while session open (mePoll 60s / visibility) + farrier completion -> not chargeable
import asyncio, json, time, sys
sys.path.insert(0, "/app/tests/iter48")
from playwright.async_api import async_playwright
from lib import DB, SHOTS, ctx_for, goto, call

H = json.load(open("/tmp/iter48_horses.json"))
ids = DB.config.find_one({"key": "demo_accounts"})["value"]
STAFF, VET = ids["staff_a"], ids["vet"]
KEYS = "() => Object.keys(localStorage).filter(k => /^ya_(snap|cache|last)/.test(k))"


async def wait_reload(pg, limit):
    await pg.evaluate("window.__mark = 1")
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            if await pg.evaluate("window.__mark") is None:
                return round(time.time() - t0, 1)
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return None


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        sc, staff = await ctx_for(b, "staff_a")
        await goto(staff, "/dailies", 3000)
        await goto(staff, f"/horses/{H['TEST_Iter48 Alpha']}?s=medication", 3000)
        await goto(staff, "/dailies/c/treatments", 4000)
        k0 = await staff.evaluate(KEYS)
        print("cached keys before:", len(k0), k0[:8], "| role", json.loads(await staff.evaluate("localStorage.getItem('ya_me')"))["role"])
        # 1) 60s poll path
        r = call("admin", "PATCH", f"/users/{STAFF}/role", json={"role": "yard_staff"}); print("demote", r.status_code)
        tr = await wait_reload(staff, 75)
        await staff.wait_for_timeout(3000)
        k1 = await staff.evaluate(KEYS)
        me = json.loads(await staff.evaluate("localStorage.getItem('ya_me')") or "{}")
        print("POLL reload after", tr, "s | role now", me.get("role"), "| url", staff.url, "| cached keys after:", len(k1), k1[:8])
        await staff.screenshot(path=f"{SHOTS}/w5_after_demote.jpg", quality=40)
        # 2) visibility path
        r = call("admin", "PATCH", f"/users/{STAFF}/role", json={"role": "barn_manager"}); print("restore", r.status_code)
        await staff.wait_for_timeout(500)
        await staff.evaluate("window.__mark = 1")
        t0 = time.time()
        await staff.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        tv = None
        while time.time() - t0 < 15:
            try:
                if await staff.evaluate("window.__mark") is None:
                    tv = round(time.time() - t0, 1); break
            except Exception:
                pass
            await asyncio.sleep(0.3)
        await staff.wait_for_timeout(2500)
        print("VISIBILITY reload after", tv, "s | role now", json.loads(await staff.evaluate("localStorage.getItem('ya_me')") or "{}").get("role"))
        # 3) farrier completion
        r = call("admin", "PATCH", f"/users/{VET}/role", json={"role": "farrier"}); print("vet->farrier", r.status_code)
        fc, far = await ctx_for(b, "vet")
        await goto(far, "/portal/farrier", 4000)
        row = far.locator('[data-testid^="farrier-row-"]', has_text="TEST_Iter48 Alpha").first
        await row.wait_for(timeout=15000)
        rid = (await row.get_attribute("data-testid"))[len("farrier-row-"):]
        await far.click(f'[data-testid="farrier-tick-{rid}"]'); await far.wait_for_timeout(2500)
        print("farrier row:", (await row.inner_text()).replace("\n", " | "))
        await far.screenshot(path=f"{SHOTS}/w5_farrier.jpg", quality=40)
        ac, acc = await ctx_for(b, "admin")
        await goto(acc, "/accounts/day", 4000)
        t = await acc.evaluate("document.body.innerText")
        i = t.find("Farr")
        print("ACCOUNTS farrier:", t[i - 5:i + 200].replace("\n", " | ") if i >= 0 else "no farrier section", "| total", (await acc.inner_text('[data-testid="acct-day-total"]')).replace("\n", " "))
        cc = list(DB.charge_candidates.find({"horse_id": H["TEST_Iter48 Alpha"]}, {"_id": 0, "category": 1, "kind": 1, "amount": 1, "price": 1, "chargeable": 1, "status": 1}))
        print("charge_candidates Alpha:", cc)
        await b.close()

asyncio.run(main())
