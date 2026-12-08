"""Read-only verified input loader for fixed-panel forward research.
Checks immutable archive manifest/chunks and daily staging payload digests.
No broker calls, source writes, scheduler, or prospective authorization.
"""
from datetime import date,datetime
from krx_publication import local
from krx_calendar_verified import get_krx_session_dates
from nova_breadth_forward_snapshot import PANEL,SEED_START,digest,prepare,schedule
from nova_official_swing_input import BASE,FIELDS,REVIEWED_CLOSURES,collect_old_rows,require
from nova_official_swing_readback import options,scope,DAY,FINAL_DIGEST
from nova_official_long_window import panel
from nova_official_market_coverage import values
from research_v30.volume_daily_stage import verify
import research_krx_archive as archive

MAX_STAGE_DAYS=75
MAX_CHUNKS=68

def reviewed_days(asof):
    days=[d.strftime('%Y%m%d') for d in get_krx_session_dates(date.fromisoformat(SEED_START),date.fromisoformat(asof))
          if d.strftime('%Y%m%d') not in REVIEWED_CLOSURES]
    require(days and days[0]==SEED_START and days[-1]==asof and days==sorted(set(days)) and len(days)<=720,'INPUT_CALENDAR')
    return days

def add(history,s,day,row):
    require(s in history and day not in history[s],'DUPLICATE_OR_SCOPE')
    history[s][day]=row

def verified_daily(c,history,day,cutoff):
    iso=date.fromisoformat(day).isoformat()
    row=c.execute('SELECT digest,received_at FROM nova_volume_stage.snapshot WHERE day=%s',(iso,)).fetchone()
    require(row is not None and row[1] is not None and local(row[1])<=cutoff,'STAGE_NOT_AVAILABLE_AT_CUTOFF')
    q=verify(c,iso,FINAL_DIGEST if day==DAY else row[0])
    require(q['payload_sha256']==row[0] and q['index_rows']==2 and 0<q['stock_rows']<=10000,'STAGE_DIGEST')
    records=c.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s AND code=ANY(%s)',(iso,[s[:6] for s in PANEL])).fetchall()
    for code,market,p in records:
        require(market in ('KOSPI','KOSDAQ'),'MARKET')
        s=code+('.KS' if market=='KOSPI' else '.KQ')
        if s not in history:continue
        require(p['ISU_CD']==code and p['market']==market and p['BAS_DD']==day,'ROW_ID')
        add(history,s,day,values(p))
    return dict(day=day,digest=row[0],received_at=local(row[1]).isoformat(),stock_rows=q['stock_rows'])

def load(dsn,asof,*,now):
    import psycopg
    now=local(now)
    options(dsn)
    require(date.fromisoformat(asof)<now.date() and asof>=DAY,'CUTOFF')
    days=reviewed_days(asof)
    new=[d for d in days if d>BASE];old=set(days)-set(new)
    require(0<len(new)<=MAX_STAGE_DAYS,'STAGE_CAP')
    history={s:{} for s in PANEL};daily=[]
    with psycopg.connect(dsn,connect_timeout=10) as c:
        scope(c,'nova_research')
        inventory=c.execute('SELECT code,market FROM nova_volume_stage.stock WHERE day=%s',(date.fromisoformat(DAY).isoformat(),)).fetchall()
        inv={code+('.KS' if market=='KOSPI' else '.KQ') for code,market in inventory if market in ('KOSPI','KOSDAQ') and len(code)==6 and code.isascii() and code.isdigit()}
        require(tuple(panel(inv))==PANEL,'FROZEN_PANEL_MISMATCH')
        for day in new:daily.append(verified_daily(c,history,day,now))
    months={d[:6] for d in old};chunk_evidence=[]
    with psycopg.connect(dsn,dbname='neondb',connect_timeout=10) as c:
        scope(c,'neondb')
        require(c.execute("SELECT has_table_privilege(current_user,'nova_energy_pro_archive_read.chunk','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),'MIRROR_READONLY')
        records=c.execute('SELECT body,coverage FROM nova_energy_pro_archive_read.manifest LIMIT 2').fetchall()
        require(len(records)==1,'MANIFEST')
        m=archive.manifest(bytes(records[0][0]))
        require(archive.sha(bytes(records[0][1]))==m['coverage_sha256'],'COVERAGE')
        members=c.execute('SELECT name,rows,sha FROM nova_energy_pro_archive_read.verified_member').fetchall()
        require(len(members)==len(m['members']) and all(n in m['members'] and r==m['members'][n]['rows'] and h==m['members'][n]['sha256'] for n,r,h in members),'MEMBERS')
        chunks=[x for x in m['chunks'] if x['market'] in ('KOSPI','KOSDAQ') and x['month'] in months]
        require(len(chunks)<=MAX_CHUNKS and len(chunks)==2*len(months) and {(x['market'],x['month']) for x in chunks}=={(market,month) for market in ('KOSPI','KOSDAQ') for month in months},'CHUNKS')
        for x in sorted(chunks,key=lambda x:(x['market'],x['month'])):
            market=x['market'];suffix='.KS' if market=='KOSPI' else '.KQ'
            r=c.execute('SELECT body FROM nova_energy_pro_archive_read.chunk WHERE name=%s',(x['file'],)).fetchone()
            require(r is not None,'CHUNK_MISSING')
            body=archive.chunk(bytes(r[0]),x)
            chunk_evidence.append(dict(name=x['file'],sha256=archive.sha(body)))
            batch=collect_old_rows(body,market,{s for s in PANEL if s.endswith(suffix)},old)
            for s,rr in batch.items():
                for row in rr:
                    day=row['day'].replace('-','')
                    v=tuple(row[k] for k in (*FIELDS,'shares','delta'))
                    o,h,l,p,vol,shares,delta=v
                    add(history,s,day,v if all(type(k) is int for k in v) and 0<l<=min(o,p)<=max(o,p)<=h and vol>0 and shares>0 else None)
    evidence=dict(manifest_sha256=archive.sha(bytes(records[0][0])),chunks=chunk_evidence,daily=daily)
    report=dict(state='VERIFIED_ARCHIVE_INPUT_READBACK',asof=asof,sessions=len(days),symbols=len(PANEL),
                panel_sha256=digest(PANEL),input_sha256=digest({s:[history[s].get(d) for d in days] for s in PANEL}),
                evidence_sha256=digest(evidence),source_evidence=evidence,
                archive_integrity_verified=True,independent_inventory_verified=False,
                historical_availability_verified=False,prospective_qualified=False,provider_calls=0,db_write=False,
                research_only=True,signal_authorized=False,orders_enabled=False)
    return history,days,report

def prepare_verified(dsn,*,now):
    asof,_=schedule(now)
    history,days,report=load(dsn,asof,now=now)
    from krx_publication import KST
    snapshot=prepare(history,days,now=datetime.now(KST))
    require(snapshot['asof']==asof and snapshot['input_sha256']==report['input_sha256'],'INPUT_CHANGED')
    # Caller must still enforce frozen policy source and persist input evidence.
    return snapshot,report

def historical_readback(dsn):
    from krx_publication import KST
    _,_,q=load(dsn,DAY,now=datetime.now(KST))
    q.pop('source_evidence')
    return q
