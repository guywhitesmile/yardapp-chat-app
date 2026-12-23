# iter48 W4: bottom sheet regression - Temperatures 2 horses (edit/remove), draft after close+reload, offline post -> delivered once; Farrier/Clipping/Going Racing render
import asyncio, json, time, sys
sys.path.insert(0, "/app/tests/iter48")
from playwright.async_api import async_playwright
from lib import DB, WORK, SHOTS, ctx_for, goto, has
from w1_vet import open_type, pick_horse

H = json.load(open("/tmp/iter48_horses.json"))
A, Bv, C = H["TEST_Iter48 Alpha"], H["TEST_Iter48 Bravo"], H["TEST_Iter48 Charlie"]


async def entries(pg):
    return [x.replace("\n", " ") for x in await pg.locator('[data-testid^="structured-entry-"][data-testid$="0"], [data-testid="structured-entry-list"] > * [data-testid^="structured-entry-"]').all_inner_texts()]


async def elist(pg):
    return (await pg.inner_text('[data-testid="structured-entry-list"]')).replace("\n", " | ") if await pg.locator('[data-testid="structured-entry-list"]').count() else None


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx, pg = await ctx_for(b, "admin")
        await goto(pg, f"/chat/{WORK}", 3500)
        try:
            ms = await open_type(pg, "temperatures", "Temp")
            print("temps sheet ms", ms)
            await pick_horse(pg, A, "TEST_Iter48 Alpha"); await pg.fill('[data-testid="structured-temperature-input"]', "38.1")
            await pg.click('[data-testid="structured-add-another"]'); await pg.wait_for_timeout(300)
            await pick_horse(pg, Bv, "TEST_Iter48 Bravo"); await pg.fill('[data-testid="structured-temperature-input"]', "39.4")
            await pg.click('[data-testid="structured-add-another"]'); await pg.wait_for_timeout(300)
            await pick_horse(pg, C, "TEST_Iter48 Charlie"); await pg.fill('[data-testid="structured-temperature-input"]', "37.2")
            await pg.click('[data-testid="structured-add-another"]'); await pg.wait_for_timeout(300)
            print("list(3):", await elist(pg))
            await pg.click('[data-testid="structured-entry-remove-2"]'); await pg.wait_for_timeout(200)
            print("after remove:", await elist(pg))
            await pg.click('[data-testid="structured-entry-edit-0"]'); await pg.wait_for_timeout(300)
            print("edit loads value:", await pg.input_value('[data-testid="structured-temperature-input"]'))
            await pg.fill('[data-testid="structured-temperature-input"]', "38.3")
            print("after edit (before re-add):", await elist(pg))
            await pg.screenshot(path=f"{SHOTS}/w4_temps.jpg", quality=40)
            await pg.click('[data-testid="structured-sheet-close"]'); await pg.wait_for_timeout(500)
            print("resume after close:", await pg.inner_text('[data-testid="structured-resume"]') if await pg.locator('[data-testid="structured-resume"]').count() else None)
            await pg.reload(wait_until="load"); await pg.wait_for_timeout(4000)
            rs = pg.locator('[data-testid="structured-resume"]')
            print("resume after reload:", await rs.inner_text() if await rs.count() else None)
            await rs.click(); await pg.wait_for_selector('[data-testid="structured-sheet"]')
            await pg.wait_for_timeout(400)
            print("reopened list:", await elist(pg), "| form temp:", await pg.input_value('[data-testid="structured-temperature-input"]') if await pg.locator('[data-testid="structured-temperature-input"]').count() else None)
            before = DB.messages.count_documents({"structured.type": "temperatures", "structured.entries.horse_id": A})
            await ctx.set_offline(True)
            await pg.click('[data-testid="structured-post"]'); await pg.wait_for_timeout(2500)
            body = await pg.evaluate("document.body.innerText")
            print("offline: sheet open?", await pg.locator('[data-testid="structured-sheet"]').count(), "| pending markers:", [w for w in ("Waiting", "pending", "Sending", "Not sent", "offline", "Offline") if w in body])
            await pg.screenshot(path=f"{SHOTS}/w4_offline.jpg", quality=40)
            print("DB while offline:", DB.messages.count_documents({"structured.type": "temperatures", "structured.entries.horse_id": A}) - before)
            await ctx.set_offline(False)
            t0 = time.time()
            while time.time() - t0 < 40 and DB.messages.count_documents({"structured.type": "temperatures", "structured.entries.horse_id": A}) - before < 1:
                await asyncio.sleep(0.5)
            print("delivered after", round(time.time() - t0, 1), "s")
            await pg.wait_for_timeout(8000)
            m = list(DB.messages.find({"structured.type": "temperatures", "structured.entries.horse_id": A}, {"_id": 0, "id": 1, "text": 1, "structured.entries": 1}))
            print("server messages for Alpha temps:", len(m) - before, [x["text"] for x in m][-2:])
            print("measurements:", [(x.get("horse_id")[:6], x.get("value")) for x in DB.measurements.find({"horse_id": {"$in": [A, Bv, C]}}, {"_id": 0})])
            body = await pg.evaluate("document.body.innerText")
            print("UI bubble count with 'TEST_Iter48 Alpha — 38.3':", body.count("TEST_Iter48 Alpha — 38.3"), "| 38.1 present:", "38.1" in body)
            await pg.screenshot(path=f"{SHOTS}/w4_delivered.jpg", quality=40)
            # Farrier (posted, used for farrier completion), Clipping/Going racing render
            ms = await open_type(pg, "farrier", "Farr"); print("farrier sheet ms", ms)
            await pick_horse(pg, A, "TEST_Iter48 Alpha")
            await pg.click('[data-testid="structured-opt-activity-full-set"]'); await pg.click('[data-testid="structured-opt-status-requested"]')
            print("farrier hint:", await pg.locator('[data-testid="structured-missing-hint"]').all_inner_texts())
            async with pg.expect_response(lambda r: "/structured" in r.url and r.request.method == "POST", timeout=20000) as ri:
                await pg.click('[data-testid="structured-post"]')
            print("farrier post", (await ri.value).status)
            await pg.wait_for_timeout(800)
            for key, srch in (("clipping", "Clip"), ("going_racing", "Going")):
                ms = await open_type(pg, key, srch)
                txt = (await pg.inner_text('[data-testid="structured-sheet"]')).replace("\n", " | ")
                print(key, "sheet ms", ms, "|", txt[:300])
                await pg.screenshot(path=f"{SHOTS}/w4_{key}.jpg", quality=40)
                await pg.click('[data-testid="structured-sheet-close"]'); await pg.wait_for_timeout(400)
                print("  resume bar after close with no horse:", await pg.locator('[data-testid="structured-resume"]').count())
        except Exception as e:
            print("ERROR", e); await pg.screenshot(path=f"{SHOTS}/w4_err.jpg", quality=40)
        await b.close()

asyncio.run(main())
