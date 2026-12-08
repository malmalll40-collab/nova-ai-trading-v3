"""Bounded prospective-style outcome audit of stored Samsung strength evidence.

Frozen exploratory rule: positive 5-day native strength change AND latest
strength above its 5-day mean. Compare with all eligible observations, never
a marketwide performance claim. Enter only at a verified session open strictly
after DB storage; next 5 completed/published KRX sessions, no imputed outcomes.
No calls to a broker, writes, recommendations, or orders.
"""
from datetime import date,datetime,timedelta
from decimal import Decimal
from krx_publication import local
from krx_calendar_verified import get_krx_calendar,get_krx_session_dates
from nova_kiwoom_strength_chart import project,SYMBOL
from nova_kiwoom_native_evidence_store import TABLE,MAX_ENVELOPE_BYTES,MAX_ROWS
from nova_hybrid_archive_preview import history_rows
from forward_shadow.daily_archive import publication_scope

VERSION='NOVA-KIWOOM-FORWARD-OUTCOMES-V1'
HORIZON=5
COST=Decimal('0.0015')
MIN_INDEPENDENT=30
MIN_GROUP=10

def base():
    return dict(version=VERSION,symbol=SYMBOL,research_only=True,signal_authorized=False,
                orders_enabled=False,provider_calls=0,db_write=False,scope_verified=False,
                unit_verified=False,independent_holdout=False,performance_established=False,
                horizon_sessions=HORIZON,round_trip_cost_bps=30,
                min_independent_outcomes=MIN_INDEPENDENT,min_group_outcomes=MIN_GROUP,pilot_cap=MAX_ROWS,
                rule='positive strength change and latest above trailing mean')

def decision(projection):
    return (Decimal(projection['change5_native_points'])>0 and
            Decimal(projection['latest_native_strength'])>Decimal(projection['mean5_native_strength']))

def plan(projection,now,calendar=None,sessions=None):
    now=local(now)
    stored=local(datetime.fromisoformat(projection['stored_at']))
    if stored>now:raise ValueError('NOT_YET_STORED')
    cal=calendar or get_krx_calendar(stored.date())
    days=list(sessions if sessions is not None else get_krx_session_dates(stored.date()-timedelta(days=10),stored.date()+timedelta(days=20)))
    if days!=sorted(set(days)):raise ValueError('CALENDAR')
    for i,d in enumerate(days):
        if d<=date.fromisoformat(projection['asof']) or d<stored.date():continue
        opened=local(cal.session_open(d.isoformat()).to_pydatetime())
        if opened<=stored:continue
        if i==0 or len(days[i:i+HORIZON])!=HORIZON:raise ValueError('CALENDAR_WINDOW')
        return days[i-1:i+HORIZON]
    raise ValueError('ENTRY_WINDOW')

def outcome(rows,days):
    if len(days)!=HORIZON+1 or len(rows)!=len(days) or [r['day'] for r in rows]!=[d.isoformat() for d in days]:
        raise ValueError('HISTORY_GAP')
    for i,r in enumerate(rows):
        if r['symbol']!=SYMBOL or any(type(r[k]) is not int for k in ('Open','High','Low','Close','Volume','shares','delta')):
            raise ValueError('BAR_SCOPE')
        if not 0<r['Low']<=min(r['Open'],r['Close'])<=max(r['Open'],r['Close'])<=r['High'] or r['Volume']<=0 or r['shares']<=0:
            raise ValueError('INVALID_BAR')
        if i and (r['Close']-r['delta']!=rows[i-1]['Close'] or r['shares']!=rows[i-1]['shares']):
            raise ValueError('PRICE_CHAIN_OR_SHARE_CHANGE')
    entry=Decimal(rows[1]['Open']);exit=Decimal(rows[-1]['Close'])
    net=(exit*(1-COST)/(entry*(1+COST))-1)*100
    mae=(Decimal(min(r['Low'] for r in rows[1:]))/entry-1)*100
    return dict(net_pct=str(net.quantize(Decimal('.0001'))),mae_pct=str(mae.quantize(Decimal('.0001'))),
                clean=net>=3 and mae>-5,positive=net>0)

def compare(items):
    """Descriptive, non-overlapping cohort counts. Not a calibrated probability.
    Withhold rate/return summaries below the predeclared per-group sample floor.
    """
    matured=[r for r in items if r['state']=='OUTCOME_MATURED']
    def group(rows):
        n=len(rows)
        out=dict(n=n,positive=sum(r['positive'] for r in rows),clean=sum(r['clean'] for r in rows),
                 adverse=sum(Decimal(r['mae_pct'])<=-5 for r in rows),
                 positive_rate_pct=None,clean_rate_pct=None,mean_net_pct=None,
                 sufficient_for_descriptive_rates=n>=MIN_GROUP)
        if n>=MIN_GROUP:
            out.update(positive_rate_pct=str((Decimal(out['positive'])*100/n).quantize(Decimal('.01'))),
                       clean_rate_pct=str((Decimal(out['clean'])*100/n).quantize(Decimal('.01'))),
                       mean_net_pct=str((sum(Decimal(r['net_pct']) for r in rows)/n).quantize(Decimal('.0001'))))
        return out
    a=group([r for r in matured if r['candidate']])
    b=group([r for r in matured if not r['candidate']])
    all_group=group(matured)
    counts={state:sum(r['state']==state for r in items) for state in
            ('OUTCOME_MATURED','OUTCOME_NOT_YET_PUBLISHED','OUTCOME_UNAVAILABLE','OVERLAP_EXCLUDED')}
    return dict(all_eligible=all_group,candidate=a,noncandidate=b,counts=counts,
                comparison_sample_sufficient=len(matured)>=MIN_INDEPENDENT and min(a['n'],b['n'])>=MIN_GROUP,
                uplift_verified=False,independent_holdout=False,performance_established=False,
                pilot_cap_prevents_statistical_validation=MAX_ROWS<MIN_INDEPENDENT)

def audit(projections,*,now,published,load,planner=plan):
    result=base();items=[];last_end=None
    if len(projections)>MAX_ROWS:raise ValueError('PILOT_CAP')
    for p in sorted(projections,key=lambda x:x['stored_at']):
        if p.get('state')!='STORED_RESEARCH_ONLY' or p.get('symbol')!=SYMBOL:raise ValueError('PROJECTION')
        days=planner(p,now)
        entry,end=days[1],days[-1]
        item=dict(asof=p['asof'],stored_at=p['stored_at'],entry_day=entry.isoformat(),exit_day=end.isoformat(),candidate=decision(p))
        if last_end is not None and entry<=last_end:
            item['state']='OVERLAP_EXCLUDED'
        elif not all(d.strftime('%Y%m%d') in published for d in days):
            item['state']='OUTCOME_NOT_YET_PUBLISHED'
            last_end=end
        else:
            last_end=end
            try:
                rows=[load(d) for d in days]
                item.update(outcome(rows,days),state='OUTCOME_MATURED')
            except (ValueError,KeyError,TypeError):item['state']='OUTCOME_UNAVAILABLE'
        items.append(item)
    mature=[r for r in items if r['state']=='OUTCOME_MATURED']
    candidate=[r for r in mature if r['candidate']]
    result.update(state='PILOT_DESCRIPTIVE_ONLY' if items else 'NO_EVIDENCE',observations=len(items),
                  matured=len(mature),candidate_matured=len(candidate),rows=items,comparison=compare(items),
                  independent_sample_sufficient=len(mature)>=MIN_INDEPENDENT,
                  performance_established=False)
    return result

def read(dsn,now):
    import psycopg
    now=local(now)
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL statement_timeout='5s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        if c.execute('SELECT to_regclass(%s)',(TABLE,)).fetchone()==(None,):
            return dict(base(),state='NO_EVIDENCE',observations=0,matured=0,candidate_matured=0,rows=[],comparison=compare([]),independent_sample_sufficient=False)
        records=c.execute(f"""SELECT e.day,e.kind,e.observed_at,e.digest,
               CASE WHEN octet_length(e.body)<=%s THEN e.body ELSE NULL END,e.stored_at,COALESCE((to_jsonb(a)->>'extra_strength_claimed_at')::timestamptz,a.claimed_at)
               FROM {TABLE} e LEFT JOIN public.nova_kiwoom_auth_probe_v1 a ON a.day=e.day
               WHERE e.kind='strength' ORDER BY e.day LIMIT %s""",(MAX_ENVELOPE_BYTES,MAX_ROWS+1)).fetchall()
        if len(records)>MAX_ROWS:raise ValueError('PILOT_CAP')
        projections=[project(row,now=now) for row in records]
        published=set(publication_scope(now)[1])
        cached={}
        def load(d):
            day=d.strftime('%Y%m%d')
            if day not in cached:
                row=c.execute('SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000',(day,)).fetchone()
                if row is None:raise ValueError('ARCHIVE_MISSING')
                cached[day]=history_rows(row,day,{SYMBOL})[SYMBOL]
            return cached[day]
        return audit(projections,now=now,published=published,load=load)

if __name__=='__main__':
    import os,json
    from krx_publication import KST
    try:print(json.dumps(read(os.environ['DATABASE_URL'],datetime.now(KST)),allow_nan=False))
    except Exception:
        print(json.dumps(dict(base(),state='READBACK_BLOCKED')))
        raise SystemExit(1) from None
