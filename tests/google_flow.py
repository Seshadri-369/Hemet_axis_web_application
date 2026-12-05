"""Mock Google HTTPS responses, test actual Axis HTTP OAuth boundaries."""
import sys, tempfile, threading, json, urllib.request, urllib.error, http.cookiejar
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as s, google_integration as g
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
with tempfile.TemporaryDirectory() as tmp:
    s.DB=Path(tmp)/'test.sqlite3';g.CLIENT='fake';g.SECRET='fake';g.GMAIL=True;g.BASE='http://127.0.0.1:8080';s.init()
    def fake(url,token=None,data=None):
        if url==g.TOKEN:
            assert data['code_verifier'] and data['redirect_uri'].endswith('/auth/google/callback')
            return {'access_token':data['code'],'scope':g.IDENTITY+' '+g.CAL_SCOPE+' '+g.MAIL_SCOPE,'expires_in':3600}
        if url==g.USERINFO:return {'sub':token if token in ('two','three','four') else 'one','email':(token if token in ('two','three','four') else 'one')+'@example.test','email_verified':token!='unverified'}
        if '/calendar/' in url:return {'items':[{'id':'a','summary':'Mock calendar','start':{'date':'2027-02-02'},'end':{'date':'2027-02-04'}},{'id':'b','summary':'Timed','start':{'dateTime':'2027-02-02T09:00:00+05:30'},'end':{'dateTime':'2027-02-02T10:00:00+05:30'}}]}
        if '/messages?' in url:return {'messages':[{'id':'abc'}]}
        if '/messages/abc?' in url:return {'internalDate':'1801545600000','payload':{'headers':[{'name':'Subject','value':'Mock email'}]}}
        raise AssertionError(url)
    g.request=fake
    srv=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler);threading.Thread(target=srv.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(srv.server_port)
    def client():return urllib.request.build_opener(NoRedirect(),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def req(c,path,data=None,expected=200,method=None):
        r=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,method=method,headers={'Content-Type':'application/json','X-Axis-Request':'1'})
        try:res=c.open(r,timeout=5)
        except urllib.error.HTTPError as e:res=e
        b=res.read();assert res.code==expected,(path,res.code,b[:200]);return json.loads(b) if b and res.headers.get('Content-Type','').startswith('application/json') else b
    def start(c,p):return parse_qs(urlsplit(req(c,'/api/google/start',{'purpose':p,'confirm':p=='delete'})['url']).query)['state'][0]
    def callback(c,state,code,expected=303):return req(c,'/auth/google/callback?'+urlencode({'state':state,'code':code}),expected=expected)
    a=client();b=client();state=start(a,'login');callback(b,state,'one',400);callback(a,state,'one');callback(a,state,'one',400)
    assert req(a,'/api/google/status')['email']=='one@example.test';assert req(a,'/api/state')['state']['items']==[]
    callback(b,start(b,'login'),'two');assert req(b,'/api/google/status')['email']=='two@example.test'
    req(b,'/api/google/import',{'kind':'calendar'},403)
    callback(a,start(a,'calendar'),'two',400);assert not req(a,'/api/google/status')['calendarConnected']
    callback(a,start(a,'calendar'),'one');r=req(a,'/api/google/import',{'kind':'calendar','from':'2027-02-01','to':'2027-02-10','timezone':'Asia/Kolkata'})['items'];assert r[0]['until']=='2027-02-03' and r[1]['start']=='09:00';assert r[0]['forecast'] is False
    rr=req(a,'/api/google/import',{'kind':'calendar','from':'2027-02-01','to':'2027-02-10','timezone':'Asia/Kolkata'})['items'];assert rr==r
    callback(a,start(a,'gmail'),'one');m=req(a,'/api/google/import',{'kind':'gmail','timezone':'UTC'})['items'];assert m[0]['title']=='Mock email' and m[0]['type']=='task'
    w=req(a,'/api/state');w['state']['items']=r+m;req(a,'/api/state',{'state':w['state'],'revision':w['revision']},method='PUT');assert req(b,'/api/state')['state']['items']==[]
    req(a,'/api/shares',{'item_ids':[r[0]['id']]},400)
    req(a,'/api/google/disconnect',{});assert not req(a,'/api/google/status')['calendarConnected'];req(a,'/api/google/import',{'kind':'gmail'},403)
    callback(a,start(a,'delete'),'one');req(a,'/api/state',expected=401);assert req(b,'/api/google/status')['email']=='two@example.test'
    callback(a,start(a,'login'),'one');assert req(a,'/api/state')['state']['items']==[]
    c=client();callback(c,start(c,'login'),'unverified',400)
    # Existing password accounts must link with explicit confirmation and password.
    pw='link-test-password-123'; d=client(); e=client(); outsider=client()
    req(d,'/api/register',{'username':'legacy-owner','password':pw})
    req(e,'/api/register',{'username':'other-owner','password':pw})
    def link_start(c,password=pw,confirm=True,expected=200):
        r=req(c,'/api/google/start',{'purpose':'link','password':password,'confirm':confirm},expected)
        if expected==200:
            q=parse_qs(urlsplit(r['url']).query)
            assert q['scope']==[g.IDENTITY] and q['code_challenge_method']==['S256']
            return q['state'][0]
    link_start(outsider,expected=401);link_start(d,password='incorrect-password-123',expected=401)
    link_start(d,confirm=False,expected=400)
    req(d,'/api/google/start',{'purpose':'calendar'},403)
    old=req(d,'/api/state');w=old['state'];w['items']=[{'id':'old-event','title':'Existing private event','type':'event','profile':'','date':'2027-02-02','repeat':'none','status':'Scheduled'}];w['finance']=[{'id':'old-invoice','title':'Existing invoice','profile':'','date':'2027-02-02','kind':'Invoice','amount':5000}];w['documents']=[{'id':'old-doc','name':'Existing attachment','category':'Other','profile':'','link':'','notes':'','date':'2027-02-02','size':3,'data':'data:text/plain;base64,YWJj'}];w['projects']=[{'id':'old-project','title':'Existing project','profile':'','date':'2027-02-02','status':'Active'}];w['profiles']=[{'id':'old-profile','name':'Existing work profile','type':'Academic','role':'Teacher','color':'#123456','unit':'Day'}]
    req(d,'/api/state',{'state':w,'revision':old['revision']},method='PUT')
    share=req(d,'/api/shares',{'item_ids':['old-event']},201)
    before=req(d,'/api/state');before_shares=req(d,'/api/shares')
    with s.conn() as db: original=tuple(db.execute('SELECT * FROM accounts WHERE username=?',('legacy-owner',)).fetchone()); owners_before=db.execute('SELECT COUNT(*) FROM accounts').fetchone()[0]
    # Re-run the normal startup against the pre-existing database; schema and rows survive.
    s.init();assert req(d,'/api/state')==before
    callback(d,link_start(d),'two',400);assert not req(d,'/api/google/status')['googleAccount']
    callback(d,link_start(d),'unverified',400);assert not req(d,'/api/google/status')['googleAccount']
    st=link_start(d);callback(e,st,'three',400);callback(d,st,'three');callback(d,st,'three',400)
    assert req(d,'/api/google/status')['email']=='three@example.test';assert req(d,'/api/state')==before;assert req(d,'/api/shares')==before_shares
    link_start(d,expected=409);callback(e,link_start(e),'three',400);assert not req(e,'/api/google/status')['googleAccount']
    with s.conn() as db:
        assert tuple(db.execute('SELECT * FROM accounts WHERE username=?',('legacy-owner',)).fetchone())==original
        assert db.execute('SELECT COUNT(*) FROM accounts').fetchone()[0]==owners_before
        assert db.execute('SELECT owner FROM google_accounts WHERE subject=?',('three',)).fetchone()[0]==original[0]
    # Both login methods resolve to exactly the old workspace and shares.
    req(d,'/api/logout',{});req(d,'/api/login',{'username':'legacy-owner','password':pw});assert req(d,'/api/state')==before
    req(d,'/api/logout',{});callback(d,start(d,'login'),'three');assert req(d,'/api/state')==before;assert req(d,'/api/shares')==before_shares
    callback(d,start(d,'calendar'),'two',400);callback(d,start(d,'calendar'),'three');callback(d,start(d,'gmail'),'three')
    assert req(d,'/api/google/status')['calendarConnected'] and req(d,'/api/google/status')['gmailConnected']
    assert req(d,'/api/google/import',{'kind':'gmail','timezone':'UTC'})['items'][0]['title']=='Mock email'
    assert req(d,'/api/google/import',{'kind':'calendar','from':'2027-02-01','to':'2027-02-10','timezone':'Asia/Kolkata'})['items']
    req(d,'/api/google/disconnect',{'kind':'gmail'});status=req(d,'/api/google/status');assert status['calendarConnected'] and not status['gmailConnected'] and status['googleAccount']
    # Logout invalidates a pending linking flow; no orphan account or mapping.
    st=link_start(e);req(e,'/api/logout',{});callback(e,st,'four',400);req(e,'/api/login',{'username':'other-owner','password':pw});assert not req(e,'/api/google/status')['googleAccount']
    assert req(e,'/api/state')['state']['items']==[];assert req(d,'/api/state')==before
    print('PASS: existing-account linking, password/consent, verified identity, duplicate rejection, cross-session and replay rejection, same owner and original account row, data/shares preservation, both login methods, independent imports/disconnect and logout invalidation')
    srv.shutdown()
    print('PASS: mocked OAuth state/cookie binding, replay rejection, account isolation, same-account consent, deterministic imports, share exclusion, disconnect, deletion and verified email')
