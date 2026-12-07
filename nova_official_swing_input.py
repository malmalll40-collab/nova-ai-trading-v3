"""Official-only swing input pilot; no KIS or minute requests, no signal promotion.
Bounded multi-symbol replay on verified archive chunks and daily records.
Reject gaps, inactive bars, price discontinuities and share changes.
"""
from datetime import date
import csv,io,re
import pandas as pd
from krx_calendar_verified import get_krx_calendar
from recommendation_freshness import targets
import research_krx_archive as archive
from nova_hybrid_archive_preview import history_rows
from forward_shadow.daily_archive import publication_scope

BASE='20261125'
WINDOW=110
SUPPORTED_WINDOWS=(110,330,420,550,650)
MAX_DAILY_PAYLOADS=110
FIELDS=('Open','High','Low','Close','Volume')
def require(ok,code):
    if not ok:raise ValueError(code)

# KRX announced these two exceptional closures on 2026-05-20.
# https://www.yna.co.kr/amp/view/AKR20260520064251008
# https://strn.krx.co.kr/corebbs5/BHPSTRN0401/list
# Scoped to official swing research; never infer holidays from missing rows.
REVIEWED_CLOSURES=frozenset(('20260603','20260717'))

def session_window(cal,target,count=WINDOW):
    require(target not in REVIEWED_CLOSURES and cal.is_session(date.fromisoformat(target).isoformat()),'TARGET_NOT_SESSION')
    days=[target];cursor=target
    for _ in range(count+len(REVIEWED_CLOSURES)):
        if len(days)==count:break
        previous=cal.previous_session(cursor).strftime('%Y%m%d')
        require(previous<cursor,'CALENDAR_ORDER')
        cursor=previous
        if cursor not in REVIEWED_CLOSURES:days.insert(0,cursor)
    require(len(days)==count,'CALENDAR_WINDOW')
    return days

def validate(rows,days,symbol,*,window=WINDOW):
    require(window in SUPPORTED_WINDOWS and len(days)==window and days==sorted(set(days)),'CALENDAR_WINDOW')
    require(len(rows)==len(days) and [r['day'] for r in rows]==days,'HISTORY_GAP')
    require(all(r['symbol']==symbol for r in rows),'SYMBOL_SCOPE')
    for i,r in enumerate(rows):
        o,h,l,c,v=(r[k] for k in FIELDS)
        require(all(type(r[k]) is int for k in (*FIELDS,'shares','delta')) and 0<l<=min(o,c)<=max(o,c)<=h and v>0 and r['shares']>0,'INVALID_BAR')
        if i:
            require(c-r['delta']==rows[i-1]['Close'],'PRICE_CHAIN_BREAK')
            require(r['shares']==rows[i-1]['shares'],'SHARE_CHANGE')
    return pd.DataFrame([{k:r[k] for k in FIELDS} for r in rows],index=pd.DatetimeIndex(days))

def old_rows(body,market,symbol,wanted):
    fields=dict(Open='TDD_OPNPRC',High='TDD_HGPRC',Low='TDD_LWPRC',Close='TDD_CLSPRC',Volume='ACC_TRDVOL',shares='LIST_SHRS',delta='CMPPREVDD_PRC')
    out=[]
    for r in csv.DictReader(io.StringIO(body.decode('utf-8-sig'),newline='')):
        if r['ISU_CD']!=symbol[:6] or r['BAS_DD'] not in wanted:continue
        require(r['market']==market and r['MKT_NM']==market,'MARKET')
        vals={k:int(r[v].replace(',','')) for k,v in fields.items()}
        out.append(dict(symbol=symbol,day=date.fromisoformat(r['BAS_DD']).isoformat(),**vals))
    return out

MAX_BATCH=60

def collect_old_rows(body,market,wanted_symbols,wanted_days):
    # Parse each verified monthly chunk once for the bounded panel.
    fields=dict(Open='TDD_OPNPRC',High='TDD_HGPRC',Low='TDD_LWPRC',Close='TDD_CLSPRC',Volume='ACC_TRDVOL',shares='LIST_SHRS',delta='CMPPREVDD_PRC')
    suffix='.KS' if market=='KOSPI' else '.KQ'
    out={s:[] for s in wanted_symbols}
    for r in csv.DictReader(io.StringIO(body.decode('utf-8-sig'),newline='')):
        symbol=r['ISU_CD']+suffix
        if symbol not in out or r['BAS_DD'] not in wanted_days:continue
        require(r['market']==market and r['MKT_NM']==market,'MARKET')
        try:vals={k:int(r[v].replace(',','')) for k,v in fields.items()}
        except (KeyError,TypeError,ValueError,AttributeError):
            # Keep the invalid observation so validation cannot treat it as a
            # complete valid history. Never repair or impute a price.
            vals={k:None for k in fields}
        out[symbol].append(dict(symbol=symbol,day=date.fromisoformat(r['BAS_DD']).isoformat(),**vals))
    return out

def research_target(now,*,allow_previous_published=False):
    t=targets(now)
    require(t['calendar_verified'] and t['completed'],'CALENDAR')
    completed=t['completed']
    eligible=publication_scope(now)[1]
    if completed in eligible:return completed,completed
    require(allow_previous_published is True,'LATEST_OFFICIAL_NOT_YET_PUBLISHED')
    require(bool(eligible) and eligible==sorted(set(eligible)) and eligible[-1]<completed,'PUBLICATION_SCOPE')
    return eligible[-1],completed

def load_many(dsn,symbols,now,*,window=WINDOW,allow_previous_published=False):
    """Research only: one bounded read-only batch, never live scan authorization.
    By default exact latest completed/published date; explicit historical
    reference mode can use the latest eligible prior day, never relabel it.
    Missing archive dates stop batch. No provider requests or writes.
    """
    require(isinstance(symbols,(list,tuple)) and 0<len(symbols)<=MAX_BATCH
            and all(isinstance(s,str) and re.fullmatch(r'[0-9]{6}[.]K[SQ]',s) for s in symbols)
            and len(set(symbols))==len(symbols),'SYMBOL_SCOPE')
    require(type(window) is int and window in SUPPORTED_WINDOWS,'WINDOW_SCOPE')
    target,completed=research_target(now,allow_previous_published=allow_previous_published)
    require(target>BASE,'ARCHIVE_BASE')
    cal=get_krx_calendar(date.fromisoformat(target))
    days=session_window(cal,target) if window==WINDOW else session_window(cal,target,window)
    old={d for d in days if d<=BASE}
    new=[d for d in days if d>BASE]
    # A rolling archive compaction will be needed beyond this bounded raw
    # daily payload budget; do not silently read hundreds of full markets.
    require(len(old)+len(new)==window and len(new)<=MAX_DAILY_PAYLOADS,'INCREMENT_LIMIT')
    rows={s:[] for s in symbols}
    reads=0
    with archive.tx(dsn) as cur:
        if old:
            require(archive.status(cur)['archive_verified'],'ARCHIVE_METADATA')
            m,_=archive.load(cur)
            months={d[:6] for d in old}
            for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
                wanted={s for s in symbols if s.endswith(suffix)}
                if not wanted:continue
                chunks=[x for x in m['chunks'] if x['market']==market and x['month'] in months]
                require(len(chunks)<=(8 if window==WINDOW else 34) and {x['month'] for x in chunks}==months,'CHUNK_COVERAGE')
                for x in chunks:
                    cur.execute('SELECT body FROM nova_krx_archive_v1.chunk WHERE id=%s AND name=%s',(archive.MANIFEST_SHA,x['file']))
                    r=cur.fetchone();reads+=1
                    require(r is not None,'CHUNK_MISSING')
                    data=collect_old_rows(archive.chunk(bytes(r[0]),x),market,wanted,old)
                    for s,rr in data.items():rows[s].extend(rr)
        for day in new:
            cur.execute('SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000',(day,))
            r=cur.fetchone();reads+=1
            require(r is not None,'DAILY_MISSING')
            for s,row in history_rows(r,day,set(symbols)).items():rows[s].append(row)
    frames={};blocked={}
    labels=[date.fromisoformat(d).isoformat() for d in days]
    for s,rr in rows.items():
        try:frames[s]=validate(sorted(rr,key=lambda r:r['day']),labels,s,window=window)
        except ValueError as e:
            blocked[s]=str(e) if str(e) in ('HISTORY_GAP','PRICE_CHAIN_BREAK','SHARE_CHANGE','INVALID_BAR','SYMBOL_SCOPE') else 'VALIDATION_FAILED'
    return frames,dict(state='OFFICIAL_RESEARCH_BATCH_READY',basis='KRX_OFFICIAL_RAW_DAILY_ONLY',day=labels[-1],
        sessions=window,latest_completed_day=date.fromisoformat(completed).isoformat(),historical_reference_only=target!=completed,requested=len(symbols),ready=len(frames),blocked=blocked,archive_payload_reads=reads,
        provider_calls=0,minute_calls=0,research_only=True,signal_authorized=False,
        adjusted_history_equivalence_verified=False,orders_enabled=False)

def load(dsn,symbol,now):
    frames,report=load_many(dsn,[symbol],now)
    require(symbol in frames,report['blocked'].get(symbol,'SYMBOL_MISSING'))
    return frames[symbol],dict(report,state='OFFICIAL_RESEARCH_INPUT_READY')

if __name__=='__main__':
    import argparse,os,json
    p=argparse.ArgumentParser();p.add_argument('symbol');a=p.parse_args()
    from recommendation_freshness import clock
    try:
        _,report=load(os.environ['DATABASE_URL'],a.symbol,clock())
        print(json.dumps(report))
    except Exception as e:
        print(json.dumps(dict(state='OFFICIAL_RESEARCH_INPUT_BLOCKED',error_type=type(e).__name__,provider_calls=0,signal_authorized=False,orders_enabled=False)))
        raise SystemExit(1) from None
