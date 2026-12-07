"""Fixed Dec 4 market-wide official history coverage audit, no signal or orders.
Read immutable monthly chunks once and verify daily stage digests. Use bounded
compact tuples and report aggregate coverage only. Existing strict policy
remains unchanged; recent contiguous suffix length is diagnostic.
"""
from collections import Counter,defaultdict
from datetime import date
import csv,io,json,os,re
import research_krx_archive as archive
from krx_calendar_verified import get_krx_calendar
from nova_official_swing_input import session_window,require,WINDOW,BASE
from nova_official_swing_readback import options,scope,DAY,DAYS,FINAL_DIGEST
from research_v30.volume_daily_stage import verify
FIELDS=('TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','ACC_TRDVOL','LIST_SHRS','CMPPREVDD_PRC')
MARKETS=('KOSPI','KOSDAQ')

def values(r):
    try:
        v=tuple(int(str(r[k]).replace(',','')) for k in FIELDS)
        o,h,l,c,vol,shares,delta=v
        return v if 0<l<=min(o,c)<=max(o,c)<=h and vol>0 and shares>0 else None
    except (KeyError,ValueError,TypeError,OverflowError):return None

def add(history,market,code,day,v):
    require(market in MARKETS and isinstance(code,str) and re.fullmatch('[0-9A-Z]{6}',code),'ROW_ID')
    key=(market,code)
    require(day not in history[key],'DUPLICATE_ROW')
    history[key][day]=v

def classify(by_day,days):
    reason=None;prev=None;suffix=0;reasons=set()
    for d in days:
        r=by_day.get(d)
        if d not in by_day:
            reasons.add('HISTORY_GAP');prev=None;suffix=0;continue
        if r is None:
            reasons.add('INVALID_OR_INACTIVE');prev=None;suffix=0;continue
        if prev is None:suffix=1
        else:
            price_break=r[3]-r[6]!=prev[3]
            share_break=r[5]!=prev[5]
            if price_break:reasons.add('PRICE_CHAIN_BREAK')
            if share_break:reasons.add('SHARE_CHANGE')
            suffix=1 if price_break or share_break else suffix+1
        prev=r
    for reason in ('HISTORY_GAP','INVALID_OR_INACTIVE','PRICE_CHAIN_BREAK','SHARE_CHANGE'):
        if reason in reasons:break
    else:reason='READY'
    return reason,suffix,reasons

def summarize(history,days):
    out={}
    for market in MARKETS:
        states=Counter();issues=Counter();suffix=Counter()
        keys=[k for k,r in history.items() if k[0]==market and days[-1] in r]
        for k in keys:
            reason,n,flags=classify(history[k],days)
            states[reason]+=1;issues.update(flags)
            for threshold in (20,65,84,110):
                if n>=threshold:suffix[str(threshold)]+=1
        out[market]=dict(latest_inventory=len(keys),strict_ready=states['READY'],
                         primary_exclusions={k:v for k,v in sorted(states.items()) if k!='READY'},
                         overlapping_issues=dict(sorted(issues.items())),
                         recent_clean_suffix_at_least={str(k):suffix[str(k)] for k in (20,65,84,110)})
    return out

def run(dsn):
    import psycopg
    options(dsn)
    days=session_window(get_krx_calendar(date.fromisoformat(DAY)),DAY)
    require(tuple(d for d in days if d>BASE)==DAYS,'SESSIONS')
    wanted={d for d in days if d<=BASE};months={d[:6] for d in wanted}
    history=defaultdict(dict)
    with psycopg.connect(dsn,dbname='neondb',connect_timeout=10) as c:
        scope(c,'neondb')
        require(c.execute("SELECT has_table_privilege(current_user,'nova_energy_pro_archive_read.chunk','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),'READONLY')
        records=c.execute('SELECT body,coverage FROM nova_energy_pro_archive_read.manifest LIMIT 2').fetchall()
        require(len(records)==1,'MANIFEST')
        m=archive.manifest(bytes(records[0][0]))
        require(archive.sha(bytes(records[0][1]))==m['coverage_sha256'],'COVERAGE')
        members=c.execute('SELECT name,rows,sha FROM nova_energy_pro_archive_read.verified_member').fetchall()
        require(len(members)==len(m['members']) and all(n in m['members'] and r==m['members'][n]['rows'] and h==m['members'][n]['sha256'] for n,r,h in members),'MEMBERS')
        chunks=[x for x in m['chunks'] if x['market'] in MARKETS and x['month'] in months]
        require(len(chunks)<=16 and {(x['market'],x['month']) for x in chunks}=={(market,month) for market in MARKETS for month in months},'CHUNKS')
        for x in chunks:
            r=c.execute('SELECT body FROM nova_energy_pro_archive_read.chunk WHERE name=%s',(x['file'],)).fetchone()
            require(r is not None,'CHUNK_MISSING')
            body=archive.chunk(bytes(r[0]),x)
            for row in csv.DictReader(io.StringIO(body.decode('utf-8-sig'),newline='')):
                d=row['BAS_DD']
                if d not in wanted:continue
                require(row['market']==row['MKT_NM']==x['market'],'MARKET')
                add(history,x['market'],row['ISU_CD'],d,values(row))
            require(len(history)<=10000,'INVENTORY_LIMIT')
    count=0
    with psycopg.connect(dsn,connect_timeout=10) as c:
        scope(c,'nova_research')
        for day in DAYS:
            iso=date.fromisoformat(day).isoformat()
            q=verify(c,iso,FINAL_DIGEST if day==DAY else None)
            records=c.execute('SELECT market,code,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code',(iso,)).fetchall()
            require(len(records)==q['stock_rows'],'DAILY_COUNT')
            count+=len(records)
            for market,code,p in records:add(history,market,code,day,values(p))
    require(count==19401 and len(history)<=10000,'STAGE_TOTAL')
    out=summarize(history,days)
    require(sum(x['latest_inventory'] for x in out.values())==2772,'LATEST_COUNT')
    from nova_official_market_nonoverlap import audit
    comparison=audit(history,days,classify)
    return dict(comparison=comparison,state='MARKET_COVERAGE_READBACK_COMPLETE',day=DAY,first_day=days[0],sessions=WINDOW,
                markets=out,verified_stage_rows=count,provider_calls=0,minute_calls=0,db_write=False,
                independent_inventory_verified=False,research_only=True,signal_authorized=False,orders_enabled=False)

if __name__=='__main__':
    try:print(json.dumps(run(os.environ['NOVA_VOLUME_RESEARCH_DSN']),allow_nan=False))
    except Exception as e:
        print(json.dumps(dict(state='MARKET_COVERAGE_BLOCKED',error_type=type(e).__name__,provider_calls=0,orders_enabled=False)))
        raise SystemExit(1) from None
