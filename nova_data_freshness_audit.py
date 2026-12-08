"""Read-only owner CLI: publication-aware stock/ETF freshness; no provider calls.
A missing receipt never establishes the precise reason a scheduler did not run.
"""
from datetime import date,datetime,timedelta
import argparse,json,os,re
from krx_publication import local,KST,split_sessions
from krx_calendar_verified import get_krx_session_dates

def day(value):
    if type(value) is date:return value
    if isinstance(value,str) and re.fullmatch(r'\d{8}|\d{4}-\d{2}-\d{2}',value):return date.fromisoformat(value)
    raise ValueError('DATE')

def freshness(now,sessions,stored,attempts):
    now=local(now);eligible,deferred=split_sessions(now,sessions)
    base=dict(provider_calls=0,db_write=False,signal_authorized=False,orders_enabled=False)
    if not eligible:return dict(base,state='PUBLICATION_UNCONFIRMED')
    target=eligible[-1]
    got=sorted(set(day(x) for x in stored))
    if any(d>target or (d>=sessions[0] and d not in eligible) for d in got):
        raise ValueError('STORED_DATE_OUTSIDE_PUBLICATION')
    latest=got[-1] if got else None
    missing=[d.isoformat() for d in eligible if latest is not None and d>latest]
    recent_gap=[d.isoformat() for d in eligible if latest is not None and got[0]<=d<=latest and d not in got]
    # Do not infer that dates before the earliest stored receipt were expected.
    states={'STORED','CLAIMED','FAILED','SKIPPED','RUNNING','COMPLETE','PARTIAL'}
    rows=[]
    for a in attempts:
        d=day(a[0]);t=day(a[1]) if a[1] else None
        if d>now.date():raise ValueError('ATTEMPT_DATE')
        rows.append(dict(session_day=d.isoformat(),target_day=t.isoformat() if t else None,
            state=a[2] if a[2] in states else 'OTHER'))
    today=[x for x in rows if x['session_day']==now.date().isoformat()]
    state='CURRENT' if latest==target and not recent_gap else 'GAP_OR_LAG' if latest else 'NO_STORED_RECEIPT'
    return dict(base,state=state,expected_published_day=target.isoformat(),latest_stored_day=latest.isoformat() if latest else None,
        missing_after_latest=missing,internal_gaps_in_review_window=recent_gap,not_yet_published=[d.isoformat() for d in deferred],
        today_attempts=today,latest_attempt=max(rows,key=lambda a:a['session_day']) if rows else None,
        scheduler_evidence='ATTEMPT_RECORDED' if today else 'NO_ATTEMPT_RECORDED',
        exact_failure_cause_verified=False,calendar_verified=True,receipt_content_verified=False)

def read(dsn,now):
    import psycopg
    now=local(now)
    sessions=get_krx_session_dates(now.date()-timedelta(days=60),now.date())
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL statement_timeout='5s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        out={}
        for kind,table in [('stock','nova_krx_daily_v1.daily'),('etf','nova_aae_etf_daily_v1.daily')]:
            if c.execute('SELECT to_regclass(%s)',(table,)).fetchone()==(None,):
                out[kind]=dict(state='TABLE_MISSING',provider_calls=0,db_write=False);continue
            # All identifiers are hardcoded, no untrusted SQL interpolation.
            oldest=sessions[0].strftime('%Y%m%d')
            stored=[r[0] for r in c.execute(f'SELECT day FROM {table} WHERE day >= %s ORDER BY day',(oldest,)).fetchall()]
            if not stored:
                previous=c.execute(f'SELECT max(day) FROM {table}').fetchone()[0]
                if previous:stored=[previous]
            attempts=[]
            if kind=='etf' and c.execute("SELECT to_regclass('nova_aae_etf_daily_v1.attempt')").fetchone()!=(None,):
                attempts=c.execute('SELECT session_day,target_day,state FROM nova_aae_etf_daily_v1.attempt ORDER BY created_at DESC LIMIT 30').fetchall()
            out[kind]=freshness(now,sessions,stored,attempts)
            if kind=='stock':out[kind]['scheduler_evidence']='NOT_INSPECTED'
        return dict(state='FRESHNESS_METADATA_ONLY',checked_at=now.isoformat(),markets=out,provider_calls=0,db_write=False,signal_authorized=False)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--read-only',action='store_true');a=p.parse_args()
    if not a.read_only:p.error('Explicit --read-only required')
    try:print(json.dumps(read(os.environ['DATABASE_URL'],datetime.now(KST)),allow_nan=False))
    except Exception:raise SystemExit('FRESHNESS_AUDIT_UNAVAILABLE') from None
