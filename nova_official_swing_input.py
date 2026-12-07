"""Official-only swing input pilot; no KIS or minute requests, no signal promotion.
Bounded single-symbol replay on verified archive chunks and daily records.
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

def validate(rows,days,symbol):
    require(len(days)==WINDOW and days==sorted(set(days)),'CALENDAR_WINDOW')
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

def load(dsn,symbol,now):
    require(isinstance(symbol,str) and re.fullmatch(r'[0-9]{6}[.]K[SQ]',symbol),'SYMBOL')
    t=targets(now)
    require(t['calendar_verified'] and t['completed'],'CALENDAR')
    target=t['completed']
    require(target>BASE and target in publication_scope(now)[1],'LATEST_OFFICIAL_NOT_YET_PUBLISHED')
    cal=get_krx_calendar(date.fromisoformat(target))
    days=session_window(cal,target)
    market='KOSPI' if symbol.endswith('.KS') else 'KOSDAQ'
    old={d for d in days if d<=BASE}
    new=[d for d in days if d>BASE]
    require(len(new)<=20,'INCREMENT_LIMIT')
    rows=[]
    with archive.tx(dsn) as cur:
        require(archive.status(cur)['archive_verified'],'ARCHIVE_METADATA')
        m,_=archive.load(cur)
        months={d[:6] for d in old}
        chunks=[x for x in m['chunks'] if x['market']==market and x['month'] in months]
        require(len(chunks)<=8 and {x['month'] for x in chunks}==months,'CHUNK_COVERAGE')
        for x in chunks:
            cur.execute('SELECT body FROM nova_krx_archive_v1.chunk WHERE id=%s AND name=%s',(archive.MANIFEST_SHA,x['file']))
            r=cur.fetchone()
            require(r is not None,'CHUNK_MISSING')
            rows.extend(old_rows(archive.chunk(bytes(r[0]),x),market,symbol,old))
        for day in new:
            cur.execute('SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000',(day,))
            r=cur.fetchone();require(r is not None,'DAILY_MISSING')
            found=history_rows(r,day,{symbol});require(symbol in found,'SYMBOL_MISSING')
            rows.append(found[symbol])
    rows.sort(key=lambda r:r['day'])
    frame=validate(rows,[date.fromisoformat(d).isoformat() for d in days],symbol)
    return frame,dict(state='OFFICIAL_RESEARCH_INPUT_READY',basis='KRX_OFFICIAL_RAW_DAILY_ONLY',day=date.fromisoformat(target).isoformat(),
        sessions=len(frame),provider_calls=0,minute_calls=0,research_only=True,signal_authorized=False,
        adjusted_history_equivalence_verified=False,orders_enabled=False)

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
