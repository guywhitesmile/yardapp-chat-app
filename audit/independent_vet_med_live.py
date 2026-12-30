
import asyncio
from playwright.async_api import async_playwright
from independent_browser import DB,TR,context,go,req,day
from datetime import date,timedelta
import uuid
async def main():
    admin=DB.users.find_one({"role":"admin","active":True})["user_id"]
    h=req(admin,"/api/horses",method="post",json={"name":"AUDIT live vet medicine "+uuid.uuid4().hex[:6],"barn_id":"A"})
    work=DB.channels.find_one({"name":"Work"})["id"]
    req(TR,f"/api/channels/{work}/structured",method="post",json={"client_id":"AUDIT_"+uuid.uuid4().hex,"type":"peptizole","entries":[{"horse_id":h["id"],"start_date":day(),"last_date":(date.fromisoformat(day())+timedelta(days=2)).isoformat()}]})
    r=next(r for s in req(TR,"/api/meds/day?date="+day())["sections"] for r in s["rows"] if r["horse"]["id"]==h["id"])
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        vc,v=await context(b,"audit_visiting_vet");bc,barn=await context(b,"demo_barn_a")
        await go(v,"/");await v.get_by_test_id("vet-tab-treatments").click()
        toggle=v.get_by_test_id("vet-med-toggle-peptizole");await toggle.wait_for()
        if await toggle.get_attribute("aria-expanded")=="false": await toggle.click()
        await v.get_by_test_id("med-phase-peptizole_starters").click()
        row=v.get_by_test_id("vet-phase-list-peptizole_starters")
        await row.get_by_text(h["name"],exact=True).wait_for()
        assert "Due today" in await row.inner_text()
        await go(barn,"/dailies/c/treatments/peptizole_starters")
        await barn.get_by_test_id("med-tubes-"+r["row_key"]).click()
        async with barn.expect_response(lambda x:"/meds/confirm" in x.url and x.request.method=="POST") as ev:
            await barn.get_by_test_id("med-tick-"+r["row_key"]).click()
        assert (await ev.value).status==200
        await row.get_by_text("Given 2 tubes",exact=False).first.wait_for(timeout=40000)
        assert await toggle.get_attribute("aria-expanded")=="true"
        assert not await v.locator("[data-testid^=med-tick-]:enabled:visible").count()
        acc=req(TR,"/api/accounts/day?date="+day())
        assert h["name"] in str(acc)
        print("PASS live medication confirmation, vet read-only update, card retained, Accounts")
        await b.close()
asyncio.run(main())
