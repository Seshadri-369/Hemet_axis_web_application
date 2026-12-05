"""Google OAuth code flow + read-only, user-selected imports. No refresh tokens.
Provider requests are restricted to fixed Google endpoints; grants live in RAM.
"""
import os, re, time, secrets, hashlib, base64, json, threading, socket, ssl, logging
from urllib.parse import urlencode, quote, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

CLIENT=os.environ.get('GOOGLE_CLIENT_ID','')
SECRET=os.environ.get('GOOGLE_CLIENT_SECRET','')
BASE=os.environ.get('AXIS_PUBLIC_URL','').rstrip('/')
GMAIL=os.environ.get('AXIS_ENABLE_GMAIL','0')=='1'
CAL_SCOPE='https://www.googleapis.com/auth/calendar.events.readonly'
MAIL_SCOPE='https://www.googleapis.com/auth/gmail.metadata'
IDENTITY='openid email profile'
AUTH='https://accounts.google.com/o/oauth2/v2/auth'
TOKEN='https://oauth2.googleapis.com/token'
USERINFO='https://openidconnect.googleapis.com/v1/userinfo'
FLOWS={}; GRANTS={}; LOCK=threading.Lock()

def configured():
    u=urlsplit(BASE)
    return bool(CLIENT and SECRET and u.netloc and not u.path and not u.query and not u.fragment and not u.username and (u.scheme=='https' or (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1'))))
def callback_url():return BASE+'/auth/google/callback'
def prune():
    n=time.time()
    for store in (FLOWS,GRANTS):
        for k,v in list(store.items()):
            if v['expires']<=n:store.pop(k,None)
def validate_credentials():
    # Do not silently trim secrets or print credential values.
    if not CLIENT or not SECRET:
        raise ValueError('Google OAuth credentials are missing. Check Railway variables.')
    if any(ch.isspace() for value in (CLIENT, SECRET) for ch in value) or any(ch in value for value in (CLIENT, SECRET) for ch in ('"', "'", '{', '}')):
        raise ValueError('Google OAuth credentials contain whitespace, quotes or JSON. Enter the individual raw values in Railway.')
    if not configured():
        raise ValueError('Google OAuth public URL is invalid. Check AXIS_PUBLIC_URL.')

def create_flow(purpose,owner,session):
    validate_credentials()
    state=secrets.token_urlsafe(32); verifier=secrets.token_urlsafe(64)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    with LOCK:
        prune()
        if len(FLOWS)>=1000:raise ValueError('Too many sign-in requests; retry later.')
        FLOWS[state]={'purpose':purpose,'owner':owner,'session':session,'verifier':verifier,'expires':time.time()+600}
    scope=IDENTITY+(' '+CAL_SCOPE if purpose=='calendar' else ' '+MAIL_SCOPE if purpose=='gmail' else '')
    return state,AUTH+'?'+urlencode({'client_id':CLIENT,'redirect_uri':callback_url(),'response_type':'code','scope':scope,'state':state,'code_challenge':challenge,'code_challenge_method':'S256','access_type':'online','prompt':'select_account' if purpose in ('login','link','delete') else 'consent select_account'})
def consume_flow(state,cookie,owner,session):
    if not state or not cookie or not secrets.compare_digest(state,cookie):raise ValueError('Sign-in state mismatch. Start again.')
    with LOCK:
        prune(); flow=FLOWS.pop(state,None)
    if not flow or flow['owner']!=owner or flow['session']!=session:raise ValueError('Sign-in expired or session changed. Start again.')
    return flow

# Only fixed diagnostic labels and allowlisted provider codes are logged.
# Never log request URLs, provider descriptions, headers, bodies or exceptions.
LOG=logging.getLogger('axis.google')
SAFE_ERRORS={
    'invalid_client':'Google rejected the client credentials. Verify that Client ID and Client Secret belong to the same OAuth client.',
    'invalid_grant':'Google rejected the authorization grant. Start a fresh connection; check redirect URI and OAuth client configuration if repeated.',
    'redirect_uri_mismatch':'Google rejected the redirect URI. Verify the exact callback URL in Google Cloud and Railway.',
    'access_denied':'Google denied authorization. Check consent and the test-user list.',
    'unauthorized_client':'Google has not authorized this OAuth client for the requested flow. Check client type and configuration.',
    'invalid_scope':'Google rejected a requested scope. Check configured scopes and consent permissions.',
    'invalid_request':'Google rejected the request format. Check the OAuth client and redirect configuration.',
    'unsupported_grant_type':'Google rejected the OAuth grant type. Review integration configuration.',
    'insufficient_scope':'Google requires additional read-only permission. Reconnect and grant the requested scope.',
    'PERMISSION_DENIED':'Google denied API access. Check API enablement, consent and granted scopes.',
    'UNAUTHENTICATED':'Google rejected the access token. Reconnect Google.',
    'RESOURCE_EXHAUSTED':'Google API quota or rate limit reached. Try again later.',
}

def request_stage(url):
    if url==TOKEN:return 'token_exchange'
    if url==USERINFO:return 'userinfo'
    if url.startswith('https://www.googleapis.com/calendar/v3/'):return 'calendar'
    if url.startswith('https://gmail.googleapis.com/gmail/v1/'):return 'gmail'
    return 'provider_request'

def fail(stage,category,message,status=None):
    LOG.warning('Google OAuth diagnostic: stage=%s category=%s http_status=%s',stage,category,status if status is not None else '-')
    raise ValueError(f'Google {stage.replace("_"," ")}: {message} [{category}]') from None

def request(url,token=None,data=None):
    stage=request_stage(url)
    headers={'Accept':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    if data is not None:headers['Content-Type']='application/x-www-form-urlencoded'
    try:
        with urlopen(Request(url,headers=headers,data=urlencode(data).encode() if data is not None else None),timeout=12) as r:
            payload=json.loads(r.read(8*1024*1024))
    except HTTPError as exc:
        status=exc.code
        category=None
        try:
            body=json.loads(exc.read(65536))
            error=body.get('error') if isinstance(body,dict) else None
            candidate=error.get('status') if isinstance(error,dict) else error
            if isinstance(candidate,str) and candidate in SAFE_ERRORS:category=candidate
        except (ValueError,TypeError,OSError):pass
        finally:exc.close()
        if category:fail(stage,category,SAFE_ERRORS[category],status)
        if status==401:fail(stage,'http_401','Google rejected authentication. Check credentials or reconnect.',status)
        if status==403:fail(stage,'http_403','Google denied access. Check enabled APIs, consent and permissions.',status)
        if status==429:fail(stage,'http_429','Google rate limit reached. Try again later.',status)
        if 500<=status<=599:fail(stage,'provider_unavailable','Google service temporarily unavailable. Try again later.',status)
        fail(stage,'http_error',f'Google returned HTTP {status}. Check OAuth configuration.',status)
    except (URLError,TimeoutError,OSError) as exc:
        reason=exc.reason if isinstance(exc,URLError) else exc
        if isinstance(reason,ssl.SSLError):fail(stage,'tls_error','Secure connection to Google failed. Check server TLS certificates.')
        if isinstance(reason,socket.gaierror):fail(stage,'dns_error','Google hostname could not be resolved. Check Railway outbound DNS.')
        if isinstance(reason,TimeoutError):fail(stage,'timeout','Google request timed out. Start a fresh connection.')
        fail(stage,'network_error','Could not reach Google. Check Railway outbound networking.')
    except (ValueError,TypeError):
        fail(stage,'invalid_response','Google returned an unreadable response. Try again later.')
    if not isinstance(payload,dict):fail(stage,'invalid_response','Google returned an unexpected response format.')
    return payload

def exchange(code,flow):
    validate_credentials()
    t=request(TOKEN,data={'client_id':CLIENT,'client_secret':SECRET,'code':code,'code_verifier':flow['verifier'],'redirect_uri':callback_url(),'grant_type':'authorization_code'})
    token=t.get('access_token'); scopes=set(t.get('scope','').split())
    if not isinstance(token,str) or not token:raise ValueError('Google did not return an access token.')
    u=request(USERINFO,token)
    if not isinstance(u.get('sub'),str) or not u['sub'] or u.get('email_verified') is not True or not isinstance(u.get('email'),str):raise ValueError('A verified Google account is required.')
    return u,token,scopes,min(3600,max(0,int(t.get('expires_in',0))))
def grant(owner,session,purpose,token,seconds):
    with LOCK:
        prune()
        if len(GRANTS)>=1000:raise ValueError('Too many active Google connections. Retry later.')
        GRANTS[(owner,session,purpose)]={'token':token,'expires':time.time()+seconds}
def get_grant(owner,session,purpose):
    with LOCK:
        prune();return GRANTS.get((owner,session,purpose),{}).get('token')
def disconnect(owner,session=None,purpose=None):
    with LOCK:
        for key in list(GRANTS):
            if key[0]==owner and (session is None or key[1]==session) and (purpose is None or key[2]==purpose):GRANTS.pop(key,None)
        for key,v in list(FLOWS.items()):
            if v['owner']==owner and (session is None or v['session']==session):FLOWS.pop(key,None)

def stable_id(kind,subject,value):return 'google-'+kind+'-'+hashlib.sha256((subject+'\0'+value).encode()).hexdigest()
def calendar_candidates(token,subject,start,end,tzname):
    try:
        a=date.fromisoformat(start); b=date.fromisoformat(end); z=ZoneInfo(tzname)
    except Exception:raise ValueError('Choose valid dates and timezone.') from None
    if not 0<=(b-a).days<=365:raise ValueError('Choose a period of up to 366 days.')
    low=datetime.combine(a,datetime.min.time(),z).isoformat();high=datetime.combine(b+timedelta(days=1),datetime.min.time(),z).isoformat()
    args={'timeMin':low,'timeMax':high,'singleEvents':'true','showDeleted':'false','maxResults':250,'orderBy':'startTime','fields':'nextPageToken,items(id,summary,status,start,end)'}
    rows=[]; more=False
    for _ in range(4):
        payload=request('https://www.googleapis.com/calendar/v3/calendars/primary/events?'+urlencode(args),token)
        for e in payload.get('items',[]):
            if e.get('status')=='cancelled' or not e.get('id'):continue
            st=e.get('start',{});en=e.get('end',{})
            try:
                if 'date' in st:
                    first=date.fromisoformat(st['date']);last=max(first,date.fromisoformat(en['date'])-timedelta(days=1));t1=t2=''
                else:
                    d1=datetime.fromisoformat(st['dateTime'].replace('Z','+00:00')).astimezone(z);d2=datetime.fromisoformat(en['dateTime'].replace('Z','+00:00')).astimezone(z)
                    first=d1.date();last=max(first,(d2-timedelta(microseconds=1)).date());t1=d1.strftime('%H:%M');t2=d2.strftime('%H:%M') if first==last else ''
                if (last-first).days>365:continue
            except (ValueError,KeyError,TypeError):continue
            rows.append({'id':stable_id('calendar',subject,e['id']),'title':str(e.get('summary') or '(Untitled event)')[:500],'date':str(first),'until':str(last) if last!=first else '', 'start':t1,'end':t2,'repeat':'daily' if first!=last else 'none','type':'event','status':'Scheduled','profile':'','priority':'Normal','notes':'','doneDates':[],'reminder':'off','forecast':False,'source':'google-calendar'})
        nxt=payload.get('nextPageToken');more=bool(nxt)
        if not nxt:break
        args['pageToken']=nxt
    return {'items':rows,'truncated':more}
def gmail_candidates(token,subject,tzname):
    try:z=ZoneInfo(tzname)
    except Exception:raise ValueError('Invalid timezone.') from None
    # Metadata-only scope does not support Gmail search q. Inbox, most recent page only.
    payload=request('https://gmail.googleapis.com/gmail/v1/users/me/messages?'+urlencode({'labelIds':'INBOX','maxResults':20,'fields':'messages(id),nextPageToken'}),token)
    rows=[]
    for m in payload.get('messages',[]):
        mid=m.get('id','')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',mid):continue
        e=request('https://gmail.googleapis.com/gmail/v1/users/me/messages/'+quote(mid,safe='')+'?'+urlencode({'format':'metadata','metadataHeaders':'Subject','fields':'id,internalDate,payload(headers)'}),token)
        headers={h.get('name','').lower():h.get('value','') for h in e.get('payload',{}).get('headers',[])}
        try:received=datetime.fromtimestamp(int(e['internalDate'])/1000,z).date().isoformat()
        except (ValueError,KeyError,OverflowError):received=''
        rows.append({'id':stable_id('gmail',subject,mid),'title':str(headers.get('subject') or '(No subject)')[:500],'date':datetime.now(z).date().isoformat(),'received':received,'type':'task','status':'To do','profile':'','repeat':'none','until':'','start':'','end':'','priority':'Normal','notes':'','doneDates':[],'reminder':'off','forecast':False,'source':'gmail'})
    return {'items':rows,'truncated':bool(payload.get('nextPageToken'))}
