"""Hemet Axis: multi-account web app. Python 3.11+, no third-party packages."""
import os, json, sqlite3, secrets, hashlib, hmac, time, re, html, mimetypes, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, urlencode
import google_integration as google
from datetime import datetime, timezone
from http.cookies import SimpleCookie
ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('AXIS_DB', ROOT/'private'/'axis.sqlite3'))
SEED=Path(os.environ.get('AXIS_SEED', ROOT/'private'/'starter-backup.json'))
MAX_BODY=24*1024*1024
COOKIE='axis_session'
SESSION_SECONDS=12*3600
SECURE=os.environ.get('AXIS_SECURE_COOKIE','0')=='1'
LOCK=threading.Lock(); FAILURES=[]
DUMMY_SALT=secrets.token_bytes(16)

def conn():
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON"); return c

def validate(s):
    if not isinstance(s,dict) or s.get('version')!=1: raise ValueError('Invalid workspace version')
    for key, fields in [('profiles','id name type role color unit'),('items','id title type profile date repeat status'),('finance','id title profile date kind'),('documents','id name category profile link notes date data'),('projects','id title profile date status')]:
        rows=s.get(key,[] if key in ('documents','projects') else None)
        if not isinstance(rows,list) or len(rows)>(200 if key=='documents' else 20000): raise ValueError('Invalid '+key)
        ids=set()
        for r in rows:
            if not isinstance(r,dict) or any(not isinstance(r.get(f),str) for f in fields.split()): raise ValueError('Invalid '+key+' record')
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',r['id']) or r['id'] in ids: raise ValueError('Invalid or duplicate record ID')
            ids.add(r['id'])
            for f in ('date','until','due','deadline'):
                if r.get(f):
                    try: datetime.strptime(r[f],'%Y-%m-%d')
                    except (ValueError,TypeError): raise ValueError('Invalid record date')
                    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',r[f]): raise ValueError('Invalid record date')
            if key=='items' and (r['type'] not in ('event','task') or r['repeat'] not in ('none','daily','weekly','monthly') or not isinstance(r.get('doneDates',[]),list)): raise ValueError('Invalid schedule type')
            if key=='finance' and r['kind'] not in ('Invoice','Income','Expense'): raise ValueError('Invalid finance type')
            if key=='documents':
                import base64,binascii
                if type(r.get('size')) is not int or not 0<=r['size']<=5*1024*1024 or len(r['data'])>7000000 or not re.fullmatch(r'data:[^,\r\n]*;base64,[A-Za-z0-9+/=]*',r['data']): raise ValueError('Invalid attachment')
                try: actual=len(base64.b64decode(r['data'].split(',',1)[1],validate=True))
                except (ValueError,binascii.Error): raise ValueError('Invalid attachment encoding')
                if actual!=r['size']: raise ValueError('Attachment size mismatch')
    if sum(r['size'] for r in s.get('documents',[]))>15*1024*1024: raise ValueError('Attachment total exceeds 15 MB')
    s.setdefault('documents',[]);s.setdefault('projects',[]);s.setdefault('notified',[])
    if s.get('forecastMode','6') not in ('5','6','7'):raise ValueError('Invalid working week')
    for d in s.get('excludedDays',[]):
        if not isinstance(d,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',d):raise ValueError('Invalid excluded date')
        datetime.strptime(d,'%Y-%m-%d')
    if not isinstance(s['notified'],list): raise ValueError('Invalid reminder history')
    return s

def starter():
    return validate(json.loads((ROOT/'web'/'empty.json').read_text()))

def init():
    DB.parent.mkdir(parents=True,exist_ok=True)
    with conn() as c:
        c.executescript('''PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt BLOB NOT NULL, password BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS account_workspaces(owner TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, revision INTEGER NOT NULL, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS account_sessions(token TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS google_accounts(subject TEXT PRIMARY KEY, owner TEXT UNIQUE NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, email TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS account_shares(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, token TEXT UNIQUE NOT NULL, title TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, snapshot TEXT NOT NULL);''')
    try: DB.chmod(0o600)
    except OSError: pass

def password_hash(p,salt):return hashlib.scrypt(p.encode(),salt=salt,n=16384,r=8,p=1)

def credentials(x):
    u=x.get('username'); p=x.get('password')
    if not isinstance(u,str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{3,40}',u) or not isinstance(p,str) or not 12<=len(p)<=256:raise ValueError('Use a 3–40 character username and a password of 12–256 characters.')
    return u.lower(),p

def digest(t):return hashlib.sha256(t.encode()).hexdigest()
def esc(s):return html.escape(str(s or ''),quote=True)
def now():return int(time.time())
def iso(ts):return datetime.fromtimestamp(ts,timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
def page(title,body):return f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title><style>body{{font:16px/1.6 system-ui;background:#f4f7fb;color:#17243a;margin:0}}main{{max-width:760px;margin:7vh auto;padding:24px}}header{{letter-spacing:.18em;color:#1d4ed8;font-size:13px;font-weight:bold}}section,article{{background:white;border:1px solid #cbd5e1;border-radius:12px;padding:20px;margin:14px 0}}h1,h2,h3{{line-height:1.2}}h3{{margin:0}}label,input,button{{display:block;width:100%;box-sizing:border-box;font:inherit}}input,button{{padding:12px;margin:8px 0;border:1px solid #94a3b8;border-radius:8px}}button{{background:#1d4ed8;color:#fff;cursor:pointer}}small{{color:#475569}}input{{background:#fff;color:#17243a}}input:focus-visible,button:focus-visible{{outline:3px solid #1d4ed8;outline-offset:3px}}@media(prefers-color-scheme:dark){{body{{background:#0b1220;color:#f1f5fb}}header{{color:#a5c3ff}}section,article{{background:#121e30;border-color:#3a4b63}}input{{background:#121e30;color:#f1f5fb;border-color:#72849d}}button{{background:#a5c3ff;color:#0b1220}}small{{color:#b3c1d5}}input:focus-visible,button:focus-visible{{outline-color:#a5c3ff}}}}p{{white-space:pre-wrap;overflow-wrap:anywhere}}</style><main><header>HEMET / AXIS</header>{body}</main></html>'

class Handler(BaseHTTPRequestHandler):
    server_version='Axis'
    def log_message(self,fmt,*args):
        # No share tokens, credentials or private URL paths in access logs.
        pass
    def respond(self,status,body,ctype='application/json; charset=utf-8',headers=None,public=False):
        if isinstance(body,(dict,list)):body=json.dumps(body,allow_nan=False).encode()
        if isinstance(body,str):body=body.encode()
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'" if public else "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if SECURE:self.send_header('Strict-Transport-Security','max-age=31536000')
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.end_headers(); self.wfile.write(body)
    def error(self,code,msg):self.respond(code,{'error':msg})
    def session(self):
        try:
            c=SimpleCookie(self.headers.get('Cookie','')); t=c[COOKIE].value
            if not re.fullmatch(r'[A-Za-z0-9_-]{30,100}',t):return None
            with conn() as db:r=db.execute('SELECT owner,expires FROM account_sessions WHERE token=?',(digest(t),)).fetchone()
            return r['owner'] if r and r['expires']>now() else None
        except (KeyError,ValueError):return None
    def body(self):
        if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('JSON required')
        n=int(self.headers.get('Content-Length','0'))
        if not 0<n<=MAX_BODY:raise ValueError('Request too large or empty')
        x=json.loads(self.rfile.read(n),parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid number')))
        if not isinstance(x,dict):raise ValueError('Expected JSON object')
        return x
    def check_write(self):
        # A cross-origin site cannot set this custom header without a successful CORS preflight; no CORS is enabled.
        return self.headers.get('X-Axis-Request')=='1' and self.headers.get('Sec-Fetch-Site') not in ('cross-site','same-site')
    def redirect(self,path):self.respond(303,b'',headers={'Location':path})
    def do_GET(self):
        p=urlsplit(self.path).path
        if p=='/auth/google/callback':return self.google_callback()
        if p=='/health':return self.respond(200,{'status':'ok'})
        if p.startswith('/s/'):return self.public_share(p[3:])
        if p=='/privacy':return self.respond(200,page('Privacy | Hemet Axis',f"<h1>Privacy</h1><p>Axis stores your username, password hash, workspace records, attachments and selected sharing snapshots on the service server. Google sign-in and explicit account linking store a verified Google account identifier and email. Linking requires your Axis password and allows that Google identity to sign in to your existing workspace. Optional Calendar and Gmail metadata access is read-only and requested separately; temporary access tokens are held in server memory. Only explicitly selected imports are saved. Gmail reads recent Inbox subjects and dates, not message bodies or attachments. No Google data is used for advertising. You can disconnect access, remove imported records, or revoke the app in your Google Account. These records are used to provide the workspace, not advertising. Anyone with a valid sharing link can read its selected contents. You can export your data, revoke links and delete your account. </p><p>Operator: {esc(os.environ.get('AXIS_OPERATOR','Not configured'))}. Contact: {esc(os.environ.get('AXIS_CONTACT','Not configured'))}. Backup retention: {esc(os.environ.get('AXIS_BACKUP_RETENTION','Not configured'))}.</p><p><a href=\"/delete-account\">Delete account</a></p>"),'text/html; charset=utf-8',public=True)
        if p in ('/login','/delete-account'):
            if p=='/login' and self.session():return self.redirect('/')
            deletion=p=='/delete-account'
            form='<h1>'+('Delete your account' if deletion else 'Your private workspace.')+'</h1><section><form id="login"><label>Username<input name="username" required autocomplete="username" minlength="3" maxlength="40"></label><label>Password<input type="password" name="password" required autocomplete="current-password" minlength="12" maxlength="256"></label>'+('<p>This permanently removes your workspace, attachments, sessions and shared links from the live database.</p><button value="delete">Delete my account</button>' if deletion else '<button value="login">Sign in</button><button value="register">Create account</button>')+'<p id="error" role="alert"></p></form></section><p><a href="/privacy">Privacy</a> · <a href="/delete-account">Delete account</a> · <a href="/login">Sign in</a></p><script src="/login.js"></script>'
            if google.configured() and not deletion:form='<section><h2>Continue with Google</h2><button id="google-login" type="button">Sign in with Google</button><small>Google sign-in does not grant access to your calendar or inbox.</small></section>'+form
            if deletion and google.configured():form='<section><p>Google account users: sign in with Google, then open Settings → Account & connectivity → Delete Google account.</p></section>'+form
            return self.respond(200,page('Hemet Axis',form),'text/html; charset=utf-8')
        if p=='/login.js':return self.asset('login.js')
        owner=self.session()
        if not owner:return self.error(401,'Sign in required') if p.startswith('/api/') else self.redirect('/login')
        if p=='/':
            if not (ROOT/'web'/'dist'/'index.html').exists():return self.respond(503,page('Build required','<h1>Build the React application first</h1><p>Run npm install and npm run build, then reload this page.</p>'),'text/html; charset=utf-8')
            return self.asset('dist/index.html')
        if re.fullmatch(r'/assets/[A-Za-z0-9_.-]+',p):
            name='dist'+p
            if (ROOT/'web'/name).is_file():return self.asset(name)
            return self.error(404,'Asset not found')
        if p=='/api/google/status':return self.google_status(owner)
        if p=='/api/state':
            with conn() as c:r=c.execute('SELECT * FROM account_workspaces WHERE owner=?',(owner,)).fetchone()
            return self.respond(200,{'state':json.loads(r['data']),'revision':r['revision'],'starter':starter()})
        if p=='/api/shares':
            with conn() as c:rows=c.execute('SELECT id,title,expires,revoked FROM account_shares WHERE owner=? ORDER BY rowid DESC',(owner,)).fetchall()
            return self.respond(200,{'shares':[{'id':r['id'],'title':r['title'],'expires':iso(r['expires']),'status':'Revoked' if r['revoked'] else 'Expired' if r['expires']<=now() else 'Active'} for r in rows]})
        return self.error(404,'Not found')
    def asset(self,name):
        return self.respond(200,(ROOT/'web'/name).read_bytes(),(mimetypes.guess_type(name)[0] or 'application/octet-stream')+'; charset=utf-8')
    def do_POST(self):self.mutate()
    def do_PUT(self):self.mutate()
    def mutate(self):
        p=urlsplit(self.path).path
        if not self.check_write():return self.error(403,'Request rejected')
        try:
            x=self.body()
            if p=='/api/google/start' and self.command=='POST':return self.google_start(x)
            if p in ('/api/login','/api/register','/api/delete-account') and self.command=='POST':return self.account_action(x,p)
            owner=self.session()
            if not owner:return self.error(401,'Sign in required')
            if p=='/api/google/import' and self.command=='POST':return self.google_import(x,owner)
            if p=='/api/google/disconnect' and self.command=='POST':
                kind=x.get('kind')
                if kind is not None and kind not in ('calendar','gmail'):raise ValueError('Invalid Google integration')
                google.disconnect(owner,self.session_key(),kind);return self.respond(200,{'ok':True})
            if p=='/api/logout' and self.command=='POST':
                google.disconnect(owner,self.session_key())
                with conn() as c:c.execute('DELETE FROM account_sessions WHERE token=?',(digest(SimpleCookie(self.headers.get('Cookie',''))[COOKIE].value),))
                return self.respond(200,{'ok':True},headers={'Set-Cookie':f'{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0'+('; Secure' if SECURE else '')})
            if p=='/api/state' and self.command=='PUT':
                s=validate(x.get('state')); rev=x.get('revision')
                if type(rev) is not int:raise ValueError('Invalid revision')
                with conn() as c:
                    r=c.execute('UPDATE account_workspaces SET data=?,revision=revision+1 WHERE owner=? AND revision=?',(json.dumps(s,allow_nan=False),owner,rev))
                    if r.rowcount!=1:return self.error(409,'Another device saved newer changes. Export your backup, then reload before editing.')
                return self.respond(200,{'revision':rev+1})
            if p=='/api/shares' and self.command=='POST':return self.create_share(x,owner)
            if p=='/api/shares/revoke' and self.command=='POST':
                with conn() as c:r=c.execute('UPDATE account_shares SET revoked=1 WHERE id=? AND owner=?',(str(x.get('id','')),owner))
                return self.respond(200,{'ok':True}) if r.rowcount else self.error(404,'Link not found')
            return self.error(404,'Not found')
        except (ValueError,TypeError,KeyError,OverflowError) as e:return self.error(400,str(e)[:180])
        except sqlite3.Error:return self.error(503,'Database temporarily unavailable')
    def account_action(self,x,action):
        global FAILURES
        u,p=credentials(x)
        # Bound expensive password work and rate-limit by direct peer. Behind a proxy this is a conservative global limit.
        with LOCK:
            FAILURES=[f for f in FAILURES if f>now()-60]
            if len(FAILURES)>=30:return self.error(429,'Too many requests. Try again in one minute.')
            FAILURES.append(now())
            with conn() as c:
                row=c.execute('SELECT * FROM accounts WHERE username=?',(u,)).fetchone()
                if action=='/api/register':
                    if row:return self.error(409,'Username unavailable')
                    owner=secrets.token_hex(16);salt=secrets.token_bytes(16)
                    c.execute('INSERT INTO accounts VALUES(?,?,?,?)',(owner,u,salt,password_hash(p,salt)))
                    c.execute('INSERT INTO account_workspaces VALUES(?,0,?)',(owner,json.dumps(starter())))
                else:
                    computed=password_hash(p,row['salt'] if row else DUMMY_SALT)
                    if not row or not hmac.compare_digest(computed,row['password']):return self.error(401,'Incorrect username or password')
                    owner=row['id']
                    if action=='/api/delete-account':
                        google.disconnect(owner)
                        c.execute('DELETE FROM accounts WHERE id=?',(owner,))
                        c.commit() # Ensure deletion is durable before acknowledging success.
                        return self.respond(200,{'ok':True},headers={'Set-Cookie':f'{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0'+('; Secure' if SECURE else '')})
                t=secrets.token_urlsafe(32)
                c.execute('DELETE FROM account_sessions WHERE expires<=?',(now(),))
                c.execute('INSERT INTO account_sessions VALUES(?,?,?)',(digest(t),owner,now()+SESSION_SECONDS))
        return self.respond(200,{'ok':True},headers={'Set-Cookie':f'{COOKIE}={t}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_SECONDS}'+('; Secure' if SECURE else '')})
    def session_key(self):
        try:return digest(SimpleCookie(self.headers.get('Cookie',''))[COOKIE].value) if self.session() else None
        except (KeyError,ValueError):return None
    def google_identity(self,owner):
        with conn() as c:return c.execute('SELECT subject,email FROM google_accounts WHERE owner=?',(owner,)).fetchone()
    def google_status(self,owner):
        ident=self.google_identity(owner); key=self.session_key()
        return self.respond(200,{'configured':google.configured(),'googleAccount':bool(ident),'email':ident['email'] if ident else '', 'gmailEnabled':google.GMAIL,'calendarConnected':bool(google.get_grant(owner,key,'calendar')),'gmailConnected':bool(google.get_grant(owner,key,'gmail'))})
    def google_start(self,x):
        if not google.configured():return self.error(503,'Google OAuth is not configured by the operator.')
        purpose=x.get('purpose');owner=self.session();key=self.session_key()
        if purpose not in ('login','link','calendar','gmail','delete'):raise ValueError('Invalid Google operation')
        if purpose=='login' and owner:return self.error(409,'Sign out before signing in with a different account.')
        if purpose=='link':
            if not owner or not key:return self.error(401,'Sign in to your Axis account first.')
            if self.google_identity(owner):return self.error(409,'A Google account is already linked to this workspace.')
            password=x.get('password')
            if x.get('confirm') is not True or not isinstance(password,str) or not 12<=len(password)<=256:
                return self.error(400,'Confirm linking and enter your current Axis password.')
            # Apply the existing password-attempt limit to this sensitive operation.
            global FAILURES
            with LOCK:
                FAILURES=[f for f in FAILURES if f>now()-60]
                if len(FAILURES)>=30:return self.error(429,'Too many requests. Try again in one minute.')
                FAILURES.append(now())
                with conn() as c:
                    row=c.execute('SELECT salt,password FROM accounts WHERE id=?',(owner,)).fetchone()
                computed=password_hash(password,row['salt'] if row else DUMMY_SALT)
                if not row or not hmac.compare_digest(computed,row['password']):
                    return self.error(401,'Incorrect Axis password.')
        elif purpose!='login' and (not owner or not self.google_identity(owner)):
            return self.error(403,'Link your Google account first.')
        if purpose=='gmail' and not google.GMAIL:return self.error(403,'Gmail is disabled until operator verification.')
        if purpose=='delete' and x.get('confirm') is not True:return self.error(400,'Confirm permanent deletion first.')
        state,url=google.create_flow(purpose,owner,key)
        return self.respond(200,{'url':url},headers={'Set-Cookie':f'axis_oauth={state}; Path=/auth/google/callback; HttpOnly; SameSite=Lax; Max-Age=600'+('; Secure' if SECURE else '')})
    def google_callback(self):
        try:
            if not google.configured():raise ValueError('Google OAuth is unavailable.')
            q=parse_qs(urlsplit(self.path).query); state=q.get('state',[''])[0];code=q.get('code',[''])[0]
            cookie=SimpleCookie(self.headers.get('Cookie','')).get('axis_oauth'); owner=self.session();key=self.session_key()
            flow=google.consume_flow(state,cookie.value if cookie else '',owner,key)
            if not code or 'error' in q:raise ValueError('Google permission was declined or interrupted.')
            u,token,scopes,ttl=google.exchange(code,flow);purpose=flow['purpose']
            if purpose=='login':
                with conn() as c:
                    c.execute('BEGIN IMMEDIATE')
                    row=c.execute('SELECT owner FROM google_accounts WHERE subject=?',(u['sub'],)).fetchone()
                    if row:owner=row['owner'];c.execute('UPDATE google_accounts SET email=? WHERE owner=?',(u['email'],owner))
                    else:
                        owner=secrets.token_hex(16); salt=secrets.token_bytes(16)
                        c.execute('INSERT INTO accounts VALUES(?,?,?,?)',(owner,'g-'+secrets.token_hex(16),salt,password_hash(secrets.token_urlsafe(48),salt)))
                        c.execute('INSERT INTO google_accounts VALUES(?,?,?)',(u['sub'],owner,u['email']))
                        c.execute('INSERT INTO account_workspaces VALUES(?,0,?)',(owner,json.dumps(starter())))
                    t=secrets.token_urlsafe(32);c.execute('DELETE FROM account_sessions WHERE expires<=?',(now(),));c.execute('INSERT INTO account_sessions VALUES(?,?,?)',(digest(t),owner,now()+SESSION_SECONDS))
                return self.respond(303,b'',headers={'Location':'/','Set-Cookie':f'{COOKIE}={t}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_SECONDS}'+('; Secure' if SECURE else '')})
            if purpose=='link':
                # The existing schema already enforces one Google subject per owner
                # and one owner per subject. Never merge by email or move records.
                # Revalidate the same active session inside the write transaction.
                with conn() as c:
                    c.execute('BEGIN IMMEDIATE')
                    active=c.execute('SELECT 1 FROM account_sessions WHERE token=? AND owner=? AND expires>?',(key,owner,now())).fetchone()
                    if not owner or not active:raise ValueError('Axis session expired. Sign in and start again.')
                    if c.execute('SELECT 1 FROM google_accounts WHERE owner=?',(owner,)).fetchone():
                        raise ValueError('This workspace already has a linked Google account.')
                    if c.execute('SELECT 1 FROM google_accounts WHERE subject=?',(u['sub'],)).fetchone():
                        raise ValueError('This Google account belongs to another Axis workspace. No accounts or records were merged. Use a different Google account or contact the operator.')
                    c.execute('INSERT INTO google_accounts(subject,owner,email) VALUES(?,?,?)',(u['sub'],owner,u['email']))
                return self.redirect('/?integrations=1')
            ident=self.google_identity(owner)
            if not ident or ident['subject']!=u['sub']:raise ValueError('Choose the Google account linked to this Axis workspace.')
            if purpose=='delete':
                google.disconnect(owner)
                with conn() as c:c.execute('DELETE FROM accounts WHERE id=?',(owner,))
                return self.respond(303,b'',headers={'Location':'/login','Set-Cookie':f'{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0'+('; Secure' if SECURE else '')})
            required=google.CAL_SCOPE if purpose=='calendar' else google.MAIL_SCOPE
            if required not in scopes or ttl<1:raise ValueError('Required read-only access was not granted.')
            google.grant(owner,key,purpose,token,ttl)
            return self.redirect('/?integrations=1')
        except (ValueError,KeyError,TypeError,sqlite3.Error) as e:
            return self.respond(400,page('Google connection', '<h1>Google connection not completed</h1><p>'+esc(str(e) if isinstance(e,ValueError) else 'Unable to complete this request.')+'</p><p><a href="/">Return to Axis</a></p>'),'text/html; charset=utf-8',public=True)
    def google_import(self,x,owner):
        kind=x.get('kind');ident=self.google_identity(owner)
        if kind not in ('calendar','gmail') or (kind=='gmail' and not google.GMAIL):raise ValueError('Integration unavailable')
        token=google.get_grant(owner,self.session_key(),kind)
        if not ident or not token:return self.error(403,'Connect Google again before importing.')
        tz=x.get('timezone','UTC')
        if not isinstance(tz,str) or len(tz)>100:raise ValueError('Invalid timezone')
        result=google.calendar_candidates(token,ident['subject'],x.get('from'),x.get('to'),tz) if kind=='calendar' else google.gmail_candidates(token,ident['subject'],tz)
        return self.respond(200,result)
    def create_share(self,x,owner):
        ids=x.get('item_ids',[]);fs=x.get('finance_ids',[]);days=x.get('days',7);title=x.get('title','Selected schedule');notes=x.get('include_notes') is True
        if not isinstance(ids,list) or not isinstance(fs,list) or len(ids)+len(fs)>2000 or any(not isinstance(i,str) for i in ids+fs) or days not in (1,7,30) or not isinstance(title,str):raise ValueError('Invalid share selection')
        title=title.strip()[:180] or 'Selected schedule'
        with conn() as c:
            s=json.loads(c.execute('SELECT data FROM account_workspaces WHERE owner=?',(owner,)).fetchone()[0]);profiles={p['id']:p['name'] for p in s['profiles']}
            items=[];finance=[]
            for r in s['items']:
                if r['id'] not in ids:continue
                # Google-derived records remain private; users may create a separate manually authored record.
                if r.get('source') in ('google-calendar','gmail'):continue
                q={k:r.get(k,'') for k in ('title','date','start','end','repeat','until','type')};q['workspace']=profiles.get(r['profile'],'Unassigned')
                if notes:q['notes']=r.get('notes','')
                items.append(q)
            for r in s['finance']:
                if r['id'] not in fs:continue
                q={k:r.get(k,'') for k in ('title','date','kind','amount','paid','tds')};q['workspace']=profiles.get(r['profile'],'Unassigned')
                if notes:q['notes']=r.get('notes','')
                finance.append(q)
            if not items and not finance:raise ValueError('Select at least one record')
            token=secrets.token_urlsafe(32);expires=now()+int(days)*86400
            c.execute('INSERT INTO account_shares VALUES(?,?,?,?,?,0,?)',(secrets.token_hex(16),owner,digest(token),title,expires,json.dumps({'items':items,'finance':finance})))
        return self.respond(201,{'token':token,'expires':iso(expires)})
    def public_share(self,token):
        r=None
        if re.fullmatch(r'[A-Za-z0-9_-]{43}',token):
            with conn() as c:r=c.execute('SELECT * FROM account_shares WHERE token=?',(digest(token),)).fetchone()
        if not r or r['revoked'] or r['expires']<=now():return self.respond(404,page('Link unavailable','<h1>This link is unavailable.</h1><p>It may have expired or been revoked.</p>'),'text/html; charset=utf-8',public=True)
        s=json.loads(r['snapshot']);b=f'<h1>{esc(r["title"])}</h1><small>Read-only snapshot · expires {esc(iso(r["expires"]))}</small>'
        for name,rows in [('Schedule',s['items']),('Financial records (INR)',s['finance'])]:
            if not rows:continue
            b+=f'<h2>{name}</h2>'
            for x in rows:
                b+=f'<article><h3>{esc(x["title"])}</h3><small>{esc(x["workspace"])} · {esc(x["date"])}</small>'
                if name=='Schedule':b+=f'<p>{esc(x.get("start") or "All day")} {esc(x.get("end"))} · {esc(x.get("repeat"))} {("until "+esc(x["until"])) if x.get("until") else ""}</p>'
                else:b+=f'<p>{esc(x.get("kind"))} · Gross ₹{esc(x.get("amount"))} · Received ₹{esc(x.get("paid"))} · TDS ₹{esc(x.get("tds"))}</p>'
                if x.get('notes'):b+=f'<p>{esc(x["notes"])}</p>'
                b+='</article>'
        return self.respond(200,page(r['title'],b),'text/html; charset=utf-8',public=True)

if __name__=='__main__':
    os.umask(0o077);init()
    host=os.environ.get('AXIS_HOST','127.0.0.1');port=int(os.environ.get('PORT','8080'))
    print(f'Hemet Axis listening on {host}:{port}',flush=True)
    ThreadingHTTPServer((host,port),Handler).serve_forever()
