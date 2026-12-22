# Area D: everyday chat use between Henry and demo_barn_a (text, private chat, reply, edit, delete, photo/PDF/audio, multi-horse structured, offline queue)
import asyncio
import struct
import sys
import time
import zlib
sys.path.insert(0, "/app/tests/browser_sync")
from playwright.async_api import async_playwright  # noqa: E402
from sync_lib import DB, FE, call, cid, ctx_for, fresh_horse, goto, rec, structured, table, today, wait_text, SHOTS  # noqa: E402
from meds_sync import pick_date  # noqa: E402

TAG = f"D{int(time.time()) % 100000}"


def files():
    raw = b"".join(b"\x00" + b"\x80\x20\x20" * 8 for _ in range(8))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    open(f"/tmp/{TAG}_photo.png", "wb").write(png)
    pdf = b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
    open(f"/tmp/{TAG}_doc.pdf", "wb").write(pdf)
    open(f"/tmp/{TAG}_voice.webm", "wb").write(b"\x1aE\xdf\xa3" + b"\x00" * 200)


async def send_text(page, text):
    await page.fill('[data-testid="composer-input"]', text)
    await page.click('[data-testid="composer-send-btn"]')


async def menu(page, text):
    # target the message's own bubble (by DB id), not a reply-quote that repeats the same text
    m = DB.messages.find_one({"text": text}, sort=[("created_at", -1)])
    loc = page.locator(f'[data-testid="message-{m["id"]}"]') if m else page.get_by_text(text, exact=True).first
    await loc.get_by_text(text, exact=True).first.click(button="right")
    await page.wait_for_selector('[data-testid="message-menu"]', timeout=5000)


async def send_course_offline(page, kind, horse, start, last):
    """same UI steps as meds_sync.send_course but without waiting for a network response (offline)"""
    await page.click('[data-testid="structured-bar"]'); await page.wait_for_timeout(300)
    await page.fill('[data-testid="structured-type-search"]', kind); await page.wait_for_timeout(200)
    await page.click(f'[data-testid="structured-type-{kind.lower()}"]'); await page.wait_for_timeout(300)
    await page.fill('[data-testid="structured-horse-input"]', horse["name"]); await page.wait_for_timeout(400)
    await page.click(f'[data-testid="structured-horse-option-{horse["id"]}"]', timeout=8000)
    await pick_date(page, "structured-start-date", start)
    await pick_date(page, "structured-last-date", last)
    await page.click('[data-testid="structured-add-to-list"]'); await page.wait_for_timeout(300)
    await page.click('[data-testid="composer-send-btn"]')


async def main():
    files()
    T = today()
    work = cid("Work")
    async with async_playwright() as p:
        b = await p.chromium.launch()
        hc, henry = await ctx_for(b, "demo_trainer")
        bc, barn = await ctx_for(b, "demo_barn_a")
        try:
            await asyncio.gather(goto(henry, f"/chat/{work}"), goto(barn, f"/chat/{work}"))
            # 1 text
            t1 = f"AUDIT {TAG} hello group"
            await send_text(henry, t1); t0 = time.time()
            rec("D", "D1 group text reaches barn_a", (s := await wait_text(barn, t1, t0)) is not None, None, s)
            # 2 reply
            await menu(barn, t1)
            await barn.locator('[data-testid="message-menu"] [data-testid^="msg-reply-"]').first.click()
            r1 = f"AUDIT {TAG} reply from barn"
            await send_text(barn, r1); t0 = time.time()
            th = await wait_text(henry, r1, t0)
            quote = await henry.locator('[data-testid="msg-reply-quote"]').filter(has_text=t1).count()
            rec("D", "D2 reply shown to Henry with quote", th is not None and quote > 0, th, None, f"quote blocks={quote}")
            # 3 edit
            await menu(henry, t1)
            await henry.click('[data-testid="msg-edit"]')
            t1e = f"AUDIT {TAG} hello group EDITED"
            await henry.fill('[data-testid="composer-input"]', t1e)
            await henry.click('[data-testid="composer-send-btn"]'); t0 = time.time()
            s = await wait_text(barn, t1e, t0)
            rec("D", "D3 edit visible to barn_a", s is not None, None, s, f"'edited' marker={await barn.locator('[data-testid=msg-edited]').count() > 0}")
            # 4 delete for everyone
            await menu(henry, t1e)
            await henry.click('[data-testid="msg-delete"]')
            await henry.click('[data-testid="select-delete"]')  # delete opens selection mode first
            await henry.click('[data-testid="delete-everyone"]'); t0 = time.time()
            s = await wait_text(barn, t1e, t0, gone=True)
            quote_after = await barn.locator('[data-testid="msg-reply-quote"]').filter(has_text=t1e).count()
            rec("D", "D4 delete-for-everyone disappears for barn_a", s is not None, None, s, f"reply quote still showing deleted text={quote_after > 0}")
            # 5 photo + pdf
            for f, sel in ((f"/tmp/{TAG}_photo.png", "img"), (f"/tmp/{TAG}_doc.pdf", '[data-testid="msg-document"]')):
                n0 = await barn.locator(f'[data-testid="thread-messages"] {sel}').count()
                await henry.set_input_files('[data-testid="composer-file-input"]', f)
                await henry.wait_for_timeout(800)
                if await henry.locator('[data-testid="photo-preview"]').count():
                    await henry.click('[data-testid="photo-send"]')  # images open a WhatsApp-style preview first
                t0 = time.time(); s = None
                while time.time() - t0 < 40:
                    if await barn.locator(f'[data-testid="thread-messages"] {sel}').count() > n0:
                        s = round(time.time() - t0, 1); break
                    await asyncio.sleep(0.4)
                m = DB.messages.find_one({"channel_id": work, "author_id": "demo_trainer", "attachment_ids.0": {"$exists": True}}, sort=[("created_at", -1)])
                rec("D", f"D5 upload {f.split('_')[-1]} -> barn_a sees it", s is not None, None, s, f"last attachment msg kind={m and m.get('kind')}")
            await henry.screenshot(path=f"{SHOTS}/d_uploads.png")
            accept = await henry.get_attribute('[data-testid="composer-file-input"]', "accept")
            r = call("demo_trainer", "POST", f"/api/channels/{work}/voice", files={"file": ("v.webm", open(f"/tmp/{TAG}_voice.webm", "rb"), "audio/webm")}, data={"client_id": f"AUDIT_{TAG}_v"})
            rec("D", "D6 audio as voice note", "audio" in (accept or "") or r.status_code == 200,
                notes=f"file picker accept='{accept}' (no audio; voice only via hold-to-record mic); API /voice with tiny webm -> {r.status_code} {r.text[:80]}")
            # 7 private chat via UI
            await henry.click('[data-testid="page-back-btn"]')  # reload of '/' restores last thread by design (ya_last)
            await henry.click('[data-testid="chats-new-btn"]')
            await henry.click('[data-testid="new-chat-mode-direct"]')
            await henry.click('[data-testid="new-chat-person-demo_barn_a"]')
            await henry.click('[data-testid="new-chat-create"]')
            await henry.wait_for_selector('[data-testid="composer-input"]', timeout=15000)
            dm = henry.url.rsplit("/", 1)[-1]
            await goto(barn, f"/chat/{dm}")
            pt = f"AUDIT {TAG} private"
            await send_text(henry, pt); t0 = time.time()
            s = await wait_text(barn, pt, t0)
            others = DB.memberships.count_documents({"channel_id": dm})
            rec("D", "D7 private chat Henry<->barn_a", s is not None and others == 2, None, s, f"members={others}")
            # 8 structured multi-horse farrier
            hs = [fresh_horse("A") for _ in range(3)]
            r = structured("demo_trainer", "farrier", [{"horse_id": h["id"], "note": f"AUDIT {TAG} farrier", "values": {"activity": "Front shoes", "status": "Requested", "date": T}} for h in hs])
            msg = r.json()
            plans = [DB.plans.count_documents({"horse_id": h["id"]}) for h in hs]
            rows = []
            for _ in range(20):
                rows = [x for x in call("audit_farrier", "GET", f"/api/portal/farrier?date={T}").json()["rows"] if any(h["name"] in x["horses"] for h in hs)]
                if len(rows) >= 3:
                    break
                await asyncio.sleep(1)
            rec("D", "D8 3-horse farrier message: sender name + one record per horse", r.status_code == 200 and msg.get("author_name", "").startswith("Henry") and plans == [1, 1, 1] and len(rows) == 3,
                notes=f"author_name={msg.get('author_name')}; plans per horse={plans}; portal rows={len(rows)} horses/row={[x['horses'] for x in rows]}")
            if rows:
                d = call("audit_farrier", "POST", "/api/portal/farrier/done", json={"date": T, "row_id": rows[0]["row_id"], "done": True, "notes": f"AUDIT {TAG} done one"})
                after = [x for x in call("audit_farrier", "GET", f"/api/portal/farrier?date={T}").json()["rows"] if any(h["name"] in x["horses"] for h in hs)]
                st = [(x["horses"][0], bool(x.get("done"))) for x in after]
                rec("D", "D9 completing one horse leaves the other two open", d.status_code == 200 and sum(1 for _, v in st if v) == 1, notes=f"{st}")
            # 10 offline queue
            await goto(henry, f"/chat/{work}")
            # warm-up online: the horse register is only fetched when the structured panel first opens (kept in memory only)
            await henry.click('[data-testid="structured-bar"]'); await henry.wait_for_timeout(1500)
            if await henry.get_attribute('[data-testid="structured-bar"]', "aria-expanded") == "true":
                await henry.click('[data-testid="structured-bar"]'); await henry.wait_for_timeout(300)
            await hc.set_offline(True)
            o1, o2 = f"AUDIT {TAG} offline one", f"AUDIT {TAG} offline two"
            await send_text(henry, o1); await henry.wait_for_timeout(400)
            await send_text(henry, o2); await henry.wait_for_timeout(400)
            ho = fresh_horse("A")
            try:
                await send_course_offline(henry, "Antepsin", ho, T, T)
                srec = "sent"
            except Exception as e:
                srec = f"structured offline UI failed: {repr(e)[:80]}"
            await henry.wait_for_timeout(1000)
            ob = await henry.evaluate("JSON.parse(localStorage.getItem('ya_outbox')||'[]').map(i=>i.type+':'+(i.text||''))")
            await hc.set_offline(False)
            t0 = time.time()
            got = None
            while time.time() - t0 < 60:
                n = DB.messages.count_documents({"channel_id": work, "text": {"$in": [o1, o2]}})
                ns = DB.treatment_instructions.count_documents({"horse_id": ho["id"]})
                if n >= 2 and ns >= 1:
                    got = round(time.time() - t0, 1); break
                await asyncio.sleep(1)
            await asyncio.sleep(5)
            ms = list(DB.messages.find({"channel_id": work, "$or": [{"text": {"$in": [o1, o2]}}, {"kind": "structured", "structured.entries.horse_id": ho["id"]}]}, {"_id": 0, "text": 1, "created_at": 1, "kind": 1}).sort("created_at", 1))
            order = [m.get("text") or m["kind"] for m in ms]
            ok = order == [o1, o2, order[-1]] and len(ms) == 3 and order[-1] != o2
            rec("D", "D10 offline: 2 texts + 1 structured arrive exactly once, in order", ok and got is not None, got, await wait_text(barn, o2, time.time(), 20),
                notes=f"outbox while offline={ob}; {srec}; server order={order}")
        except Exception as e:
            rec("D", "EXCEPTION", False, notes=repr(e)[:300])
            await henry.screenshot(path=f"{SHOTS}/d_exc.png")
        await b.close()
    print(table())
    open("/app/tests/browser_sync/results_chats.md", "w").write(f"# Area D chats ({T}, tag {TAG})\n\n" + table() + "\n")

if __name__ == "__main__":
    asyncio.run(main())
