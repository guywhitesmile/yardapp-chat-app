"""Fresh database retest of isolated browser interruptions, not a full repeated matrix."""
import asyncio
from playwright.async_api import async_playwright
from independent_browser import case,RESULT
from independent_admin_browser_recheck import main as admin

async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for k,o in [('farrier','Hind shoes'),('temperatures',37.8),('temperatures',38.2)]: await case(b,k,o)
        await b.close()
    await admin()
    print('Focused browser recheck:',sum(r['pass'] for r in RESULT),'/',len(RESULT),'passed')
    return 0 if all(r['pass'] for r in RESULT) else 1
if __name__=='__main__':raise SystemExit(asyncio.run(main()))

# Re-run after awaiting the controlled role checkbox's backend response.
