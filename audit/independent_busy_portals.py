
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go, req, day, reveal, TR
# Reuse busy-day fixture, without running its screenshot-only entrypoint.
fixture=Path(__file__).with_name("evidence_portal_design.py")
ns={"__file__":str(fixture),"__name__":"audit_fixture"}
exec(compile(fixture.read_text().split('if __name__ == "__main__":')[0].rsplit("asyncio.run(main())",1)[0],str(fixture),"exec"),ns)
OUT=Path("audit-busy-portals");OUT.mkdir(exist_ok=True)
async def run():
    ns["seed"]()
    failures=[]
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for kind,user in ns["PORTALS"]:
            c,p=await context(b,user)
            try:
                await go(p,"/")
                await p.get_by_test_id(kind+"-portal").wait_for(timeout=25000)
                if kind=="transport":
                    toggles=p.locator("[data-testid^=trip-toggle-]")
                else:
                    toggles=p.locator(f"[data-testid^={kind}-group-][data-testid$=-toggle]")
                await toggles.first.wait_for(timeout=20000)
                n=await toggles.count()
                if n>1:
                    assert await toggles.locator("xpath=self::*[@aria-expanded='false']").count()==n
                for i in range(n):
                    t=toggles.nth(i)
                    if await t.get_attribute("aria-expanded")=="false": await t.click()
                if kind!="transport":
                    rows=req(user,f"/api/portal/{kind}?date={day()}")["rows"]
                    for r in rows:
                        rid=r["row_id"]
                        el=p.get_by_test_id(f"{kind}-row-{rid}")
                        await el.wait_for(state="visible",timeout=10000)
                        for name in r["horses"]:
                            if name: assert name in await el.inner_text()
                    # Complete every outstanding job through the supplier UI, with distinct notes.
                    for r in rows:
                        if r.get("done") or r.get("moved_to") or r.get("state") in ("cancelled","confirmed_not_done"): continue
                        rid=r["row_id"];tid=f"{kind}-{rid}"
                        await reveal(p,f"{kind}-tick-{rid}")
                        note=p.get_by_test_id(tid+"-notes-input")
                        await note.fill("Independent busy day "+rid)
                        toggle=note.locator("xpath=ancestor::section[1]").locator("button[data-testid$=-toggle]")
                        await toggle.click();await toggle.click()
                        assert await note.input_value()=="Independent busy day "+rid
                        result=p.get_by_test_id(tid+"-result-input")
                        if await result.count(): await result.fill("Independent findings "+rid)
                        async with p.expect_response(lambda x:f"/portal/{kind}/done" in x.url and x.request.method=="POST",timeout=20000) as ev:
                            await p.get_by_test_id(f"{kind}-tick-{rid}").click()
                        assert (await ev.value).status==200
                        await p.get_by_test_id(f"{kind}-done-{rid}").wait_for(timeout=15000)
                        d=req(TR,"/api/dailies2?date="+day())
                        rr=[x for g in d["groups"].values() for x in g if x["row_id"]==rid]
                        assert len(rr)==1 and rr[0]["portal_done"]["notes"]=="Independent busy day "+rid
                for w in (360,390,430,820):
                    await p.set_viewport_size({"width":w,"height":900})
                    assert await p.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),f"{kind} horizontal overflow at {w}"
                    await p.screenshot(path=str(OUT/f"{kind}-{w}.png"),full_page=True)
                if kind=="vet":
                    await p.get_by_test_id("vet-tab-treatments").click()
                    ts=p.locator("[data-testid^=vet-med-toggle-]")
                    await ts.first.wait_for(timeout=20000)
                    assert await ts.count()>=3
                    assert await ts.locator("xpath=self::*[@aria-expanded='false']").count()==await ts.count()
                    for i in range(await ts.count()): await ts.nth(i).click()
                    await p.get_by_test_id("med-phase-peptizole_starters").click()
                    await p.wait_for_timeout(16000)
                    assert await p.get_by_test_id("vet-phase-list-peptizole_starters").is_visible()
                    assert await ts.locator("xpath=self::*[@aria-expanded='true']").count()==await ts.count()
                    assert not await p.locator("[data-testid^=med-tick-]:enabled:visible").count()
                    await p.screenshot(path=str(OUT/"vet-medications.png"),full_page=True)
                print("BUSY PORTAL PASS",kind,n,flush=True)
            except Exception as e:
                failures.append((kind,repr(e)))
                print("BUSY PORTAL FAIL",kind,repr(e),flush=True)
                await p.screenshot(path=str(OUT/f"{kind}-failure.png"),full_page=True)
            finally: await c.close()
        await b.close()
    assert not failures,failures
asyncio.run(run())
