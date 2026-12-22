# Area F addendum: horse search keystroke -> correct filtered list (server-side search per keystroke), throttled
import asyncio, sys, time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright
from perf import new_ctx, throttle  # noqa


async def main():
    out = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for fe in ("http://localhost:3010", "http://localhost:3011"):
            ctx = await new_ctx(b, "demo_trainer"); pg = await ctx.new_page(); await throttle(ctx, pg)
            await pg.goto(fe + "/horses", wait_until="load")
            await pg.wait_for_function("() => document.querySelectorAll('[data-testid^=horse-row-]').length > 50", timeout=60000)
            await pg.fill('[data-testid="horse-search-input"]', "Glencairn Har"); await pg.wait_for_timeout(3000)
            await pg.fill('[data-testid="horse-search-input"]', "Glencairn Ha"); await pg.wait_for_timeout(3000)
            blank = []
            t0 = time.perf_counter()
            await pg.type('[data-testid="horse-search-input"]', "r", delay=0)
            while time.perf_counter() - t0 < 10:
                n = await pg.locator('[data-testid^="horse-row-"]').count()
                blank.append(n)
                txt = await pg.evaluate("[...document.querySelectorAll('[data-testid^=horse-row-]')].map(e=>e.innerText.split('\\n')[0]).join(',')")
                if n == 1 and "Glencairn Harbour" in txt:
                    break
            ms = (time.perf_counter() - t0) * 1000
            out.append(f"| horse search keystroke -> correct list ({'prod' if '3011' in fe else 'dev'}) | {ms:.0f} | 100 | {'OK' if ms <= 100 else 'SLOW'} | server-side query per keystroke; row counts seen while waiting: {sorted(set(blank))} |")
            print(out[-1])
            await ctx.close()
        await b.close()
    open("/app/tests/browser_sync/results_performance.md", "a").write("\n### addendum\n\n| measurement | ms | target | verdict | notes |\n|---|---|---|---|---|\n" + "\n".join(out) + "\n")

asyncio.run(main())
