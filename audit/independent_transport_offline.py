"""Browser transport offline replay, fictional database only."""
import asyncio
from playwright.async_api import async_playwright
from pathlib import Path
exec(compile(Path(__file__).with_name('evidence_transport_workflow.py').read_text().rsplit('raise SystemExit',1)[0], 'transport_fixtures', 'exec'))
async def run():
    c,hs,t=seed("OFFLINE-IND",1,A)
    h=hs[0];tid=t["id"]
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        cx,p=await context(b,A)
        await go(p,"/")
        await p.get_by_test_id("transport-portal").wait_for(timeout=25000)
        await p.get_by_test_id(f"trip-horse-tick-{h['id']}").wait_for()
        await cx.set_offline(True)
        await p.get_by_test_id(f"trip-horse-tick-{h['id']}").click()
        await p.get_by_test_id(f"trip-waiting-{tid}").wait_for(timeout=15000)
        assert not DB.events.find_one({"type":"transport.travelled","horse_ids":h["id"]})
        await cx.set_offline(False)
        for i in range(60):
            if DB.events.count_documents({"type":"transport.travelled","horse_ids":h["id"]})==1: break
            await p.wait_for_timeout(1000)
        assert DB.events.count_documents({"type":"transport.travelled","horse_ids":h["id"]})==1
        await p.get_by_test_id(f"trip-waiting-{tid}").wait_for(state="hidden",timeout=20000)
        await p.get_by_test_id(f"trip-complete-{tid}").click()
        await p.get_by_test_id(f"trip-completed-{tid}").wait_for(timeout=20000)
        rows=[x for s in req("demo_trainer",f"/api/accounts/day?date={day()}")["sections"] if s["key"]=="racing_transport" for x in s["trips"] if x["id"]==f"trip:{tid}"]
        assert len(rows)==1
        print("PASS offline horse tick replay, UI completion, one Accounts row",flush=True)
        await cx.close();await b.close()
if __name__=="__main__":asyncio.run(run())
