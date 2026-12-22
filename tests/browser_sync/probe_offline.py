# Probe: is the service worker registered/controlling on the prod build, and what an offline relaunch shows
import asyncio, sys
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright
from perf import new_ctx  # noqa

FE = "http://localhost:3011"


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await new_ctx(b, "demo_trainer")
        pg = await ctx.new_page()
        await pg.goto(FE + "/", wait_until="load"); await pg.wait_for_timeout(6000)
        await pg.reload(wait_until="load"); await pg.wait_for_timeout(4000)
        info = await pg.evaluate("async () => { const r = await navigator.serviceWorker?.getRegistrations?.(); return {regs: (r||[]).map(x => x.active && x.active.scriptURL), controlled: !!navigator.serviceWorker?.controller} }")
        print("SW", info, "ctx.service_workers", [w.url for w in ctx.service_workers])
        await ctx.set_offline(True)
        q = await ctx.new_page()
        try:
            import time
            t0 = time.perf_counter()
            await q.goto(FE + "/", wait_until="commit", timeout=15000)
            await q.wait_for_function("() => document.querySelectorAll('[data-testid^=chat-row-], [data-testid=msg-time]').length > 0", polling="raf", timeout=15000)
            print("OFFLINE LAUNCH ms (no CPU/net throttle; SW-controlled):", round((time.perf_counter() - t0) * 1000))
            await q.wait_for_timeout(3000)
            print("OFFLINE PAGE:", (await q.evaluate("document.body.innerText"))[:300].replace("\n", " | "))
            await q.screenshot(path="/app/audit/screenshots/offline_launch.png")
        except Exception as e:
            print("OFFLINE goto failed:", str(e).splitlines()[0])
        await b.close()

asyncio.run(main())
