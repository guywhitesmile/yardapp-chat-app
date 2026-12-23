# iter48 W8: a saved screen copy is dropped when the server answers 404 (horse gone) and never shown
import asyncio, json
from playwright.async_api import async_playwright
from lib import ctx_for, goto, SHOTS
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); c, pg = await ctx_for(b, "trainer")
        await goto(pg, "/", 4000)
        keys = await pg.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('ya_cache:/horses/')).slice(0,3)")
        print("existing horse cache keys sample:", keys)
        await pg.evaluate("""() => localStorage.setItem('ya_cache:/horses/TEST_gone', JSON.stringify({at: Date.now(), data: {id:'TEST_gone', name:'TEST_Ghost horse', status:'active', treatments:[], administrations:[], timeline:[], vet:[], plans:[]}}))""")
        await goto(pg, "/horses/TEST_gone", 300)
        early = "TEST_Ghost" in await pg.evaluate("document.body.innerText")
        await pg.wait_for_timeout(4000)
        late = "TEST_Ghost" in await pg.evaluate("document.body.innerText")
        left = await pg.evaluate("Object.keys(localStorage).filter(k => k.includes('TEST_gone'))")
        print("ghost shown early:", early, "| after 404:", late, "| keys left:", left, "|", (await pg.evaluate("document.body.innerText"))[:200].replace("\n", " | "))
        await pg.screenshot(path=f"{SHOTS}/w8.jpg", quality=40)
        await b.close()
asyncio.run(main())
