"""Bounded, read-only historical KRX chart; never an analysis or order request."""
import csv, io, re, threading
from datetime import date,timedelta
from research_krx_archive import tx,load,chunk,NS,MANIFEST_SHA
FIRST='20231127'
LAST='20261125'
LOCK=threading.Lock()
class DateUnavailable(ValueError):pass
class ArchiveBusy(RuntimeError):pass

def request_args(symbol,day,span,asof):
    if not re.fullmatch(r'[0-9A-Z]{6}\.K[SQ]',symbol) or span not in (30,60,120) or type(asof) is not bool:
        raise ValueError('invalid request')
    d=date.fromisoformat(day)
    if d.isoformat()!=day or not FIRST<=d.strftime('%Y%m%d')<=LAST:raise ValueError('outside archive')
    return d,'KOSPI' if symbol.endswith('.KS') else 'KOSDAQ',symbol[:6]

def project(symbol,day,span,asof,market_days,bars):
    d,_,_=request_args(symbol,day,span,asof);asked=d.strftime('%Y%m%d')
    eligible=sorted(x for x in market_days if x<=asked)
    if not eligible:raise DateUnavailable('no observed session')
    selected=eligible[-1]
    if (d-date.fromisoformat(selected)).days>7:raise DateUnavailable('calendar gap')
    if selected not in bars:raise DateUnavailable('stock bar not available')
    sessions=sorted(market_days);i=sessions.index(selected)
    expected=sessions[max(0,i-span):i+1 if asof else i+span+1]
    ds=[x for x in expected if x in bars]
    if len(ds)<2:raise DateUnavailable('too few bars')
    chart={'dates':[date.fromisoformat(x).isoformat() for x in ds]}
    for j,k in enumerate(('open','high','low','close','volume')):chart[k]=[bars[x][j] for x in ds]
    chart['partial']=[False]*len(ds)
    return dict(status='READY',symbol=symbol,requested_day=day,selected_day=date.fromisoformat(selected).isoformat(),
                source='KRX_ARCHIVE',chart_timeframe='1d',chart=chart,asof=asof,research_only=True,
                calendar_verified=False,adjusted_prices_verified=False,orders_enabled=False,archive_cutoff='2026-11-25',
                missing_stock_sessions=len(expected)-len(ds),before=sum(x<selected for x in ds),after=sum(x>selected for x in ds))

def collect(cur,m,symbol,day,span,asof):
    d,market,code=request_args(symbol,day,span,asof)
    # Calendar-day padding is only a retrieval bound, never an exchange-calendar claim.
    lo=(d-timedelta(days=span*2+14)).strftime('%Y%m%d')
    hi=(d if asof else d+timedelta(days=span*2+14)).strftime('%Y%m%d')
    # Bounded warm-up before the requested display range; never extend the end date.
    warm_lo=max(FIRST,(date.fromisoformat(lo)-timedelta(days=320)).strftime('%Y%m%d'))
    xs=[x for x in m['chunks'] if x['market']==market and x['last_day']>=warm_lo and x['first_day']<=hi]
    if not xs or len(xs)>32:raise DateUnavailable('archive window')
    days=set();bars={};seen=set();meta={}
    for x in xs:
        cur.execute(f'SELECT body,rows,raw_sha FROM {NS}.chunk WHERE id=%s AND name=%s',(MANIFEST_SHA,x['file']))
        r=cur.fetchone()
        if not r or r[1:]!=(x['rows'],x['raw_sha256']):raise ValueError('chunk metadata')
        raw=chunk(bytes(r[0]),x)
        for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
            dd=row['BAS_DD']
            if not warm_lo<=dd<=hi:continue
            days.add(dd)
            if row['ISU_CD']!=code:continue
            if dd in seen:raise ValueError('duplicate stock date')
            seen.add(dd)
            try:o,h,l,c,v=[int(row[k].replace(',','')) for k in ('TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','ACC_TRDVOL')]
            except (ValueError,TypeError):continue
            if 0<l<=min(o,c)<=max(o,c)<=h and v>=0:
                bars[dd]=(o,h,l,c,v)
                try:meta[dd]=tuple(int(row[k].replace(',','')) for k in ('CMPPREVDD_PRC','LIST_SHRS','MKTCAP'))
                except (ValueError,TypeError):pass
    result=project(symbol,day,span,asof,{d for d in days if d>=lo},bars)
    try:
        from nova_chart_replay import replay,read_index
        index={}
        try:
            with cur.connection.transaction():
                index=read_index(cur,market)
        except Exception:pass
        r=replay(days,bars,meta,result['chart']['dates'],index)
        for k in ('ema20','ema50'):result['chart'][k]=r.pop(k)
        result['replay']=r
    except Exception as exc:
        import logging
        logging.getLogger('nova.chart').warning('NOVA_ARCHIVE_REPLAY_FAILED type=%s',type(exc).__name__)
        result['replay']={'status':'UNAVAILABLE'}
    return result

def read_window(dsn,symbol,day,span,asof):
    request_args(symbol,day,span,asof)
    if not LOCK.acquire(blocking=False):raise ArchiveBusy('one historical query at a time')
    try:
        with tx(dsn) as cur:
            m,_=load(cur)
            result=collect(cur,m,symbol,day,span,asof)
            result['signals']=dict(status='UNAVAILABLE',pro_status='UNAVAILABLE',energy=[],pro=[],research_only=True,price_verified=False)
            try:
                from nova_energy_research import window_signals
                with cur.connection.transaction():
                    result['signals']=window_signals(cur,symbol,result['chart']['dates'])
            except Exception as exc:
                import logging
                logging.getLogger('nova.chart').warning('NOVA_ARCHIVE_SIGNALS_FAILED type=%s sqlstate=%s',type(exc).__name__,getattr(exc,'sqlstate',None))
            result['atr_status']='UNAVAILABLE';result['atr_dates']=[]
            try:
                from nova_chart_replay import atr_dates
                with cur.connection.transaction():
                    result['atr_dates']=atr_dates(cur,symbol,result['chart']['dates'])
                result['atr_status']='READY'
            except Exception as exc:
                import logging
                logging.getLogger('nova.chart').warning('NOVA_ARCHIVE_ATR_FAILED type=%s sqlstate=%s',type(exc).__name__,getattr(exc,'sqlstate',None))
            try:
                from nova_pps_display import window_signals as pps_window
                result['pps_signals']=pps_window(cur,symbol,result['chart']['dates'])
            except Exception:pass
            return result
    finally:LOCK.release()
