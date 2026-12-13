"""Fixed historical recovery and opt-in rolling December catch-up."""
from datetime import datetime
import hashlib,json,time
from forward_shadow import etf_daily as e
from nova_aae_max_etf_prefix import verify as verify_proxy
from nova_aae_max_stock_append import DAYS

MAX_PER_SESSION=3
PILOT_SESSION='20261207'
CATCHUP_SESSIONS=('20261208','20261209')
RECOVERY_SESSION='20261210'
REVIEW_SESSIONS=(*CATCHUP_SESSIONS,RECOVERY_SESSION)
ITEMS=e.NS+'.catchup_item'

def rolling_plan(pilot,rows,eligible):
    """Only extend the original contiguous prefix. Never skip an unavailable day."""
    e.require(eligible==sorted(set(eligible)) and eligible[:len(DAYS)]==list(DAYS),'ETF_SCOPE')
    e.require([r[0] for r in rows]==eligible[:len(rows)],'ETF_PREFIX_GAP')
    _,prior=verified_prefix(pilot,rows[:len(DAYS)])
    for d,packed,h,n,p,summary in rows[len(DAYS):]:
        e.require(p==prior and summary.get('rows')==n,'ETF_PRIOR_CHAIN')
        e.require(e.verify(bytes(packed),h,d,p)==summary,'ETF_FULL_READBACK')
        prior=n
    return dict(targets=eligible[len(rows):len(rows)+MAX_PER_SESSION],prior_count=prior)

def window(now,*,recovery=False,rolling=False):
    if not isinstance(now,datetime) or now.utcoffset() is None:return False
    t=now.astimezone(e.stock.KST)
    if rolling:
        if not '20261214'<=t.strftime('%Y%m%d')<='20261230' or not (8,50)<=(t.hour,t.minute)<(22,0):return False
        sessions,eligible,_=e.stock.publication_scope(t)
        return t.date() in sessions and set(DAYS)<=set(eligible)
    allowed=(RECOVERY_SESSION,) if recovery else CATCHUP_SESSIONS
    if t.strftime('%Y%m%d') not in allowed or not 20<=t.hour<22:return False
    sessions,eligible,_=e.stock.publication_scope(t)
    return t.date() in sessions and set(DAYS)<=set(eligible)

def verified_prefix(pilot,rows):
    # Pilot attempt must be the original successful Dec 7 collection, not a
    # locally generated surrogate. This is not independent provenance proof.
    e.require(pilot==('STORED',DAYS[0],None),'PILOT_NOT_CONFIRMED')
    days=[r[0] for r in rows]
    e.require(0<len(days)<=len(DAYS) and days==list(DAYS[:len(days)]),'ETF_PREFIX_GAP')
    prior=e.BASE_COUNT
    for r in rows:
        d,packed,h,n,p,summary=r
        e.require(p==prior,'ETF_PRIOR_CHAIN')
        e.require(e.verify(bytes(packed),h,d,p)==summary,'ETF_FULL_READBACK')
        q=verify_proxy(r,d)
        e.require(q['rows']==n,'ETF_COUNT')
        prior=n
    return days,prior

def plan(pilot,rows):
    days,prior=verified_prefix(pilot,rows)
    return dict(targets=list(DAYS[len(days):len(days)+MAX_PER_SESSION]),prior_count=prior,
                verified_prefix=days,remaining=len(DAYS)-len(days))

class Store:
    def __init__(self,dsn,rolling=False):
        self.dsn=dsn
        self.rolling=rolling
        self.items=e.NS+'.rolling_item' if rolling else ITEMS
    def claim(self,now,identity):
        day=now.astimezone(e.stock.KST).strftime('%Y%m%d')
        with e.stock.tx(self.dsn) as cur:
            cur.execute('SELECT pg_try_advisory_xact_lock(%s)',(e.LOCK,))
            if cur.fetchone()!=(True,):return None,'BUSY'
            cur.execute(f"SELECT state,target_day,error FROM {e.NS}.attempt WHERE session_day=%s",(PILOT_SESSION,))
            pilot=cur.fetchone()
            if pilot!=('STORED',DAYS[0],None):return None,'PILOT_NOT_CONFIRMED'
            cur.execute(f"SELECT 1 FROM {e.NS}.attempt WHERE session_day=%s OR state='CLAIMED' OR error IN ('AUTH_DENIED','RATE_LIMITED') OR (session_day=ANY(%s) AND state='FAILED') LIMIT 1",(day,list(REVIEW_SESSIONS)))
            if cur.fetchone():return None,'HELD_OR_ALREADY_ATTEMPTED'
            cur.execute("SELECT 1 FROM nova_krx_daily_v1.run WHERE status='RUNNING' LIMIT 1")
            if cur.fetchone():return None,'STOCK_COLLECTION_BUSY'
            cur.execute(f'SELECT day,body,digest,rows,prior_count,summary FROM {e.NS}.daily ORDER BY day')
            rows=cur.fetchall()
            if self.rolling:
                cur.execute(f"SELECT 1 FROM {e.NS}.attempt WHERE state='FAILED' LIMIT 1")
                if cur.fetchone():return None,'PRIOR_FAILURE_REVIEW'
                eligible=e.stock.publication_scope(now)[1]
                p=rolling_plan(pilot,rows,eligible)
            else:p=plan(pilot,rows)
            if not p['targets']:return p,None
            e.stock.budget(cur,2*1024*1024*len(p['targets']))
            # Reuse original per-session durable reservation. A batch occupies
            # that day's pilot slot, so ordinary pilot and catch-up cannot overlap.
            cur.execute(f"INSERT INTO {e.NS}.attempt(session_day,identity,target_day,state) VALUES(%s,%s,%s,'CLAIMED') ON CONFLICT DO NOTHING",(day,identity,p['targets'][0]))
            if cur.rowcount!=1:return None,'HELD_OR_ALREADY_ATTEMPTED'
            constraint="target_day ~ '^[0-9]{8}$'" if self.rolling else "target_day IN ('20261127','20261130','20261201','20261202','20261203')"
            cur.execute(f"""CREATE TABLE IF NOT EXISTS {self.items} (
                target_day text PRIMARY KEY CHECK({constraint}),
                session_day text NOT NULL REFERENCES {e.NS}.attempt(session_day),
                state text NOT NULL CHECK(state IN ('CLAIMED','STORED','FAILED','SKIPPED')),
                created_at timestamptz NOT NULL DEFAULT now())""")
            for target in p['targets']:
                cur.execute(f"INSERT INTO {self.items}(target_day,session_day,state) VALUES(%s,%s,'CLAIMED')",(target,day))
        return p,None
    def clear(self,day):
        with e.stock.tx(self.dsn) as cur:
            cur.execute(f"SELECT state FROM {e.NS}.attempt WHERE session_day=%s",(day,))
            if cur.fetchone()!=('CLAIMED',):return False
            cur.execute("SELECT 1 FROM nova_krx_daily_v1.run WHERE status='RUNNING' LIMIT 1")
            return cur.fetchone() is None
    def store(self,session_day,target,packed,h,prior,summary):
        with e.stock.tx(self.dsn) as cur:
            e.stock.budget(cur,len(packed))
            cur.execute(f"SELECT state FROM {e.NS}.attempt WHERE session_day=%s FOR UPDATE",(session_day,))
            e.require(cur.fetchone()==('CLAIMED',),'CATCHUP_CLAIM_LOST')
            cur.execute(f"SELECT state FROM {self.items} WHERE target_day=%s AND session_day=%s FOR UPDATE",(target,session_day))
            e.require(cur.fetchone()==('CLAIMED',),'CATCHUP_ITEM_LOST')
            cur.execute(f'INSERT INTO {e.NS}.daily(day,body,digest,rows,prior_count,summary) VALUES(%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING',(target,packed,h,summary['rows'],prior,json.dumps(summary)))
            e.require(cur.rowcount==1,'CATCHUP_DUPLICATE')
            cur.execute(f'SELECT body,digest,rows,prior_count,summary FROM {e.NS}.daily WHERE day=%s',(target,))
            got=cur.fetchone();e.require(got is not None and bytes(got[0])==packed and got[1:]==(h,summary['rows'],prior,summary),'CATCHUP_READBACK')
            cur.execute(f"UPDATE {self.items} SET state='STORED' WHERE target_day=%s AND state='CLAIMED'",(target,))
            e.require(cur.rowcount==1,'CATCHUP_ITEM_LOST')
        # A separate transaction confirms committed bytes and consensus.
        with e.stock.tx(self.dsn) as cur:
            cur.execute(f'SELECT day,body,digest,rows,prior_count,summary FROM {e.NS}.daily WHERE day=%s',(target,))
            got=cur.fetchone()
            e.require(got is not None and e.verify(bytes(got[1]),got[2],target,got[4])==summary,'CATCHUP_POSTCOMMIT')
            if target in DAYS:verify_proxy(got,target)
    def finish(self,session_day,error,failed):
        with e.stock.tx(self.dsn) as cur:
            if error:
                if failed:cur.execute(f"UPDATE {self.items} SET state='FAILED' WHERE target_day=%s AND session_day=%s AND state='CLAIMED'",(failed,session_day))
                cur.execute(f"UPDATE {self.items} SET state='SKIPPED' WHERE session_day=%s AND state='CLAIMED'",(session_day,))
            else:
                cur.execute(f"SELECT 1 FROM {self.items} WHERE session_day=%s AND state<>'STORED' LIMIT 1",(session_day,))
                e.require(cur.fetchone() is None,'CATCHUP_INCOMPLETE')
            cur.execute(f"UPDATE {e.NS}.attempt SET state=%s,error=%s WHERE session_day=%s AND state='CLAIMED'",('FAILED' if error else 'STORED',error,session_day))
            e.require(cur.rowcount==1,'CATCHUP_CLAIM_LOST')

def run(dsn,key,identity,admit,*,clock=None,request=e.fetch,pause=time.sleep,backend=None,recovery=False,rolling=False):
    """Explicit invocation only, requires trusted caller admission; no retry."""
    clock=clock or (lambda:datetime.now(e.stock.KST))
    report=dict(state='BLOCKED_RESEARCH_ONLY',provider_calls_attempted=0,added_days=[],activation_authorized=False,orders_enabled=False)
    now=clock()
    if not window(now,recovery=recovery,rolling=rolling):return dict(report,reason='OUTSIDE_WINDOW')
    if not dsn or not key or not isinstance(identity,str) or not identity:return dict(report,reason='CONFIGURATION')
    if not admit():return dict(report,reason='ADMISSION_DEFERRED')
    backend=backend or Store(dsn,rolling)
    if not e.LOCAL.acquire(blocking=False):return dict(report,reason='BUSY')
    # Protect same-process stock collector; cross-process manual stock runs
    # remain a deployment blocker until coordination has been reviewed.
    if not e.stock.LOCAL.acquire(blocking=False):
        e.LOCAL.release();return dict(report,reason='STOCK_COLLECTION_BUSY')
    try:
        p,reason=backend.claim(now,identity)
        if reason:return dict(report,reason=reason)
        if not p['targets']:return dict(report,state='COMPLETE' if rolling else 'FIXED_SCOPE_COMPLETE',reason=None)
        session_day=now.astimezone(e.stock.KST).strftime('%Y%m%d')
        prior=p['prior_count'];failed=None;error=None
        try:
            with e.requests.Session() as s:
                for i,target in enumerate(p['targets']):
                    failed=target
                    if i:pause(5)
                    current=clock()
                    if current.astimezone(e.stock.KST).strftime("%Y%m%d")!=session_day or not window(current,recovery=recovery,rolling=rolling) or not admit() or not backend.clear(session_day):
                        raise ValueError('CATCHUP_ADMISSION_STOP')
                    report['provider_calls_attempted']+=1
                    payload=request(s,key,target)
                    summary=e.validate(payload,target,prior);packed,h=e.encode(payload)
                    if target in DAYS:verify_proxy((target,packed,h,summary['rows'],prior,summary),target)
                    e.require(e.verify(packed,h,target,prior)==summary,'CATCHUP_VERIFY')
                    backend.store(session_day,target,packed,h,prior,summary)
                    report['added_days'].append(target);prior=summary['rows']
                    failed=None
        except Exception as exc:
            error=exc.category if isinstance(exc,e.c.ProviderUnavailable) else 'VALIDATION_OR_ADMISSION_OR_STORAGE_FAILED'
        backend.finish(session_day,error,failed)
        return dict(report,state='FAILED' if error else 'PARTIAL_OR_COMPLETE',reason=error)
    finally:
        e.stock.LOCAL.release();e.LOCAL.release()
