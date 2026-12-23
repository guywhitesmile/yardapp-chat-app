"""Test administration and principal screens using real phone UI and fictional audit identities."""
import asyncio, json, uuid, requests
from playwright.async_api import async_playwright
from independent_browser import DB, BE, FE, TR, STAFF, OUT, context, go, req, record, horse

async def main():
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        admin=DB.users.find_one({'role':'admin','active':True})['user_id']
        c,p=await context(b,admin)
        try:
            await go(p,'/admin'); await p.get_by_test_id('admin-page').wait_for(timeout=20000)
            for tab in ('users','roles','hri','staff','health','config','audit','demo'):
                try:
                    await p.get_by_test_id('admin-tab-'+tab).click();await p.wait_for_timeout(800)
                    assert await p.get_by_test_id('admin-page').is_visible()
                    if tab=='roles':await p.get_by_test_id('role-matrix').wait_for(timeout=10000)
                    if tab=='hri':await p.get_by_test_id('hri-auto-sync-status').wait_for(timeout=10000)
                    if tab=='staff':await p.get_by_test_id('wiw-status').wait_for(timeout=10000)
                    if tab=='health':await p.get_by_test_id('health-card').wait_for(timeout=10000)
                    await p.screenshot(path=str(OUT/f'admin-{tab}.png'));record('Admin tab '+tab,True)
                except Exception as e: record('Admin tab '+tab,False,repr(e)[:500])
            # Create fictional pending identities only in audit DB; exercise real approval and revocation controls.
            template=DB.users.find_one({'user_id':'audit_pending'},{'_id':0})
            ids=[]
            for i in range(2):
                uid='audit_pending_'+uuid.uuid4().hex; ids.append(uid)
                DB.users.insert_one({**template,'id':uid,'user_id':uid,'name':'Audit new staff '+str(i),'email':uid+'@example.invalid','active':True})
            tc,t=await context(b,TR);await go(t,'/admin');await t.get_by_test_id('people-filter-pending').click(timeout=15000)
            for u in ids:await t.get_by_test_id('user-select-'+u).check()
            await t.get_by_test_id('bulk-role').select_option('yard_staff')
            work=DB.channels.find_one({'name':'Work'})['id'];await t.get_by_test_id('bulk-group-'+work).check()
            async with t.expect_response(lambda r:r.url.endswith('/users/bulk') and r.request.method=='POST') as rv:await t.get_by_test_id('bulk-apply').click()
            assert (await rv.value).status==200
            assert all(DB.users.find_one({'user_id':u})['role']=='yard_staff' for u in ids)
            assert all(DB.memberships.find_one({'channel_id':work,'user_id':u}) for u in ids)
            record('Trainer bulk approves two separate new staff and adds to Work',True)
            await t.get_by_test_id('people-filter-active').click();await t.get_by_test_id('user-groups-btn-'+ids[0]).click()
            secondary=t.get_by_test_id('user-extra-'+ids[0]+'-driver')
            if await secondary.count():
                async with t.expect_response(lambda r:r.url.endswith('/users/'+ids[0]+'/role') and r.request.method=='PATCH') as change: await secondary.click()
                changed=await change.value; assert changed.status==200, await changed.text()
                await t.wait_for_timeout(1000); assert await secondary.is_checked()
                assert 'driver' in DB.users.find_one({'user_id':ids[0]}).get('extra_roles',[]);record('Trainer assigns secondary role',True)
            else:record('Trainer assigns secondary role',False,'driver checkbox absent')
            async with t.expect_response(lambda r:r.url.endswith('/users/'+ids[0]) and r.request.method=='PATCH') as change: await t.get_by_test_id('user-active-'+ids[0]).click()
            changed=await change.value; assert changed.status==200, await changed.text()
            await t.wait_for_timeout(700)
            assert DB.users.find_one({'user_id':ids[0]})['active']==False
            assert requests.get(BE+'/api/channels',headers={'X-Audit-User':ids[0]}).status_code in (401,403)
            await t.get_by_test_id('people-filter-revoked').click()
            async with t.expect_response(lambda r:r.url.endswith('/users/'+ids[0]) and r.request.method=='PATCH') as change: await t.get_by_test_id('user-active-'+ids[0]).click()
            changed=await change.value; assert changed.status==200, await changed.text()
            await t.wait_for_timeout(700)
            assert DB.users.find_one({'user_id':ids[0]})['active']==True
            record('Trainer revoke and restore',True);await tc.close()
        except Exception as e:record('Admin actions',False,repr(e)[:500]);await p.screenshot(path=str(OUT/'admin-error.png'))
        finally:await c.close()
        for path in ('/','/dailies','/horses','/accounts/day','/you','/dailies/attention','/racing','/services','/treatments','/imports'):
            c,p=await context(b,TR)
            try:
                await go(p,path);await p.wait_for_timeout(2000);txt=await p.locator('body').inner_text();assert len(txt.strip())>50 and 'Opening YardApp' not in txt
                await p.screenshot(path=str(OUT/('view-'+path.replace('/','_')+'.png')));record('Main view '+path,True)
            except Exception as e:record('Main view '+path,False,repr(e)[:500])
            finally:await c.close()
        await b.close()
    return 0

if __name__=='__main__':asyncio.run(main())
