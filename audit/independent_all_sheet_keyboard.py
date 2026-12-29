"""Independent multi-horse field geometry checks with simulated keyboard. No production data."""
import asyncio, os, sys, re
from playwright.async_api import async_playwright
from independent_browser import DB,TR,context,horse,go,choose,fill,req,day
from independent_keyboard_sheets import KB
R=[]
def record(label,ok,detail):
    R.append(bool(ok)); print("PASS" if ok else "FAIL",label,str(detail)[:500],flush=True)
GEOM="""e=>{const v=window.visualViewport,r=e.getBoundingClientRect(),p=e.closest('[data-testid=structured-panel]').getBoundingClientRect(), f=document.querySelector('[data-testid=structured-sheet-actions]');const fr=f?.getBoundingClientRect();const hi=Math.min(v.offsetTop+v.height,p.bottom);const lo=Math.max(v.offsetTop,p.top);const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);const overlap=fr&&fr.width>0&&fr.height>0&&r.bottom>fr.top&&r.top<fr.bottom&&r.right>fr.left&&r.left<fr.right;return {ok:r.height>0&&r.top>=lo-2&&r.bottom<=hi+2&&!overlap&&(hit===e||e.contains(hit)),focus:document.activeElement===e,rect:[r.top,r.bottom],bounds:[lo,hi],overlap:!!overlap,keyboard:v.height,hit:hit?.getAttribute('data-testid')}}"""
async def measure(p,el,label,focus=True):
    await p.wait_for_timeout(650)
    g=await el.evaluate(GEOM)
    record(label,g['ok'] and (g['focus'] or not focus),g)
async def fields(p,label):
    sel='[data-testid=structured-panel] input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=button]), [data-testid=structured-panel] textarea'
    ids=await p.locator(sel).evaluate_all("(es)=>es.filter(e=>e.getBoundingClientRect().height>0&&!e.disabled&&e.type!=='date').map(e=>e.getAttribute('data-testid')).filter(Boolean)")
    for tid in dict.fromkeys(ids):
        if tid=='structured-horse-input': continue
        el=p.get_by_test_id(tid)
        if not await el.is_visible(): continue
        await el.click()
        await measure(p,el,label+' '+tid+' focus')
        old=await el.input_value()
        val='38.1' if 'temperature' in tid else '510' if 'kg' in tid else '2' if await el.get_attribute('type')=='number' else 'Audit note'
        await el.fill(val)
        await measure(p,el,label+' '+tid+' typing')
        await el.fill(old)
        await p.evaluate("document.activeElement.blur()")
        await p.wait_for_timeout(350)
async def case(b,k,opt,w,h,kbh,pan):
    horses=[horse() for _ in range(3)]
    c,p=await context(b,TR)
    label=f'{k}/{opt} {w}x{h} pan={pan}'
    try:
        await p.add_init_script(f'window.__kbh={kbh};'+KB)
        await p.set_viewport_size({'width':w,'height':h})
        await go(p,'/chat/'+DB.channels.find_one({'name':'Work'})['id'])
        await p.evaluate(f"window.__pan({str(pan).lower()})")
        await choose(p,k)
        for i in range(3):
            hx=horses[i]
            hp=p.get_by_test_id('structured-horse-input')
            await hp.click();await hp.press_sequentially(hx['name'],delay=15)
            await measure(p,hp,label+f' horse {i+1} search')
            choice=p.get_by_test_id('structured-horse-option-'+hx['id'])
            await choice.wait_for(timeout=10000)
            await measure(p,choice,label+f' horse {i+1} choice',False)
            await choice.click()
            await p.wait_for_timeout(700)
            if k=='temperatures':
                await measure(p,p.get_by_test_id('structured-temperature-input'),label+f' horse {i+1} automatic temperature focus')
            if k=='bandages':
                change=p.get_by_test_id('structured-panel').get_by_test_id('structured-change-type')
                v=p.get_by_test_id('structured-opt-type-'+re.sub(r'\W+','-',opt).lower())
                if not await v.is_visible() and await change.is_visible(): await change.click()
                if await v.get_attribute('aria-pressed')!='true': await v.click()
            else: await fill(p,k,opt)
            await fields(p,label+f' horse {i+1}')
            await p.evaluate("document.activeElement.blur()");await p.wait_for_timeout(400)
            if await p.get_by_test_id('structured-add-note').is_visible():
                await p.get_by_test_id('structured-add-note').click()
            note=p.get_by_test_id('structured-note-input')
            if await note.is_visible():
                await note.click();await note.fill('Audit note '+str(i))
                await measure(p,note,label+f' horse {i+1} note typing')
                await p.evaluate("document.activeElement.blur()");await p.wait_for_timeout(400)
            if i<2:
                await p.get_by_test_id('structured-add-another').click()
                await p.wait_for_timeout(400)
        record(label+' post enabled',await p.get_by_test_id('structured-post').is_enabled(),'three horses')
    except Exception as e:
        record(label+' setup/action',False,repr(e))
        await p.screenshot(path='/tmp/keyboard-fail-'+re.sub(r'[^a-zA-Z0-9]+','-',label)+'.png')
    finally: await c.close()
async def main():
    forms=req(TR,'/api/structured/types')['forms']
    opts=lambda f,k:next(x['options'] for x in forms[f]['fields'] if x['k']==k)
    cases=[('vet_board',v) for v in opts('vet_board','procedure')]+[('farrier',v) for v in opts('farrier','activity')]+[('clipping',v) for v in opts('clipping','clip')]+[('bandages',v) for v in opts('bandages','type')]+[('antibiotics',v) for v in ('Doxivet','Wondercef','Baytril')]+[('leavers','2'),('temperatures',38.1),('weights',510)]+[(k,None) for k in ('stomach_scope','chiropractor','physio','oats_left','peptizole','antepsin','other_medication','trot_up')]
    shard=int(os.environ['AUDIT_SHARD'][-1])
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for k,o in [x for x in cases if x[0]=='bandages'][shard::6]:
            for w,h,kbh,pan in [(375,667,291,True),(390,844,336,False)]:
                await case(b,k,o,w,h,kbh,pan)
        await b.close()
    print('ALL SHEET KEYBOARD CHECKS',sum(R),'/',len(R),flush=True)
    return 0 if R and all(R) else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
