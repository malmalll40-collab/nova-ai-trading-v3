"""Read-only ATR outcome replay against immutable, pre-open recorded batches.
No scheduling, new providers, order actions or outcome writes.
"""
import hashlib,json,math
from collections import Counter,defaultdict
from datetime import date
import pandas as pd
import nova_atr_forward_contract as f
import nova_atr_forward_source as src
import nova_atr_forward_store as store
from krx_publication import local,latest_published
from krx_calendar_verified import get_krx_session_dates

def read_batch(row):
    day,prepared,opening,h,packed,stored=row
    raw=bytes(packed)
    if not 0<len(raw)<=2097152 or hashlib.sha256(raw).hexdigest()!=h:raise ValueError('BATCH_DIGEST')
    q=json.loads(raw)
    now,op,canonical,digest=store.validate(q)
    if canonical!=raw or digest!=h or now!=prepared or op!=opening or day!=op.date() or not now<=local(stored)<op or (stored-now).total_seconds()>120:raise ValueError('BATCH_RECEIPT')
    return q

def replay_batch(q,frames,days,hashes,stored_times,stored_at):
    source=[x for x in hashes if x[0]<=q['asof'].replace('-','')]
    if source!=q['source_days'] or any(stored_times[d]>stored_at for d,_ in source):raise ValueError('SOURCE_REVISION_OR_LATE')
    result=[]
    for m,report in q['reports'].items():
        for x in report['rows']:
            code=x['code'];signal=x['signal_day'];entry=x['expected_entry_day']
            if entry not in days:
                o=dict(state='AWAITING_PUBLISHED_ENTRY',entry=None,orders_enabled=False)
            else:
                g=frames[m];g=g[(g.code==code)&(g.day>=signal)]
                if g.empty:
                    o=dict(state='PENDING_OR_DATA_BREAK',entry=None,orders_enabled=False)
                else:o=f.settle(x,g,days)
                if o['state']=='PENDING_OR_DATA_BREAK' and days.index(days[-1])-days.index(entry)>=f.a.HOLD-1:
                    o['state']='UNRESOLVED_MATURE'
            result.append(dict(id=x['id'],rule=x['rule'],market=m,code=code,signal_day=signal,expected_entry_day=entry,receipt_sha256=x['receipt_sha256'],**o))
    return result

def summarize(rows):
    ids=[x['id'] for x in rows]
    if len(ids)!=len(set(ids)):raise ValueError('DUPLICATE_CANDIDATE')
    by=defaultdict(list)
    for x in rows:by[x['rule']].append(x)
    result={}
    for rule in f.RULES:
        r=by[rule];done=[x for x in r if x['state'] in ('STOP','TARGET','TIME')]
        if any(not math.isfinite(x['net_pct']) or not math.isfinite(x['stress_pct']) for x in done):raise ValueError('OUTCOME_NUMBER')
        n=len(done);result[rule]=dict(observed=len(r),states=dict(Counter(x['state'] for x in r)),resolved=n,win_pct=100*sum(x['net_pct']>0 for x in done)/n if n else None,mean_net_pct=sum(x['net_pct'] for x in done)/n if n else None,mean_stress_pct=sum(x['stress_pct'] for x in done)/n if n else None,worst_net_pct=min((x['net_pct'] for x in done),default=None))
    return result

def run(source_dsn,research_dsn):
    import psycopg
    batches=[]
    with psycopg.connect(research_dsn,connect_timeout=5) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='15s'")
        if db.execute('SELECT current_database(),current_user').fetchone()!=('nova_research','nova_atr_writer'):raise ValueError('READER_IDENTITY')
        for row in db.execute(f'SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {store.TABLE} ORDER BY entry_day LIMIT 121'):
            batches.append((read_batch(row),row[-1]))
        if len(batches)>120:raise ValueError('BATCH_CAP')
    if not batches:return dict(state='NO_OBSERVATION_BATCHES',observed_batches=0,summary=summarize([]),independent_observation_verified=False,orders_enabled=False,provider_calls=0)
    codes={m:{x['code'] for q,_ in batches for x in q['reports'][m]['rows']} for m in f.PANEL_SHA}
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute('SELECT current_database(),current_user').fetchone()!=('neondb','nova_atr_source_reader'):raise ValueError('SOURCE_IDENTITY')
        if db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()!=(False,):raise ValueError('SOURCE_WRITE_PRIVILEGE')
        now=local(db.execute('SELECT clock_timestamp()').fetchone()[0])
        if any(stored>now for _,stored in batches):raise ValueError('CLOCK_SKEW')
        sessions=list(get_krx_session_dates(src.BASE,now.date()))
        published=latest_published(now,sessions)
        if published is None:raise ValueError('NO_PUBLISHED_DAY')
        days=[d.strftime('%Y%m%d') for d in sessions if src.BASE<d<=published]
        if len(days)>150:raise ValueError('OUTCOME_HISTORY_CAP')
        prior=dict(src.d.BASE_COUNTS);hashes=[];times={};parts={m:[] for m in codes}
        for day in days:
            row=db.execute('SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s',(day,)).fetchone()
            if row is None:raise ValueError('MISSING_ARCHIVE_DAY')
            data,prior,h=src.unpack(row,day,prior,now);hashes.append([day,h]);times[day]=row[-1]
            for m in codes:parts[m].append(data[m][data[m].code.isin(codes[m])])
    frames={m:pd.concat(v,ignore_index=True) if v else pd.DataFrame(columns=f.a.NAMES) for m,v in parts.items()}
    rows=[]
    for q,stored in batches:rows.extend(replay_batch(q,frames,days,hashes,times,stored))
    return dict(state='ATR_OUTCOME_READ_ONLY',asof=published.isoformat(),observed_batches=len(batches),complete_panel_batches=sum(all(r['complete_panel_review'] for r in q['reports'].values()) for q,_ in batches),summary=summarize(rows),rows=rows,independent_observation_verified=False,signal_authorized=False,orders_enabled=False,provider_calls=0)
