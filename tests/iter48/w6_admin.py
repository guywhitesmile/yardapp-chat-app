# iter48 W6: Personnel admin regression (filters, bulk approve, Groups & roles, role matrix portal roles locked)
import asyncio, sys
sys.path.insert(0, "/app/tests/iter48")
from playwright.async_api import async_playwright
from lib import DB, SHOTS, ctx_for, goto, call, jwt

ids = DB.config.find_one({"key": "demo_accounts"})["value"]
R, HS = ids["racing"], ids["hs"]


async def main():
    for k in ("racing", "hs", "admin_demo"):
        call(k, "GET", "/me")
    DB.users.update_one({"user_id": ids["admin_demo"]}, {"$set": {"role": "admin", "extra_roles": []}})
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c, pg = await ctx_for(b, "admin_demo", mobile=False)
        try:
            await goto(pg, "/admin", 4000)
            for k in ("all", "pending", "active", "revoked"):
                await pg.click(f'[data-testid="people-filter-{k}"]'); await pg.wait_for_timeout(300)
                print("filter", k, await pg.inner_text(f'[data-testid="people-filter-{k}"]'), "rows", await pg.locator('[data-testid^="user-row-"]').count())
            await pg.click('[data-testid="people-filter-pending"]'); await pg.wait_for_timeout(300)
            await pg.check(f'[data-testid="user-select-{R}"]'); await pg.check(f'[data-testid="user-select-{HS}"]')
            await pg.select_option('[data-testid="bulk-role"]', "yard_staff")
            await pg.click('[data-testid="bulk-apply"]'); await pg.wait_for_timeout(2500)
            print("bulk ->", [DB.users.find_one({"user_id": u})["role"] for u in (R, HS)])
            await pg.click('[data-testid="people-filter-active"]'); await pg.wait_for_timeout(300)
            await pg.click(f'[data-testid="user-groups-btn-{R}"]'); await pg.wait_for_timeout(500)
            print("groups&roles open:", await pg.locator(f'[data-testid="user-extra-{R}"]').count(), "| groups:", await pg.locator(f'[data-testid^="user-group-{R}-"]').count())
            await pg.click(f'[data-testid="user-extra-{R}-racing_office"]'); await pg.wait_for_timeout(1500)
            print("extra_roles saved:", DB.users.find_one({"user_id": R}).get("extra_roles"))
            await pg.screenshot(path=f"{SHOTS}/w6_users.jpg", quality=40)
            await pg.click('[data-testid="admin-tab-roles"]'); await pg.wait_for_timeout(1500)
            tot = await pg.locator('[data-testid^="matrix-"][type="checkbox"]').count()
            for r in ("visiting_vet", "farrier", "clipper", "driver", "yard_staff"):
                loc = pg.locator(f'[data-testid^="matrix-{r}-"]')
                n = await loc.count(); dis = sum([await loc.nth(i).is_disabled() for i in range(n)])
                print(f"matrix {r}: {dis}/{n} disabled")
            print("matrix total checkboxes", tot)
            await pg.screenshot(path=f"{SHOTS}/w6_matrix.jpg", quality=40)
        except Exception as e:
            print("ERROR", e); await pg.screenshot(path=f"{SHOTS}/w6_err.jpg", quality=40)
        await b.close()
    for u in (R, HS):
        print("reset", call("admin_demo", "PATCH", f"/users/{u}/role", json={"role": "pending", "extra_roles": []}).status_code)
    DB.users.update_one({"user_id": ids["admin_demo"]}, {"$set": {"role": "pending", "extra_roles": []}})

asyncio.run(main())
