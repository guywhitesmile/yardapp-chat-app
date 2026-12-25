"""Independent Accounts UI assertions; use existing fictional fixtures, never live data."""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
# Reuse fixture creation only, not the existing acceptance assertions.
exec(compile(Path(__file__).with_name("evidence_accounts_redesign.py").read_text().rsplit("raise SystemExit",1)[0], "accounts_fixture", "exec"))
async def verify():
    t=seed()
    payload=req(TR, f"/api/accounts/day?date={t}")
    secs={s["key"]:s for s in payload["sections"]}
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for width in (360,390,430):
            c,p=await ctx(b,TR,width)
            await p.goto(FE+f"/accounts/day?date={t}")
            await p.get_by_test_id("acct-day-total").wait_for(timeout=20000)
            for k in ("treatments","veterinary","clipping","chiropractor","physio","racing_transport"):
                await p.get_by_test_id("acct-toggle-"+k).click()
            def money(v): return "€"+format(v or 0,".2f")
            check(f"{width} exact daily total",money(payload["total"]) in await p.get_by_test_id("acct-day-total").inner_text())
            for i,t0 in enumerate(secs["racing_transport"]["trips"]):
                r=p.get_by_test_id(f"acct-trip-{i}")
                txt=await r.inner_text()
                check(f"{width} trip {i}: destination / horse count / kind", t0["racecourse"] in txt and f'{len(t0["horses"])} horse' in txt and ("Custom Trip" if t0["kind"]=="custom" else "Racing") in txt)
                check(f"{width} trip {i}: price status", (money(t0["amount"]) if t0.get("amount") is not None else "Price to be set") in txt)
                missing=any((h.get("owner_status") or {}).get("warning") for h in t0["horses"])
                if missing:
                    check(f"{width} trip {i}: owner warning visible BEFORE opening sheet", "Owner to check" in txt or "No owner" in txt)
                await r.click()
                dlg=p.get_by_test_id("acct-trip-sheet")
                await dlg.wait_for()
                body=await dlg.inner_text()
                check(f"{width} trip {i}: all horse names and weights",all(h["name"] in body and (not h.get("weight_kg") or f'{h["weight_kg"]:g} kg' in body) for h in t0["horses"]))
                check(f"{width} trip {i}: owner details",all((not (h.get("hri_owner") or {}).get("name") or h["hri_owner"]["name"] in body) and (not (h.get("owner_status") or {}).get("warning") or h["owner_status"]["warning"] in body) for h in t0["horses"]))
                check(f"{width} trip {i}: no repetitive pricing banner","Price to be set" not in body)
                await dlg.get_by_role("button",name="Close").click()
            for k in ("veterinary","clipping","chiropractor","physio"):
                for i,j in enumerate(secs[k]["jobs"]):
                    r=p.get_by_test_id(f"acct-{k}-{i}")
                    txt=await r.inner_text()
                    check(f"{width} {k} {i}: row name/procedure",j["horses"][0] in txt and j["title"] in txt)
                    await r.click()
                    dlg=p.get_by_test_id("acct-job-sheet")
                    await dlg.wait_for()
                    body=await dlg.inner_text()
                    check(f"{width} {k} {i}: sheet data",all(str(v) in body for v in [j["title"],*j["horses"],j.get("by"),j.get("result"),j.get("notes")] if v))
                    await dlg.get_by_role("button",name="Close").click()
            for x,h in enumerate(secs["treatments"]["horses"]):
                for y,it in enumerate(h["items"]):
                    r=p.get_by_test_id(f"acct-med-{x}-{y}")
                    txt=await r.inner_text()
                    check(f"{width} dose {x}-{y}: exact charge and medication",all(s in txt for s in (h["horse"]["name"],it["label"],money(it["amount"]))))
                    await r.click()
                    dlg=p.get_by_test_id("acct-med-sheet")
                    await dlg.wait_for()
                    body=await dlg.inner_text()
                    check(f"{width} dose {x}-{y}: detail data",all(s in body for s in (h["horse"]["name"],it["label"],money(it["amount"]),it["by"] or "")))
                    await dlg.get_by_role("button",name="Close").click()
            await c.close()
        await b.close()
    print("INDEPENDENT ACCOUNTS",sum(CHECKS),"/",len(CHECKS),flush=True)
    return 0 if all(CHECKS) else 1
raise SystemExit(asyncio.run(verify()))
