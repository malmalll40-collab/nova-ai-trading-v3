"""Read-only raw-price chart. KIS comparison is diagnostic, never a splice."""
import csv,io,re,math
from datetime import date,datetime,timedelta
from nova_chart_archive import LOCK,FIRST,LAST,ArchiveBusy,DateUnavailable
from research_krx_archive import tx,load,chunk,NS,MANIFEST_SHA
from forward_shadow import daily_archive as daily
from nova_signal_chart import daily_bar
from krx_calendar_verified import get_krx_calendar
from market_sessions import KST

SPAN=30
COLS=('open','high','low','close','volume')
RAW=('TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','ACC_TRDVOL')

def symbol_args(symbol):
    if not isinstance(symbol,str) or not re.fullmatch(r'[0-9A-Z]{6}\.K[SQ]',symbol):raise ValueError('symbol')
    return ('KOSPI' if symbol.endswith('.KS') else 'KOSDAQ'),symbol[:6]

def frozen_bars(cur,market,code,days):
    if not days:return {}
    m,_=load(cur);wanted=set(days);result={};seen=set()
    chunks=[x for x in m['chunks'] if x['market']==market and x['first_day']<=days[-1] and x['last_day']>=days[0]]
    if not 1<=len(chunks)<=4:raise ValueError('bounded archive window')
    for x in chunks:
        cur.execute(f'SELECT body,rows,raw_sha FROM {NS}.chunk WHERE id=%s AND name=%s',(MANIFEST_SHA,x['file']))
        r=cur.fetchone()
        if not r or r[1:]!=(x['rows'],x['raw_sha256']):raise ValueError('chunk metadata')
        raw=chunk(bytes(r[0]),x)
        for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
            d=row['BAS_DD']
            if d not in wanted or row['ISU_CD']!=code:continue
            if d in seen or row['MKT_NM']!=market:raise ValueError('archive identity')
            seen.add(d)
            try:o,h,l,c,v=[int(row[k].replace(',','')) for k in RAW]
            except (ValueError,TypeError):continue
            if 0<l<=min(o,c)<=max(o,c)<=h and v>=0:result[d]=(o,h,l,c,v)
    return result

def compare_native(bars,native):
    out=dict(state='NO_KIS_CACHE',common_days=0,ohlc_matches=0,volume_matches=0,
             latest_kis_day=None,latest_kis_close=None,basis='KIS_NATIVE_ADJUSTED_DAILY_CACHE',
             price_basis_verified=False,volume_scope_verified=False,splice_allowed=False)
    if native is None:return out
    try:
        if native.empty or not native.index.is_unique or not native.index.is_monotonic_increasing:return dict(out,state='INVALID_KIS_CACHE')
        rows={}
        for stamp,row in native.tail(240).iterrows():
            d=stamp.strftime('%Y%m%d')
            if d in rows:return dict(out,state='INVALID_KIS_CACHE')
            z=tuple(float(row[k]) for k in ('Open','High','Low','Close','Volume'))
            if not all(math.isfinite(v) for v in z) or not 0<z[2]<=min(z[0],z[3])<=max(z[0],z[3])<=z[1] or z[4]<0:return dict(out,state='INVALID_KIS_CACHE')
            rows[d]=z
        overlap=sorted(set(bars)&set(rows))
        return dict(out,state='COMPARED' if overlap else 'NO_OVERLAP',common_days=len(overlap),
                    ohlc_matches=sum(rows[d][:4]==bars[d][:4] for d in overlap),
                    volume_matches=sum(rows[d][4]==bars[d][4] for d in overlap),
                    latest_kis_day=date.fromisoformat(max(rows)).isoformat(),latest_kis_close=rows[max(rows)][3])
    except Exception:return dict(out,state='INVALID_KIS_CACHE')

def project(symbol,days,bars,native=None):
    symbol_args(symbol)
    if not days or days!=sorted(set(days)) or len(days)>SPAN+1 or set(bars)-set(days):raise ValueError('session scope')
    ds=[d for d in days if d in bars]
    if len(ds)<2:raise DateUnavailable('stock history missing')
    for d in ds:
        o,h,l,c,v=bars[d]
        if not all(type(x) is int for x in bars[d]) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0:raise ValueError('raw bar')
    selected=date.fromisoformat(ds[-1]).isoformat()
    chart={'dates':[date.fromisoformat(d).isoformat() for d in ds],'partial':[False]*len(ds)}
    for i,k in enumerate(COLS):chart[k]=[bars[d][i] for d in ds]
    return dict(status='READY',source='KRX_ARCHIVE',symbol=symbol,requested_day=selected,selected_day=selected,
                chart_timeframe='1d',chart=chart,asof=True,research_only=True,calendar_verified=False,
                adjusted_prices_verified=False,orders_enabled=False,archive_cutoff=date.fromisoformat(days[-1]).isoformat(),
                missing_stock_sessions=len(days)-len(ds),before=len(ds)-1,after=0,
                expected_sessions=len(days),latest_expected_day=date.fromisoformat(days[-1]).isoformat(),
                kis_comparison=compare_native(bars,native),series_joined=False,extra_provider_calls=0)

def read(dsn,symbol,now,native=None):
    market,code=symbol_args(symbol)
    if now.utcoffset() is None:raise ValueError('clock')
    now=now.astimezone(KST)
    if not LOCK.acquire(blocking=False):raise ArchiveBusy('archive busy')
    try:
        with tx(dsn) as cur:
            cur.execute("SELECT max(day) FROM nova_krx_daily_v1.daily WHERE day ~ '^[0-9]{8}$'")
            latest=cur.fetchone()[0] or LAST
            # No future or not-yet-eligible archive dates.
            _,eligible,_=daily.publication_scope(now)
            if latest>LAST and latest not in eligible:raise ValueError('archive publication')
            anchor=date.fromisoformat(latest)
            cal=get_krx_calendar(anchor)
            days=[x.strftime('%Y%m%d') for x in cal.sessions_in_range((anchor-timedelta(days=80)).isoformat(),anchor.isoformat())][-SPAN-1:]
            if not days or days[-1]!=latest:raise ValueError('archive calendar')
            bars=frozen_bars(cur,market,code,[d for d in days if d<=LAST])
            for d in (d for d in days if d>LAST):
                cur.execute("SELECT body,digest,summary FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(d,))
                r=cur.fetchone()
                if not r:continue
                if r[2].get('day')!=d or r[2].get('source')!='KRX_OFFICIAL' or r[2].get('complete') is not True:raise ValueError('daily metadata')
                bar=daily_bar(daily.verify(bytes(r[0]),r[1],d),d,symbol)
                if bar is not None:bars[d]=bar
            if native is not None:
                try:
                    if native.empty or native.index[-1].date()>now.date():native=None
                except (AttributeError,TypeError,ValueError):native=None
            result=project(symbol,days,bars,native)
            result['latest_eligible_day']=date.fromisoformat(eligible[-1]).isoformat() if eligible else date.fromisoformat(LAST).isoformat()
            result['archive_lag_sessions']=sum(d>latest for d in eligible)
            return result
    finally:LOCK.release()
