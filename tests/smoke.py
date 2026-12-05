"""Run with python tests/smoke.py. Browser tests optional: pip install playwright."""
import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error, http.cookiejar, socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
base=f'http://127.0.0.1:{port}'; password='temporary-test-password-123'; username='test-user'
with tempfile.TemporaryDirectory() as d:
    env={**os.environ,'AXIS_DB':str(Path(d)/'test.sqlite3'),'PORT':str(port),'AXIS_HOST':'127.0.0.1','AXIS_SECURE_COOKIE':'0'}
    # Test data is generated even on a Git checkout without the private seed.
    seed=json.loads((ROOT/'private'/'starter-backup.json').read_text()) if (ROOT/'private'/'starter-backup.json').exists() else json.loads((ROOT/'web'/'empty.json').read_text())
    if not seed['items']:
        seed['profiles']=[{'id':'demo-school','name':'Test Institution','type':'Academic','role':'Test','color':'#7656c9','rate':5000,'unit':'Day','notes':''}]
        seed['items']=[{'id':f'test-event-{i}','type':'event','title':f'Test event {i}','profile':'demo-school','date':'2030-02-04' if i==0 else '2030-02-11','until':'2030-02-09' if i==0 else '2030-02-16','repeat':'daily','status':'Scheduled','priority':'Normal','start':'','end':'','reminder':'off','notes':'','doneDates':[],'forecast':i<2} for i in range(6)]
    seedpath=Path(d)/'seed.json';seedpath.write_text(json.dumps(seed));env['AXIS_SEED']=str(seedpath)
    p=subprocess.Popen([sys.executable,str(ROOT/'server.py')],env=env,stdout=subprocess.DEVNULL)
    try:
        for i in range(60):
            try:urllib.request.urlopen(base+'/health',timeout=1);break
            except OSError:time.sleep(.1)
        opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        def req(path,method='GET',data=None,client=opener,expected=200):
            q=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,method=method,headers={'Content-Type':'application/json','X-Axis-Request':'1'})
            try:r=client.open(q,timeout=10)
            except urllib.error.HTTPError as e:r=e
            assert r.code==expected,(path,r.code,r.read());return r.read()
        req('/api/state',expected=401);req('/api/login','POST',{'username':username,'password':'incorrect-password'},expected=401);req('/api/register','POST',{'username':username,'password':password})
        r=json.loads(req('/api/state'));assert r['state']['items']==[] and r['starter']['items']==[];state=seed;assert len(state['items'])==6
        state['items'][0]['notes']='PRIVATE_TEST_NOTE'; state['items'][1]['title']='PRIVATE_TEST_OTHER';state['finance'].append({'id':'test-invoice','title':'PRIVATE_TEST_INVOICE','profile':'demo-school','date':'2030-02-01','kind':'Invoice','amount':5000,'paid':0,'tds':0})
        state['documents'].append({'id':'test-doc','name':'PRIVATE_TEST_DOC','category':'Other','profile':'demo-school','link':'','notes':'','date':'2030-02-01','size':3,'data':'data:text/plain;base64,YWJj'})
        req('/api/state','PUT',{'revision':r['revision'],'state':state});req('/api/state','PUT',{'revision':r['revision'],'state':state},expected=409)
        share=json.loads(req('/api/shares','POST',{'title':'Selected test','item_ids':[state['items'][0]['id']],'finance_ids':[],'include_notes':False,'days':1},expected=201))
        anonymous=urllib.request.build_opener();body=req('/s/'+share['token'],client=anonymous).decode();assert state['items'][0]['title'] in body and 'PRIVATE_TEST_' not in body
        shares=json.loads(req('/api/shares'));req('/api/shares/revoke','POST',{'id':shares['shares'][0]['id']});req('/s/'+share['token'],client=anonymous,expected=404)
        # Explicit opt-in for notes and financial records; attachments still excluded.
        share=json.loads(req('/api/shares','POST',{'title':'Opt in','item_ids':[state['items'][0]['id']],'finance_ids':['test-invoice'],'include_notes':True,'days':7},expected=201));body=req('/s/'+share['token'],client=anonymous).decode();assert 'PRIVATE_TEST_NOTE' in body and 'PRIVATE_TEST_INVOICE' in body and 'PRIVATE_TEST_DOC' not in body
        second=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        req('/api/register','POST',{'username':'other-user','password':password},client=second)
        assert json.loads(req('/api/state',client=second))['state']['items']==[]
        assert json.loads(req('/api/shares',client=second))['shares']==[]
        first_share=json.loads(req('/api/shares'))['shares'][0]['id']
        req('/api/shares/revoke','POST',{'id':first_share},client=second,expected=404)
        req('/api/shares','POST',{'title':'Invalid','item_ids':[state['items'][0]['id']]},client=second,expected=400)
        req('/api/logout','POST',{});req('/api/state',expected=401)
        req('/api/login','POST',{'username':username,'password':password})
        assert len(json.loads(req('/api/state'))['state']['items'])==6
        print('PASS: auth, storage, attachment validation, revision conflict, selective share, note/finance opt-in, revocation, logout')
        if "--browser" not in sys.argv:
            req('/api/delete-account','POST',{'username':username,'password':password});req('/api/state',expected=401);req('/s/'+share['token'],client=anonymous,expected=404);assert json.loads(req('/api/state',client=second))['state']['items']==[];print('PASS: account isolation, foreign share rejection, account deletion cascade');sys.exit(0)
        try:from playwright.sync_api import sync_playwright
        except ImportError:print('Browser test skipped (Playwright not installed)');sys.exit(0)
        with sync_playwright() as pw:
            executable=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium');browser=pw.chromium.launch(executable_path=executable if Path(executable).exists() else None,args=['--no-sandbox']);page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(base);page.locator('input[name=username]').fill(username);page.locator('input[name=password]').fill(password);page.get_by_role('button',name='Sign in').click();page.wait_for_url(base+'/');page.get_by_role('heading',name='Make time work for you.').wait_for()
            page.get_by_role('button',name='Switch to dark mode').click();assert page.locator('html').get_attribute('data-theme')=='dark'
            page.locator('.sidebar nav').get_by_role('button',name='Calendar').click();page.get_by_label('Jump to month').fill('2030-02');page.get_by_role('heading',name='February 2030').wait_for()
            page.locator('.sidebar nav').get_by_role('button',name='Tasks').click();page.get_by_role('button',name='New task').click();page.get_by_label('Title',exact=True).fill('Smoke test task');page.get_by_role('button',name='Save changes').click();page.get_by_text('Smoke test task',exact=True).wait_for();page.reload();page.locator('.sidebar nav').get_by_role('button',name='Tasks').click();page.get_by_text('Smoke test task',exact=True).wait_for()
            page.locator('.sidebar nav').get_by_role('button',name='Documents').click();page.get_by_role('button',name='Upload document').click();page.get_by_label('Upload or replace file').set_input_files({'name':'test.txt','mimeType':'text/plain','buffer':b'hello'});page.get_by_role('button',name='Save changes').click();page.get_by_text('test.txt',exact=True).wait_for()
            page.locator('.sidebar nav').get_by_role('button',name='Share centre').click();page.locator('.share-list input').first.check();page.get_by_role('button',name='Create revocable link').click();page.get_by_label('Generated link').wait_for();url=page.get_by_label('Generated link').input_value();other=browser.new_page();other.goto(url);assert 'PRIVATE_TEST_' not in other.locator('body').inner_text();other.close()
            assert not errors,errors;browser.close();req('/api/delete-account','POST',{'username':username,'password':password});req('/api/state',expected=401);req('/s/'+share['token'],client=anonymous,expected=404);print('PASS: account isolation and deletion');print('PASS: Chromium sign-in, dark mode, calendar, task save/reload, document upload, selective share UI')
    finally:p.terminate();p.wait(timeout=5)
