import os, json, secrets, hashlib, time, threading
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, Form
from fastapi.responses import HTMLResponse, FileResponse, Response
from starlette.middleware.gzip import GZipMiddleware
import psycopg
from solver import choose

ROOT=Path(__file__).parent
USERS=('owner','planner','worker','technical')
def connect():
    return psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=12)

REVISION = 'SELECT synced_rev FROM production_scheduling_demo.sync_status WHERE id=1'
READ = 'production_scheduling_demo.read_workshop()'

def load_workshop(db, known=None):
    # One statement / one snapshot. Unchanged polls do not materialize the state.
    sql = f"SELECT synced_rev, CASE WHEN synced_rev IS DISTINCT FROM %s::bigint THEN {READ} END FROM production_scheduling_demo.sync_status WHERE id=1"
    return db.execute(sql, (known,)).fetchone()

@asynccontextmanager
async def lifespan(app):
    with connect() as db:
        # Fail before taking traffic if the relational migration is incomplete.
        rev, state = load_workshop(db)
        if rev is None or set(state) != set(json.loads((ROOT/'WoodPlan_Dataset.json').read_text())):
            raise RuntimeError("WoodPlan database migration incomplete")
        db.execute("CREATE TABLE IF NOT EXISTS sessions (key text PRIMARY KEY, role smallint NOT NULL, expires timestamptz NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS changes (rev bigint PRIMARY KEY, who smallint, fields text[], changed_at timestamptz DEFAULT now())")
    yield

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)

@app.middleware("http")
async def guard(req:Request,call_next):
    if req.method!='GET' and req.headers.get('sec-fetch-site','same-origin')!='same-origin':
        return Response(status_code=403)
    r=await call_next(req)
    r.headers['Cache-Control']='no-store'
    r.headers['X-Frame-Options']='DENY'
    r.headers['X-Content-Type-Options']='nosniff'
    return r

@app.get('/')
def home():return FileResponse(ROOT/'login.html')
@app.get('/wood-excel.js')
def excel():return FileResponse(ROOT/'wood-excel.js')
@app.get('/wood-pdf.js')
def pdf():return FileResponse(ROOT/'wood-pdf.js')
@app.get('/health')
def health():return {'ok':True}

def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def identify(req,db):
    key=digest(req.cookies.get('wp',''))
    result=db.execute('SELECT role FROM sessions WHERE key=%s AND expires>now()',(key,)).fetchone()
    if not result:raise HTTPException(401)
    if req.method!='GET' and req.headers.get('x-woodplan')!=str(result[0]):raise HTTPException(403)
    return result[0]

attempts={}
@app.post('/login')
def login(request:Request,user:str=Form(...),pw:str=Form(...)):
    user=user.strip().lower()
    ip=request.client.host
    now=time.monotonic()
    times=attempts[ip]=[t for t in attempts.get(ip,[]) if t>now-60]
    if len(times)>=15:raise HTTPException(429)
    times.append(now)
    secret=os.getenv('WP_'+user.upper(),'') if user in USERS else ''
    hashes=os.environ.get('WP_LOGIN_HASHES','').split(',')
    candidate=digest(user+'|'+pw)
    if len(hashes)==4 and candidate in hashes:
        role=hashes.index(candidate)
    elif len(secret)>=12 and secrets.compare_digest(pw.encode(),secret.encode()):
        role=USERS.index(user)
    else:
        raise HTTPException(401)
    times.clear()
    token=secrets.token_urlsafe(32)
    with connect() as db:
        db.execute('DELETE FROM sessions WHERE expires<=now()')
        db.execute("INSERT INTO sessions VALUES(%s,%s,now()+interval '12 hours')",(digest(token),role))
        rev,state=load_workshop(db)
    payload=json.dumps([rev,state],ensure_ascii=False).replace('<',chr(92)+'u003c')
    page=(ROOT/'ui.html').read_text().replace('const role=ROLE',f'const role={role}').replace('BOOTSTRAP_STATE',payload)
    r=HTMLResponse(page)
    r.set_cookie('wp',token,max_age=43200,secure=True,httponly=True,samesite='strict')
    return r

@app.post('/logout')
def logout(request:Request):
    with connect() as db:
        db.execute('DELETE FROM sessions WHERE key=%s',(digest(request.cookies.get('wp','')),))
    r=HTMLResponse('')
    r.delete_cookie('wp')
    return r

@app.get('/state')
def state(request:Request,rev:int):
    with connect() as db:
        identify(request,db)
        return load_workshop(db,rev)

ALLOWED=[set('J versions logs alerts cfg maintenance faults workData lockedDays archived'.split()),
         set('J P M R versions sentOrders'.split()),set('workData logs faults lockedDays'.split()),set('faults logs maintenance'.split())]
def check(old,new,role):
    if old.keys()!=new.keys():raise HTTPException(422)
    if '<' in json.dumps(new).replace('<br>',''):raise HTTPException(422)
    changed={k for k in old if old[k]!=new[k]}
    if not changed<=ALLOWED[role]:raise HTTPException(403)
    if role==1:
        if 'versions' in changed:
            if len(old['versions'])!=len(new['versions']):raise HTTPException(403)
            for a,b in zip(old['versions'],new['versions']):
                if a!=b and (a.get('live') or b!={**a,'cancelled':True}):raise HTTPException(403)
        approved={j[0] for v in old['versions'] if v.get('live') for j in v['jobs']}
        if not approved<={j[0] for j in new['J']}:raise HTTPException(403)
    if role==2:
        if any(new['lockedDays'].get(d)!=v for d,v in old['lockedDays'].items()):raise HTTPException(403)
        if new['faults'][:len(old['faults'])]!=old['faults']:raise HTTPException(403)
        for k,v in old['workData'].items():
            for d,n in v.get('daily_actual',{}).items():
                if d in old['lockedDays'] and new['workData'].get(k,{}).get('daily_actual',{}).get(d)!=n:raise HTTPException(403)
    return sorted(changed)

@app.post('/state')
def update(request:Request,p:dict):
    with connect() as db:
        role=identify(request,db)
        rev=db.execute(REVISION+' FOR UPDATE').fetchone()[0]
        if p['rev']!=rev:raise HTTPException(409)
        old=db.execute('SELECT '+READ).fetchone()[0]
        fields=check(old,p['state'],role)
        if fields:
            rev+=1
            db.execute(f'SELECT production_scheduling_demo.write_workshop(%s::json,%s,{READ})',
                       (json.dumps(p['state'],allow_nan=False),rev))
            db.execute('INSERT INTO changes(rev,who,fields) VALUES(%s,%s,%s)',(rev,role,fields))
        return rev

lock=threading.Lock()
@app.post('/solve')
def solve(request:Request,p:dict):
    with connect() as db:
        if identify(request,db)!=0:raise HTTPException(403)
        if db.execute(REVISION).fetchone()[0]!=p['rev']:raise HTTPException(409)
    try:
        with lock:return choose(p['options'],p['ready'],p['fixed'])
    except (ValueError,TypeError,IndexError,KeyError) as e:raise HTTPException(422,str(e))
