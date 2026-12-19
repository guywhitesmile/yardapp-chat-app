# shared harness for browser_automation scripts (exec'd inside the script): /api -> :8002 routing, latency/abort control, frame analysis
import asyncio, random, re, json, datetime as _dt
EXP = json.load(open("/tmp/meds_expected.json"))
LABEL = {f"{_dt.date.fromisoformat(d):%A}, {_dt.date.fromisoformat(d).day} {_dt.date.fromisoformat(d):%B}": d for d in EXP}
cfg = {"delay": (0, 0), "abort": None, "abort_delay": 0, "delay_re": None, "log": []}

async def handler(route):
    req = route.request
    url = req.url
    i = url.index("/api/")
    target = "http://localhost:8002" + url[i:]
    if cfg["abort"] and re.search(cfg["abort"], url):
        if cfg["abort_delay"]:
            await asyncio.sleep(cfg["abort_delay"] / 1000)
        try:
            await route.abort()
        except Exception:
            pass
        return
    lo, hi = cfg["delay"]
    if hi and (not cfg["delay_re"] or re.search(cfg["delay_re"], url)):
        await asyncio.sleep(random.uniform(lo, hi) / 1000)
    headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "authorization")}
    try:
        resp = await route.fetch(url=target, headers=headers)
        await route.fulfill(response=resp)
    except Exception:
        try:
            await route.abort()
        except Exception:
            pass


def label_date(s):
    m = re.search(r"date=([A-Za-z]+, \d+ [A-Za-z]+)(Today|Earlier day|Planned)", s)
    return LABEL.get(m.group(1)) if m else None


def analyse(frs, tag, phase=None, overrides=None):
    """flags wrong-day / blank frames on the treatments overview or a phase page; returns list of problems"""
    overrides = overrides or {}
    probs = []
    for idx, (t, s) in enumerate(frs):
        nxt = frs[idx + 1][0] if idx + 1 < len(frs) else None
        dur = (nxt - t) if nxt else None
        d = label_date(s)
        if "pg=daily-category-treatments " in s and phase is None:
            m = re.search(r"O:ov=(\w+),phases=\d+,counts=([\dD,\-]*)", s)
            ov, counts = m.group(1), m.group(2)
            spin = "spin=true" in s
            if ov == "true" and d:
                exp = overrides.get(d, EXP[d]["pills"])
                if counts != exp:
                    probs.append(f"{tag} WRONG t={t} dur={dur} date={d} counts={counts} expected={exp}")
            elif ov == "false" and not spin:
                probs.append(f"{tag} BLANK t={t} dur={dur} date={d}")
            elif spin:
                probs.append(f"{tag} SPIN t={t} dur={dur} date={d}")
        if phase and f"pg=daily-category-treatments-{phase}" in s:
            m = re.search(r"P:rows=(\d+),names=([^,]*),status=(.*),empty=(\w+) date", s)
            rows, names, empty = int(m.group(1)), m.group(2), m.group(4)
            spin = "spin=true" in s
            if d and rows:
                exp = EXP[d]["names"].get(phase, "")
                if names != exp:
                    probs.append(f"{tag} WRONG t={t} dur={dur} date={d} names={names} expected={exp}")
            elif d and empty == "true" and EXP[d]["names"].get(phase):
                probs.append(f"{tag} WRONG-EMPTY t={t} dur={dur} date={d}")
            elif not rows and empty == "false":
                probs.append(f"{tag} {'SPIN' if spin else 'BLANK'} t={t} dur={dur} date={d}")
    return probs
