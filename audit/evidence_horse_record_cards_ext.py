"""Extended checks (testing agent, iteration 63): horse profile record cards — portal outcomes, reschedule lifecycle lines,
treatments-form courses, counts vs card totals, lone/several open state (all closed), vet portal grouping unchanged. Fictional yardapp_audit data. Exits 1 if any check fails."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import D, structured, today
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, post, tick, rows
from test_independent_post_corrections import outcome

OUT = Path(__file__).parent / "evidence-horse-record-cards"
OUT.mkdir(exist_ok=True)
R = []
VET = "audit_visiting_vet"


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info, flush=True)


def s(kind, h, v=None, **top):
    e = {"horse_id": h["id"], **({"values": v} if v is not None else {}), **top}
    r = json_ok(structured(TRAINER, kind, [e]))
    assert all(x["status"] == "saved" for x in r["structured"]["entries"]), r
    return r


async def toggles(p, sec):
    await p.locator("#root").get_by_test_id(f"horse-view-{sec}").wait_for(timeout=20000); await p.wait_for_timeout(1500)
    loc = p.locator("#root [data-testid^=rec-card-][data-testid$=-toggle]")
    out = {}
    for i in range(await loc.count()):
        t = loc.nth(i)
        out[(await t.inner_text()).split("\n")[0]] = {"text": (await t.inner_text()).replace("\n", " | "), "exp": await t.get_attribute("aria-expanded"),
                                                    "tid": (await t.get_attribute("data-testid"))[:-7]}
    return out


async def body(p, tid):
    t = p.get_by_test_id(f"{tid}-toggle")
    if await t.get_attribute("aria-expanded") != "true":
        await t.click(); await p.wait_for_timeout(300)
    return (await p.get_by_test_id(f"{tid}-body").inner_text()).replace("\n", " | ")


async def total(p, cards):
    return sum([int(await p.get_by_test_id(f"{c['tid']}-count").inner_text()) for c in cards.values()])


async def sec_count(p, key):
    t = (await p.get_by_test_id(f"horse-section-{key}").inner_text()).split("\n")
    nums = [x for x in t if x.strip().isdigit()]
    return int(nums[-1]) if nums else 0


async def main():
    h = new_horse(); lone = new_horse()
    # veterinary
    post("vet_board", h, {"procedure": "Bloods"})
    post("vet_board", h, {"procedure": "X-ray", "xray_of": "TEST left fore"})
    s("vet_board", h, {"procedure": "X-ray", "xray_of": "TEST right hind", "status": "Requested", "date": D(-10)})
    post("stomach_scope", h, {"mode": "Request scope"})
    vr = rows("vet", VET, h["id"])
    print("vet rows", [(r.get("procedure"), r.get("title")) for r in vr])
    bl = next(r for r in vr if "Bloods" in (r.get("procedure") or r.get("title") or ""))
    json_ok(tick("vet", VET, bl, result="TEST_findings bloods clear"))
    sc = next((r for r in vr if "scope" in ((r.get("procedure") or "") + (r.get("title") or "")).lower()), None)
    if sc: json_ok(tick("vet", VET, sc, result="TEST_scope grade 1"))
    # services
    post("farrier", h, {"activity": "Full set"})
    fr, = rows("farrier", "audit_farrier", h["id"])
    json_ok(outcome(fr["op_id"], user="audit_farrier", action="reschedule", new_date=D(2), reason="TEST_lame"))
    post("clipping", h, {"clip": "Trace"}); cr, = rows("clipping", "audit_clipper", h["id"]); json_ok(tick("clipping", "audit_clipper", cr))
    post("chiropractor", h, {}); ch, = rows("chiropractor", "audit_chiropractor", h["id"]); json_ok(tick("chiropractor", "audit_chiropractor", ch, result="TEST_chiro back sore"))
    post("physio", h, {}); ph, = rows("physio", "audit_physio", h["id"]); json_ok(tick("physio", "audit_physio", ph, result="TEST_physio ok"))
    # treatments form (MedChecklist courses) + other medication
    s("antepsin", h, start_date=D(-1), last_date=D(3))
    s("peptizole", h, start_date=D(-12), last_date=D(-6))
    s("peptizole", h, start_date=D(4), last_date=D(8))
    s("antibiotics", h, start_date=D(-2), last_date=D(2), product="Wondercef")
    s("other_medication", h, {"product": "Antepsin", "start": D(-30), "last": D(-25), "status": "Instructed"})
    # lone horse: one vet record only
    s("vet_board", lone, {"procedure": "Scope", "status": "Requested", "date": D(-2)})

    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        c, p = await context(b, TRAINER)
        for w in (390, 820):
            await p.set_viewport_size({"width": w, "height": 900})
            await go(p, f"/horses/{h['id']}"); await p.get_by_test_id("horse-section-veterinary").wait_for(timeout=20000); await p.wait_for_timeout(1500)
            n = {k: await sec_count(p, k) for k in ("veterinary", "care", "medication")}
            # veterinary
            await go(p, f"/horses/{h['id']}?s=veterinary"); v = await toggles(p, "veterinary")
            check(f"{w} vet cards", {"Bloods", "X-ray"} <= set(v), str({k: x["text"] for k, x in v.items()}))
            check(f"{w} vet several cards start closed", all(x["exp"] == "false" for x in v.values()))
            bb = await body(p, "rec-card-bloods")
            check(f"{w} vet Bloods findings inside card", "TEST_findings bloods clear" in bb, bb[:200])
            check(f"{w} vet Bloods no duplicate Requested row", bb.count("Bloods") <= 2 and "Requested" not in bb, bb[:200])
            xb = await body(p, "rec-card-x-ray")
            check(f"{w} vet X-ray card has both records", v.get("X-ray", {}).get("text", "").find("2 records") >= 0, xb[:250])
            if sc:
                sk = next((k for k in v if "scope" in k.lower()), None)
                sb = await body(p, v[sk]["tid"]) if sk else ""
                check(f"{w} vet scope result inside card", "TEST_scope grade 1" in sb, f"{sk}: {sb[:200]}")
            check(f"{w} vet no 'From the chats'", await p.get_by_text("From the chats", exact=True).count() == 0)
            tv = await total(p, v); check(f"{w} vet section count == card totals", tv == n["veterinary"], f"cards {tv} section {n['veterinary']}")
            await p.screenshot(path=str(OUT / f"ext-vet-{w}.png"))
            # services
            await go(p, f"/horses/{h['id']}?s=care"); v = await toggles(p, "care")
            check(f"{w} services cards", {"Farrier", "Clipping", "Chiropractor", "Physio"} <= set(v), str({k: x["text"] for k, x in v.items()}))
            fb = await body(p, "rec-card-farrier")
            check(f"{w} farrier reschedule lifecycle line inside card", "Rescheduled" in fb and "TEST_lame" in fb, fb[:250])
            cb = await body(p, "rec-card-clipping"); check(f"{w} clipping done inside card", "Done" in cb, cb[:200])
            hb = await body(p, "rec-card-chiropractor"); check(f"{w} chiro findings inside card", "TEST_chiro back sore" in hb, hb[:200])
            pb = await body(p, "rec-card-physio"); check(f"{w} physio findings inside card", "TEST_physio ok" in pb, pb[:200])
            check(f"{w} services no 'From the chats'", await p.get_by_text("From the chats", exact=True).count() == 0)
            tc = await total(p, v); check(f"{w} care section count == card totals", tc == n["care"], f"cards {tc} section {n['care']}")
            await p.screenshot(path=str(OUT / f"ext-services-{w}.png"))
            # medication
            await go(p, f"/horses/{h['id']}?s=medication"); v = await toggles(p, "medication")
            names = list(v)
            print("med cards", {k: x["text"] for k, x in v.items()})
            check(f"{w} meds running cards first", set(names[:2]) == {"Antepsin", "Wondercef"} or set(names[:2]) <= {"Antepsin", "Antibiotics", "Wondercef"}, str(names))
            check(f"{w} meds Running flag", "Running" in v.get("Antepsin", {}).get("text", ""))
            check(f"{w} meds Peptizole upcoming flag (no running course)", "Upcoming" in v.get("Peptizole", {}).get("text", "") and "2 records" in v.get("Peptizole", {}).get("text", ""), v.get("Peptizole", {}).get("text"))
            ab = await body(p, "rec-card-antepsin")
            check(f"{w} meds Antepsin card holds course + other_medication", "2 records" in v.get("Antepsin", {}).get("text", ""), v.get("Antepsin", {}).get("text"))
            check(f"{w} meds MedRow Start/Last day + pill", "Start" in ab and "Last day" in ab, ab[:300])
            pbody = await body(p, "rec-card-peptizole")
            # current design (user request): each course folds its day list under "Dose <start> to <last>" with "n/total confirmed"
            check(f"{w} meds past course log collapsed under its Dose line", f"Dose {dmy(D(-12))} to {dmy(D(-6))}" in pbody and "0/7 confirmed" in pbody
                  and await p.locator("[data-testid^=course-day-]").count() == 0, pbody[:300])
            tm = await total(p, v); check(f"{w} med section count == card totals", tm == n["medication"], f"cards {tm} section {n['medication']}")
            await p.screenshot(path=str(OUT / f"ext-meds-{w}.png"))
            check(f"{w} no sideways scroll", await p.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"))
            # other sections untouched
            await go(p, f"/horses/{h['id']}?s=health"); await p.locator("#root").get_by_test_id("horse-view-health").wait_for(timeout=20000); await p.wait_for_timeout(800)
            check(f"{w} health has no rec-cards", await p.locator("[data-testid^=rec-card-]").count() == 0)
            # every vet card starts closed, a lone card too (user request); the record is there once opened
            await go(p, f"/horses/{lone['id']}?s=veterinary"); v = await toggles(p, "veterinary")
            check(f"{w} lone card starts closed", len(v) == 1 and list(v.values())[0]["exp"] == "false", str(v))
            lb = await body(p, list(v.values())[0]["tid"]) if v else ""
            check(f"{w} lone card opens to its record", "Scope" in lb and "Instruction" in lb, lb[:200])
        await c.close()
        # vet portal grouping unchanged
        c, p = await context(b, VET)
        await go(p, "/portal/vet"); await p.wait_for_timeout(4000)
        g = await p.locator("[data-testid^=vet-group-][data-testid$=-toggle]").all_inner_texts()
        print("vet portal groups", [x.replace("\n", " | ") for x in g])
        check("vet portal grouped by procedure", any(x.startswith("Bloods") for x in g) and any(x.startswith("X-ray") for x in g), str(g))
        await p.screenshot(path=str(OUT / "ext-vet-portal.png"))
        await c.close(); await b.close()
    print(f"EXT HORSE RECORD CARD CHECKS {sum(R)} / {len(R)}")
    return 0 if R and all(R) else 1


def dmy(iso):
    y, m, d = iso[:10].split("-")
    return f"{int(d)}/{int(m)}/{y}"

raise SystemExit(asyncio.run(main()))
