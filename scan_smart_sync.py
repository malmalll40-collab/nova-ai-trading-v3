"""User-triggered, bounded historical research sync before either recommendation profile.
Shares the scheduled collector's durable claim and storage. Never alters scan
data source, recommendation criteria, frozen receipt, or trade activation.
"""
from datetime import datetime,date,timedelta
import json,os,time
import requests
from research_energy_pro.collection_window import KST,session,run
from krx_publication import latest_published, local
from research_v30.forward_krx_daily import BASE,MARKETS,PublicationPending
from research_v30.volume_daily_stage import collect,verify

# Same reviewed provisional December sessions as scheduled collection. Expire
# rather than infer future holidays or extend the formal validation calendar.
DAYS=tuple("2026-11-30 2026-12-01 2026-12-02 2026-12-03 2026-12-04 2026-12-07 2026-12-08 2026-12-09 2026-12-10 2026-12-11 2026-12-14 2026-12-15 2026-12-16 2026-12-17 2026-12-18 2026-12-21 2026-12-22 2026-12-23 2026-12-24 2026-12-28 2026-12-29 2026-12-30".split())
READY=("EXISTING_SNAPSHOT_READBACK_OK","HISTORICAL_STAGE_COMMIT_READBACK_OK")
ENDPOINTS={x for stock,index,_ in MARKETS.values() for x in (stock,index)}

def target(now):
    stamp=local(now)
    if stamp.date()<date(2026,11,30):
        return None
    sessions=[date.fromisoformat(d) for d in DAYS]
    if stamp.date()>=date(2027,1,1):
        from nova_atr_reviewed_calendar import reviewed_sessions
        sessions+=[d for d in reviewed_sessions(date(2026,12,28),stamp.date()) if d.year>=2027]
    day=latest_published(stamp,sessions)
    return day.isoformat() if day else None

def enabled(env=None):
    env=os.environ if env is None else env
    return env.get("NOVA_SCAN_SYNC_ENABLED")=="1"

def cache_allowed(result,now=None,env=None):
    if not enabled(env):return True
    info=(result or {}).get("research_sync") or {}
    day=target(now or datetime.now(KST))
    return bool(day and info.get("day")==day and info.get("status") in READY)

def fetch_bounded(endpoint,day,key,deadline,checkpoint):
    checkpoint()
    remaining=deadline-time.monotonic()
    if endpoint not in ENDPOINTS or remaining<=0:raise TimeoutError("sync request budget")
    with requests.get(BASE+endpoint,params={"basDd":day},headers={"AUTH_KEY":key,"Accept":"application/json"},
        timeout=(min(3,remaining),min(5,remaining)),allow_redirects=False,stream=True) as r:
        if r.status_code!=200:raise ValueError("KRX response rejected")
        body=bytearray()
        for chunk in r.iter_content(65536):
            if time.monotonic()>deadline:raise TimeoutError("sync request budget")
            body.extend(chunk)
            if len(body)>20_000_000:raise ValueError("response too large")
        rows=json.loads(body).get("OutBlock_1")
        if not isinstance(rows,list) or not all(isinstance(x,dict) for x in rows):raise ValueError("invalid response")
        if not rows:raise PublicationPending("empty successful response")
        return rows

def sync(env=None,*,now=None,checkpoint=lambda:None,progress=lambda p:None,db=None,collector=None):
    env=os.environ if env is None else env
    now=now or datetime.now(KST)
    day=target(now)
    def info(status,**extra):
        # Allowlist public status only. Never expose credentials, raw rows or raw errors.
        return dict(status=status,day=day,calendar_verified=False,research_only=True,
                    affects_recommendation=False,formal_receipt=False,orders_enabled=False,**extra)
    checkpoint()
    if not enabled(env):return info("DISABLED")
    if not day:return info("CALENDAR_UNVERIFIED")
    dsn=env.get("NOVA_VOLUME_RESEARCH_DSN","")
    key=env.get("NOVA_KRX_AUTH_KEY") or env.get("KRX_API_KEY")
    if not dsn:return info("NOT_CONFIGURED")
    progress(dict(phase="sync",done=0,total=None,message="Neon 연구자료 최신화 상태 확인 중"))
    try:
        from psycopg import connect
        from psycopg.conninfo import conninfo_to_dict
        from psycopg.types.json import Jsonb
        p=conninfo_to_dict(dsn)
        if p.get("dbname")!="nova_research" or p.get("user")!="nova_volume_collector" or not p.get("host","").endswith(".neon.tech") or "," in p.get("host","") or p.get("hostaddr") or p.get("sslmode") not in ("require","verify-ca","verify-full"):
            return info("CONFIGURATION_REJECTED")
        db=db or (lambda:connect(dsn,connect_timeout=3))
        with db() as c:
            c.execute("SET TRANSACTION READ ONLY")
            c.execute("SET LOCAL statement_timeout='5s'")
            if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_volume_collector"):
                return info("CONFIGURATION_REJECTED")
            old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(day,)).fetchone()
            latest=c.execute("SELECT max(day)::text FROM nova_volume_stage.snapshot WHERE day<=%s",(day,)).fetchone()[0]
            if old:
                v=verify(c,day,old[0])
                return info("EXISTING_SNAPSHOT_READBACK_OK",latest_day=day,stock_rows=v["stock_rows"],index_rows=v["index_rows"])
        if session(now,list(DAYS))!=day:return info("OUTSIDE_COLLECTION_WINDOW",latest_day=latest)
        if not key:return info("NOT_CONFIGURED",latest_day=latest)
        checkpoint()
        progress(dict(phase="sync",done=0,total=None,message="누락 연구자료 수집 확인 중 · 기존 수집 잠금 공유"))
        deadline=time.monotonic()+20
        collect_once=collector or (lambda d,k:collect(d,k,request=lambda e,d,k:fetch_bounded(e,d,k,deadline,checkpoint)))
        result=run(db,day,list(DAYS),key,collect_once,verify,PublicationPending,Jsonb,interactive=True)
        if result["status"] in READY:
            return info(result["status"],latest_day=day,stock_rows=result["stock_rows"],index_rows=result["index_rows"])
        return info(result["status"],latest_day=latest)
    except Exception:
        return info("BLOCKED_OR_UNCERTAIN")

def prepare(checkpoint,progress):
    # Cancel before starting the scan and after any already-dispatched
    # historical transaction. Never publish partial recommendation results.
    result=sync(checkpoint=checkpoint,progress=progress)
    checkpoint()
    return result
