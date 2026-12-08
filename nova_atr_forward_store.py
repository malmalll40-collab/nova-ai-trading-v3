"""Restricted insert-only ATR observation storage. No runtime DDL or activation.
Explicit caller invocation only; evidence is not independently qualified.
"""
from datetime import datetime,date
import hashlib,json
from krx_publication import local
import nova_atr_forward_contract as f
TABLE='nova_atr_forward_v1.evidence'
LOCK=601576249

def validate(report):
    if report.get('state')!='ATR_PREPARED_RESEARCH_ONLY' or report.get('policy_sha256')!=f.POLICY_SHA or report.get('orders_enabled') is not False or report.get('signal_authorized') is not False or report.get('independent_observation_verified') is not False:raise ValueError('POLICY')
    now=local(datetime.fromisoformat(report['prepared_at']));op=local(datetime.fromisoformat(report['entry_open']))
    if now>=op or now.date()!=op.date() or report['entry_day']!=op.date().isoformat() or date.fromisoformat(report['asof'])<f.FIRST_ANCHOR or report['asof']>=report['entry_day']:raise ValueError('DATE')
    h=report['archive_sha256'];days=report['source_days']
    if not days or [x[0] for x in days]!=sorted(set(x[0] for x in days)) or days[-1][0]!=report['asof'].replace('-','') or h!=f.digest(dict(history=f.STOCK_SHA,days=days)):raise ValueError('SOURCE')
    if any(len(x)!=2 or len(x[1])!=64 or any(k not in '0123456789abcdef' for k in x[1]) for x in days):raise ValueError('SOURCE_DIGEST')
    if set(report['reports'])!=set(f.PANEL_SHA):raise ValueError('MARKETS')
    seen=set()
    for m,q in report['reports'].items():
        n=q['eligible_history_count']
        if type(n) is not int or not 0<=n<=400 or q['panel_count']!=400 or q['unverified_or_insufficient_count']!=400-n or q['complete_panel_review']!=(n==400) or q['asof']!=report['asof'] or q['policy_sha256']!=f.POLICY_SHA or q['signal_authorized'] is not False or q['orders_enabled'] is not False:raise ValueError('COVERAGE')
        if len(q['rows'])>3*n:raise ValueError('ROW_CAP')
        for x in q['rows']:
            ident=f.digest({k:x[k] for k in ('market','code','anchor','rule','policy_sha256')})
            if x['market']!=m or x['rule'] not in f.RULES or x['id']!=ident or ident in seen or x['receipt_sha256']!=f.receipt_hash(x) or x['policy_sha256']!=f.POLICY_SHA or x['archive_sha256']!=h or x['signal_day']!=report['asof'].replace('-','') or x['observed_at']!=report['prepared_at'] or x['expected_open_at']!=report['entry_open'] or x['expected_entry_day']!=report['entry_day'].replace('-','') or x['orders_enabled'] is not False or x['signal_authorized'] is not False:raise ValueError('CANDIDATE')
            seen.add(ident)
    packed=json.dumps(report,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if not 0<len(packed)<=2097152:raise ValueError('SIZE')
    return now,op,packed,hashlib.sha256(packed).hexdigest()

def persist(dsn,report):
    import psycopg
    now,op,packed,h=validate(report)
    with psycopg.connect(dsn,connect_timeout=5) as db:
        db.execute("SET LOCAL statement_timeout='10s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        if db.execute('SELECT current_database(),current_user').fetchone()!=('nova_research','nova_atr_writer'):raise ValueError('WRITER_IDENTITY')
        if db.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()!=(True,):raise ValueError('STORE_BUSY')
        actual=local(db.execute('SELECT clock_timestamp()').fetchone()[0])
        if not 0<=(actual-now).total_seconds()<=120 or actual>=op:raise ValueError('CLOCK_OR_LATE')
        if db.execute(f'SELECT 1 FROM {TABLE} WHERE entry_day=%s',(op.date(),)).fetchone():raise ValueError('IMMUTABLE_DAY_EXISTS')
        db.execute(f'INSERT INTO {TABLE}(entry_day,prepared_at,entry_open,digest,packed) VALUES(%s,%s,%s,%s,%s)',(op.date(),now,op,h,packed))
    with psycopg.connect(dsn,connect_timeout=5) as db:
        row=db.execute(f'SELECT digest,packed,stored_at FROM {TABLE} WHERE entry_day=%s',(op.date(),)).fetchone()
        if row is None or row[0]!=h or bytes(row[1])!=packed or not now<=local(row[2])<op:raise ValueError('READBACK')
    return dict(state='ATR_EVIDENCE_READBACK_OK',entry_day=op.date().isoformat(),digest=h,stored_at=row[2].isoformat(),candidate_count=sum(len(q['rows']) for q in report['reports'].values()),independent_observation_verified=False,orders_enabled=False,signal_authorized=False)
