# Area F: performance under mobile emulation (390x844, CPU 4x, ~Fast 3G) for dev (:3010) or production build (:3011)
import asyncio
import sys
import time
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import BE, cid  # noqa: E402

FE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3010"
LABEL = "prod build" if "3011" in FE else "dev server"
OUT = []
TARGET = {"warm": 300, "chat": 200, "nav": 300, "send": 100, "search": 100, "cold_cache": 1000}


def put(name, ms, target=None, note=""):
    v = "-" if ms is None else f"{ms:.0f}"
    verdict = "" if target is None or ms is None else ("OK" if ms <= target else "SLOW")
    OUT.append(f"| {name} | {v} | {target or '-'} | {verdict} | {note} |")
    print(OUT[-1], flush=True)


async def throttle(ctx, page):
    s = await ctx.new_cdp_session(page)
    await s.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    await s.send("Network.enable")
    await s.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150, "downloadThroughput": 1.6e6 / 8, "uploadThroughput": 750e3 / 8})
    return s


async def new_ctx(b, user):
    ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)

    async def route(r):
        await r.continue_(headers={**r.request.headers, "x-audit-user": user})
    await ctx.route(f"{BE}/**", route)
    return ctx


async def timed(page, action, pred, timeout=60000):
    t0 = time.perf_counter()
    await action()
    await page.wait_for_function(pred, polling="raf", timeout=timeout)
    return (time.perf_counter() - t0) * 1000


CHATS = "() => document.querySelectorAll('[data-testid^=chat-row-]').length > 0"
CONTENT = "() => document.querySelectorAll('[data-testid^=chat-row-], [data-testid=msg-time]').length > 0"


async def to_chats(page):
    if not await page.evaluate(CHATS):
        await page.click('[data-testid="page-back-btn"]')
    await page.wait_for_function(CHATS, timeout=60000)


async def main():
    work = cid("Work")
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await new_ctx(b, "demo_trainer")
        pg = await ctx.new_page(); await throttle(ctx, pg)
        try:
            put("first-ever open (empty storage) -> usable Chats", await timed(pg, lambda: pg.goto(FE + "/", wait_until="commit"), CHATS))
            await pg.wait_for_timeout(3000)
            # warm screens so the cache has them
            for path in ("/horses", "/dailies", f"/chat/{work}", "/"):
                await pg.goto(FE + path, wait_until="load"); await pg.wait_for_timeout(2500)
            # cold launch with retained cache: new page in same context
            p2 = await ctx.new_page(); await throttle(ctx, p2)
            live = {}
            p2.on("response", lambda r: live.setdefault("t", time.perf_counter()) if "/api/channels" in r.url and r.request.method == "GET" else None)
            t0 = time.perf_counter()
            await p2.goto(FE + "/", wait_until="commit")
            await p2.wait_for_function(CONTENT, polling="raf", timeout=60000)
            landed = p2.url.replace(FE, "")
            t_fmc = (time.perf_counter() - t0) * 1000
            for _ in range(200):
                if "t" in live:
                    break
                await asyncio.sleep(0.05)
            put("cold launch w/ cache -> first meaningful content", t_fmc, TARGET["cold_cache"], f"app reopens last screen: {landed}")
            put("cold launch w/ cache -> live data (/api/channels response)", ((live.get("t") or time.perf_counter()) - t0) * 1000, None)
            await pg.close()
            pg = p2
            await pg.wait_for_timeout(2000)
            await to_chats(pg); await pg.wait_for_timeout(1500)
            # warm resume
            seen = {}
            pg.on("response", lambda r: seen.setdefault("t", time.perf_counter()) if "/api/" in r.url else None)
            await pg.evaluate("Object.defineProperty(document,'visibilityState',{value:'hidden',configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
            await pg.wait_for_timeout(1000)
            seen.clear()
            t0 = time.perf_counter()
            await pg.evaluate("Object.defineProperty(document,'visibilityState',{value:'visible',configurable:true});document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'))")
            vis = await pg.evaluate(CHATS)
            await pg.wait_for_timeout(4000)
            put("warm resume (hidden->visible): content visible", 0 if vis else None, TARGET["warm"], "list never blanked")
            put("warm resume: first refresh API response", ((seen["t"] - t0) * 1000) if "t" in seen else None, TARGET["warm"], "" if "t" in seen else "no refetch within 4 s")
            # open existing chat
            ms = await timed(pg, lambda: pg.click('[data-testid="chat-row-work"]'), "() => document.querySelector('[data-testid=composer-input]') && document.querySelectorAll('[data-testid=thread-messages] [data-testid=msg-time]').length > 0")
            put("open existing chat (Work) -> messages + composer", ms, TARGET["chat"])
            # local send
            await pg.fill('[data-testid="composer-input"]', f"AUDIT_F perf {int(time.time())}")
            txt = await pg.input_value('[data-testid="composer-input"]')
            ms = await timed(pg, lambda: pg.click('[data-testid="composer-send-btn"]'), f"() => [...document.querySelectorAll('[data-testid=thread-messages] *')].some(e => e.childElementCount === 0 && e.textContent === {txt!r})")
            put("send text -> appears locally", ms, TARGET["send"])
            # structured category search
            await pg.click('[data-testid="structured-bar"]'); await pg.wait_for_selector('[data-testid="structured-type-search"]')
            await pg.fill('[data-testid="structured-type-search"]', "anteps")
            await pg.wait_for_timeout(500)
            await pg.fill('[data-testid="structured-type-search"]', "")
            await pg.wait_for_timeout(500)
            ms = await timed(pg, lambda: pg.type('[data-testid="structured-type-search"]', "f", delay=0), "() => document.querySelectorAll('[data-testid=structured-type-list] [data-testid^=structured-type-]').length > 0 && !document.querySelector('[data-testid=structured-type-peptizole]')")
            put("structured category search keystroke -> filtered", ms, TARGET["search"])
            await pg.keyboard.press("Escape")
            # navigation
            await pg.goto(FE + "/", wait_until="load"); await pg.wait_for_function(CONTENT, timeout=60000); await to_chats(pg); await pg.wait_for_timeout(1500)
            ms = await timed(pg, lambda: pg.click('[data-testid="nav-horses"]'), "() => document.querySelectorAll('[data-testid^=horse-row-]').length > 0")
            put("nav Chats -> Horses (rows shown)", ms, TARGET["nav"])
            n0 = await pg.locator('[data-testid^="horse-row-"]').count()
            await pg.fill('[data-testid="horse-search-input"]', "Glencair")
            await pg.wait_for_timeout(800)
            n1 = await pg.locator('[data-testid^="horse-row-"]').count()
            ms = await timed(pg, lambda: pg.type('[data-testid="horse-search-input"]', "n H", delay=0), f"() => document.querySelectorAll('[data-testid^=horse-row-]').length !== {n1}")
            put("horse search keystrokes -> filtered list", ms, TARGET["search"], f"rows {n0}->{n1}->{await pg.locator('[data-testid^=horse-row-]').count()}")
            ms = await timed(pg, lambda: pg.click('[data-testid="nav-dailies"]'), "() => !!document.querySelector('[data-testid=dailies-heading]')")
            put("nav Horses -> Dailies (heading)", ms, TARGET["nav"])
            ms = await timed(pg, lambda: pg.click('[data-testid="nav-chats"]'), CHATS)
            put("nav Dailies -> Chats (list)", ms, TARGET["nav"])
            # offline launch with cache
            await ctx.set_offline(True)
            p3 = await ctx.new_page()
            try:
                t0 = time.perf_counter()
                await p3.goto(FE + "/", wait_until="commit", timeout=15000)
                await p3.wait_for_function(CONTENT, polling="raf", timeout=15000)
                put("offline launch with cache -> Chats list", (time.perf_counter() - t0) * 1000, TARGET["cold_cache"])
            except Exception as e:
                put("offline launch with cache", None, TARGET["cold_cache"], f"FAILED: {str(e).splitlines()[0][:90]}")
            await ctx.set_offline(False)
        except Exception as e:
            put("EXCEPTION", None, None, repr(e)[:200])
            for i, x in enumerate(ctx.pages):
                await x.screenshot(path=f"/app/audit/screenshots/perf_exc_{i}.png")
                print("PAGE", i, x.url, (await x.evaluate("document.body.innerText"))[:300].replace(chr(10), ' | '))
        await ctx.close()
        for user, tid, name in (("audit_visiting_vet", "vet-portal", "open vet portal (first open)"), ("audit_driver", "transport-portal", "open transport portal (first open)")):
            c = await new_ctx(b, user); q = await c.new_page(); await throttle(c, q)
            try:
                put(name, await timed(q, lambda: q.goto(FE + "/", wait_until="commit"), f"() => !!document.querySelector('[data-testid={tid}]')"))
                q2 = await c.new_page(); await throttle(c, q2)
                put(name.replace("first open", "cached reopen"), await timed(q2, lambda: q2.goto(FE + "/", wait_until="commit"), f"() => !!document.querySelector('[data-testid={tid}]')"), TARGET["cold_cache"])
            except Exception as e:
                put(name, None, None, repr(e)[:150])
            await c.close()
        await b.close()
    hdr = f"\n## {LABEL} ({FE}) — 390x844, CPU 4x, latency 150 ms, 1.6 Mbps / 750 kbps\n\n| measurement | ms | target | verdict | notes |\n|---|---|---|---|---|\n"
    open("/app/tests/browser_sync/results_performance.md", "a").write(hdr + "\n".join(OUT) + "\n")

if __name__ == "__main__":
    asyncio.run(main())
