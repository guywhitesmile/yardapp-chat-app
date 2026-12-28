"""Tap "Edited" on an edited structured message to see every version, who sent or changed it, and when. Fictional yardapp_audit data."""
import asyncio
import uuid
from pathlib import Path
from playwright.async_api import async_playwright
from independent_browser import context, go
from test_journeys import call, structured, today, cid
from test_independent_portal_matrix import new_horse, json_ok, TRAINER, STAFF

OUT = Path(__file__).parent / "evidence-edit-history"
OUT.mkdir(exist_ok=True)
R = []


def check(n, ok, info=""):
    R.append(ok); print("PASS" if ok else "FAIL", n, info)


async def main():
    a, b = new_horse(), new_horse()
    v = lambda h, p: {'horse_id': h['id'], 'values': {'procedure': p, 'status': 'Requested', 'date': today()}}
    m = json_ok(structured(STAFF, 'vet_board', [v(a, 'Bloods')]))
    json_ok(call(TRAINER, 'PUT', f"/api/messages/{m['id']}/structured", json={'client_id': str(uuid.uuid4()), 'type': 'vet_board', 'entries': [v(a, 'X-ray'), v(b, 'Bloods')]}))
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        for w, hgt in ((390, 664), (820, 1000)):
            c, p = await context(br, TRAINER)
            await p.set_viewport_size({"width": w, "height": hgt})
            await go(p, f"/chat/{cid('Work')}"); await p.wait_for_timeout(3500)
            tag = p.get_by_test_id("msg-structured-edited").last
            await tag.click(); await p.wait_for_timeout(1500)
            check(f"{w}px menu did not open", await p.get_by_test_id("message-menu").count() == 0)
            sh = p.get_by_test_id("edits-sheet")
            check(f"{w}px history sheet opens", await sh.count() == 1)
            cur = await p.get_by_test_id("edits-version-1-who").inner_text()
            org = await p.get_by_test_id("edits-version-0-who").inner_text()
            check(f"{w}px current version named", cur.startswith("Current") and "changed by" in cur, cur)
            check(f"{w}px original sender named", org.startswith("Original") and "sent by" in org and org != cur, org)
            t0 = await p.get_by_test_id("edits-version-0").inner_text(); t1 = await p.get_by_test_id("edits-version-1").inner_text()
            check(f"{w}px versions show what it said", "Bloods" in t0 and "X-ray" not in t0 and "X-ray" in t1 and b['name'] in t1)
            await p.screenshot(path=str(OUT / f"history-{w}.png"))
            await p.get_by_test_id("edits-sheet-close").click(); await p.wait_for_timeout(400)
            check(f"{w}px closes", await p.get_by_test_id("edits-sheet").count() == 0)
            await c.close()
        await br.close()
    print(f"EDIT HISTORY CHECKS {sum(R)} / {len(R)}")

asyncio.run(main())
raise SystemExit(0 if R and all(R) else 1)  # any failed check fails the suite
