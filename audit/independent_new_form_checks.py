"""Independent field visibility and newly changed form behavior, real phone browser on isolated data."""
import asyncio,sys
from playwright.async_api import async_playwright
from independent_browser import DB,OUT,RESULT,TR,context,horse,go,choose,pick,fill,req,day,record
from independent_screen_to_screen import daily,history,check
async def run(b,k,fields,opt=None):
    h=horse(); c,p=await context(b,TR)
    try:
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id']);await choose(p,k)
        if k!='going_racing':
            await pick(p,h)
            if opt is not None: await fill(p,k,opt)
        for f in fields:
            await check(k+' / visible '+f,p,lambda f=f:p.get_by_test_id(f).wait_for(state='visible',timeout=3000))
        await check(k+' / note button visible',p,lambda:p.get_by_test_id('structured-add-note').wait_for(state='visible',timeout=3000))
    except Exception as e: record(k+' form setup',False,repr(e)[:800])
    finally: await c.close()
async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for k,fields,opt in [
            ('oats_left',['leavers-amount','structured-temperature-input'],None),
            ('leavers',['leavers-amount','structured-temperature-input'],None),
            ('other_medication',['structured-field-product','structured-field-dose','structured-field-frequency','structured-date-start','structured-date-last'],None),
            ('bandages',['structured-field-location','structured-field-when','structured-field-frequency'], 'Poultice'),
            ('farrier',['structured-field-feet'],'Replace shoe'),
            ('clipping',['structured-field-sedation'],'Full'),
            ('trot_up',['structured-field-when'],None),
            ('vet_board',['structured-field-xray_of'],'X-ray'),
            ('going_racing',[],None)
        ]: await run(b,k,fields,opt)
        await b.close()
    print('FORM CHECKS',sum(x['pass'] for x in RESULT),'/',len(RESULT),flush=True)
    return 0 if all(x['pass'] for x in RESULT) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
