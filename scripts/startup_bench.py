"""Startup benchmark: records the reopen of YardApp frame by frame (Chrome screencast) and measures
time to meaningful content (first frame that already looks like the final screen), time to interaction
(the app is live and tappable), and blank or flickering frames along the way.

  python scripts/startup_bench.py [label]      -> prints a JSON summary and saves frames to /tmp/bench_<label>/
"""
import asyncio, base64, io, json, os, sys, time
from playwright.async_api import async_playwright
from PIL import Image, ImageChops, ImageStat

URL = os.environ.get("BENCH_URL") or [l.split("=", 1)[1].strip() for l in open("/app/frontend/.env") if l.startswith("REACT_APP_BACKEND_URL")][0]
# the moment the live app is on screen and tappable: React has drawn the page, no loading indicator, no saved copy on top
LIVE = """(() => { const t0 = performance.now(); const tick = () => { const r = document.getElementById('root'); const el = r && r.firstElementChild;
  const live = el && Object.keys(el).some((k) => k.startsWith('__react')) && !document.getElementById('ya-snap') && !r.querySelector('[role=status]') && r.textContent.trim().length > 20;
  if (live) { window.__live = performance.now(); } else requestAnimationFrame(tick); }; requestAnimationFrame(tick); })();"""
LABEL = (sys.argv[1:] or ["run"])[0]
OUT = f"/tmp/bench_{LABEL}"
VIEW = {"width": 390, "height": 844}


def img(b):
    return Image.open(io.BytesIO(base64.b64decode(b))).convert("L").resize((98, 211))


def blank(im):
    return ImageStat.Stat(im).stddev[0] < 6  # a single flat colour: white, cream or green screen


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


async def record(ctx, path, net=None, offline=False, label=""):
    page = await ctx.new_page()
    await page.set_viewport_size(VIEW)
    cdp = await ctx.new_cdp_session(page)
    await cdp.send("Emulation.setCPUThrottlingRate", {"rate": int(os.environ.get("BENCH_CPU", "6"))})  # roughly a phone's speed
    if net:
        await cdp.send("Network.enable")
        await cdp.send("Network.emulateNetworkConditions", {"offline": False, **net})
    if offline:
        await ctx.set_offline(True)
    frames = []
    cdp.on("Page.screencastFrame", lambda f: (frames.append((f["metadata"]["timestamp"], f["data"])),
                                              asyncio.ensure_future(cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]}))))
    await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 40, "everyNthFrame": 1})
    t0 = time.time()
    try:
        await page.goto(URL + path, wait_until="commit", timeout=30000)
    except Exception as e:
        print("goto", label, e, file=sys.stderr)
    await page.wait_for_timeout(6000)
    ready = await page.evaluate("window.__live || null")
    final_path = await page.evaluate("location.pathname")
    await cdp.send("Page.stopScreencast")
    if offline:
        await ctx.set_offline(False)
    nav0 = await page.evaluate("performance.timeOrigin") / 1000
    await page.close()
    os.makedirs(f"{OUT}/{label}", exist_ok=True)
    ims = [(ts - nav0) * 1000 for ts, _ in frames], [img(d) for _, d in frames]
    for i, (ts, d) in enumerate(frames[:80]):
        open(f"{OUT}/{label}/{i:03d}_{int((ts - nav0) * 1000)}ms.jpg", "wb").write(base64.b64decode(d))
    times, pics = ims
    final = pics[-1] if pics else None
    first_content = next((t for t, p in zip(times, pics) if not blank(p)), None)
    meaningful = next((t for t, p in zip(times, pics) if diff(p, final) < 8), None)
    seen, flicker = False, 0
    for p in pics:
        if not blank(p):
            seen = True
        elif seen:
            flicker += 1  # a blank frame after content was already on screen
    jumps = sum(1 for a, b in zip(pics, pics[1:]) if diff(a, b) > 25 and diff(b, final) > 8)
    return {"case": label, "frames": len(pics), "first_content_ms": round(first_content) if first_content is not None else None,
            "meaningful_ms": round(meaningful) if meaningful is not None else None, "interactive_ms": round(ready) if ready else None,
            "blank_frames_before_content": sum(1 for t, p in zip(times, pics) if blank(p) and (first_content is None or t < first_content)),
            "blank_after_content": flicker, "big_jumps": jumps, "opened_on": final_path, "wall_s": round(time.time() - t0, 1)}


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport=VIEW, service_workers="allow")
        await ctx.add_init_script(LIVE)
        page = await ctx.new_page()
        await page.goto(URL + "/", wait_until="networkidle")
        await page.wait_for_timeout(5000)  # service worker installs and caches the app
        await page.click('[data-testid="chat-row-work"]')
        await page.wait_for_timeout(6000)
        chat = await page.evaluate("location.pathname")
        await page.close()  # closing the app on the chat
        if os.environ.get("BENCH_DEPLOY"):  # a new version goes live while the app is closed
            f = os.environ["BENCH_DEPLOY"]
            open(f, "a").write(f"\n<!-- deploy {time.time()} -->\n")
        res = [await record(ctx, "/", label="reopen_start_url"),
               await record(ctx, chat, label="reopen_chat_url"),
               await record(ctx, "/", net={"latency": 1500, "downloadThroughput": 50000, "uploadThroughput": 20000}, label="slow_network"),
               await record(ctx, "/", offline=True, label="offline")]
        print(json.dumps({"label": LABEL, "chat": chat, "results": res}, indent=1))
        await b.close()

asyncio.run(main())
