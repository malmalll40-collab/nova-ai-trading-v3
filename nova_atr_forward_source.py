"""Read-only bridge: pinned historical ZIP + verified KRX daily archive.
Offline runner only. No collector, provider, server or research DB writes.
"""
from datetime import date,datetime
import pandas as pd
from forward_shadow import daily_archive as d,collector as c
from krx_calendar_verified import get_krx_calendar
from nova_atr_reviewed_calendar import reviewed_sessions
from krx_publication import local,latest_published
import nova_atr_reversal_research as a
import nova_atr_forward_contract as f

BASE=date(2026,11,25)
FIRST=date(2023,11,27)
SERVICES={'KOSPI':'stk_bydd_trd','KOSDAQ':'ksq_bydd_trd'}

def history(root):
    path=root/'NOVA_KRX_20231126_20261125.zip'
    if a.sha(path)!=f.STOCK_SHA:raise ValueError('HISTORY_DIGEST')
    old=a.panel
    try:
        a.panel=lambda codes:set(f.panel(codes))
        frames,days,_,chosen,digests=a.recent(root)
    finally:a.panel=old
    if digests.get(path.name)!=f.STOCK_SHA or len(days)!=729 or days[0]!='20231127' or days[-1]!='20261125':raise ValueError('HISTORY_SCOPE')
    for m in a.MARKETS:f.verify_panel(m,chosen[m])
    return frames,days,chosen

def unpack(row,day,prior,observed_at):
    got,packed,h,n,meta,stored=row
    if got!=day or stored is None or stored>observed_at or len(packed)>d.MAX_RAW:raise ValueError('ARCHIVE_SCOPE')
    payload=d.verify(bytes(packed),h,day)
    _,manifest=c.convert({s:c.canonical(v) for s,v in payload.items()},day,prior)
    if any(meta.get(k)!=v for k,v in manifest.items()) or sum(manifest['market_counts'].values())!=n:raise ValueError('ARCHIVE_METADATA')
    parts={}
    for m,s in SERVICES.items():
        records=payload[s]['OutBlock_1']
        if any(r['BAS_DD']!=day or r['MKT_NM']!=m for r in records):raise ValueError('STOCK_SCOPE')
        q=pd.DataFrame([tuple(r[k] for k in a.COLS) for r in records],columns=a.NAMES)
        if q.code.duplicated().any():raise ValueError('DUPLICATE_CODE')
        for k in a.NAMES[2:]:q[k]=q[k].map(lambda v:str(v).replace(',','').strip())
        parts[m]=q
    return parts,manifest['market_counts'],h

def observation_window(db):
    if db.execute('SELECT current_database(),current_user').fetchone()!=('neondb','nova_atr_source_reader'):raise ValueError('SOURCE_IDENTITY')
    if db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()!=(False,):raise ValueError('SOURCE_WRITE_PRIVILEGE')
    now=local(db.execute('SELECT clock_timestamp()').fetchone()[0])
    sessions=list(reviewed_sessions(FIRST,now.date()))
    published=latest_published(now,sessions)
    if published is None or published<f.FIRST_ANCHOR or now.date() not in sessions:raise ValueError('NOT_READY')
    opening=local(get_krx_calendar(now.date()).session_open(now.date().isoformat()).to_pydatetime())
    if now>=opening or published!=sessions[-2]:raise ValueError('LATE_OR_UNPUBLISHED')
    days=[x.strftime('%Y%m%d') for x in sessions if BASE<x<=published]
    if len(days)>120:raise ValueError('PILOT_HISTORY_CAP')
    return now,sessions,published,opening,days

def prepare(root,source_dsn,*,cache_dir=None):
    """Return an unpersisted observation batch; XKRX opening is not independently certified."""
    import psycopg
    if root is not None and cache_dir is not None:raise ValueError('HISTORY_MODE')
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='10s'")
        _,_,_,_,required=observation_window(db)
        found=[r[0] for r in db.execute('SELECT day FROM nova_krx_daily_v1.daily WHERE day=ANY(%s) ORDER BY day',(required,)).fetchall()]
        if found!=required:raise ValueError('MISSING_ARCHIVE_DAY')
    if cache_dir is not None:
        from nova_atr_history_cache import load
        frames,old_days,chosen=load(source_dsn,cache_dir)
    elif root is None:
        import tempfile
        from pathlib import Path
        from nova_atr_history_restore import restore
        with tempfile.TemporaryDirectory(prefix='nova-atr-history-') as t:
            frames,old_days,chosen=restore(source_dsn,Path(t))
    else:frames,old_days,chosen=history(root)
    with psycopg.connect(source_dsn,connect_timeout=8) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        now,sessions,published,opening,days=observation_window(db)
        if old_days!=[x.strftime('%Y%m%d') for x in sessions if x<=BASE]:raise ValueError('HISTORY_CALENDAR_MISMATCH')
        prior=dict(d.BASE_COUNTS);hashes=[]
        for day in days:
            row=db.execute('SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s',(day,)).fetchone()
            if row is None:raise ValueError('MISSING_ARCHIVE_DAY')
            parts,prior,h=unpack(row,day,prior,now);hashes.append([day,h])
            for m in a.MARKETS:frames[m]=pd.concat([frames[m],parts[m][parts[m].code.isin(chosen[m])]],ignore_index=True)
        archive_sha=f.digest(dict(history=f.STOCK_SHA,days=hashes))
        now=local(db.execute('SELECT clock_timestamp()').fetchone()[0])
        if now>=opening:raise ValueError('LATE_OR_UNPUBLISHED')
        reports={m:f.observe(frames[m],sessions,now,opening,m,chosen[m],archive_sha) for m in a.MARKETS}
        return dict(state='ATR_PREPARED_RESEARCH_ONLY',policy_sha256=f.POLICY_SHA,prepared_at=now.isoformat(),entry_open=opening.isoformat(),entry_day=opening.date().isoformat(),asof=published.isoformat(),archive_sha256=archive_sha,source_days=hashes,reports=reports,calendar_basis='XKRX_ATR_REVIEWED_HISTORICAL_EXCEPTIONS_NOT_FULLY_CERTIFIED',independent_observation_verified=False,signal_authorized=False,orders_enabled=False)
