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
        if url==g.USERINFO:return {'sub':'two' if token=='two' else 'one','email':'two@example.test' if token=='two' else 'one@example.test','email_verified':token!='unverified'}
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
    srv.shutdown()
    print('PASS: mocked OAuth state/cookie binding, replay rejection, account isolation, same-account consent, deterministic imports, share exclusion, disconnect, deletion and verified email')
