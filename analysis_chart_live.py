"""Read-only additions to frozen analysis charts. No signal or storage writes."""
from datetime import datetime, time, timedelta
import time as wall_time
from krx_calendar_verified import get_krx_calendar, previous_completed_date
import math
import pandas as pd
from market_sessions import KST, SPECIAL_HOURS, krx_session, chart_probe_allowed

INTERVALS={'1분':1,'5분':5,'15분':15}


def minute_rows(bars, mode, now, schedule):
    """Actual provider rows only; no fill, no overnight aggregation."""
    if mode not in INTERVALS: raise ValueError('지원하지 않는 분석주기')
    now=now.astimezone(KST); day=now.date(); minute=INTERVALS[mode]
    if bars.empty or bars.index.tz is None:return []
    if schedule.get('calendar_verified') and not schedule.get('open_kst'):return []
    if not schedule.get('calendar_verified') and not chart_probe_allowed(now,schedule,provisional=True):return []
    fallback= SPECIAL_HOURS.get(day.isoformat(),('09:00','15:30',''))
    opening=time.fromisoformat(schedule.get('open_kst') or fallback[0]);closing=time.fromisoformat(schedule.get('close_kst') or fallback[1]);
    b=bars.copy();b.index=b.index.tz_convert(KST)
    b=b[(b.index.date==day)&(b.index.time>=opening)&(b.index.time<closing)&(b.index<=pd.Timestamp(now))]
    b=b[~b.index.duplicated(keep='last')].sort_index()
    cols=['Open','High','Low','Close','Volume']; b=b[cols].astype(float)
    good=b.apply(lambda r: all(math.isfinite(v) for v in r) and min(r.Open,r.High,r.Low,r.Close)>0 and r.Volume>=0 and r.High>=max(r.Open,r.Close) and r.Low<=min(r.Open,r.Close),axis=1) if not b.empty else pd.Series([],dtype=bool,index=b.index)
    b=b.loc[good]
    if b.empty:return []
    counts=b.Close.resample(f'{minute}min').count()
    agg=b.resample(f'{minute}min',label='left',closed='left').agg({'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'}).dropna()
    result=[]
    for stamp,r in agg.iterrows():
        if r.Volume<=0:continue
        end=stamp+pd.Timedelta(minutes=minute)
        # A missing constituent minute is not silently declared complete.
        partial=bool(end>pd.Timestamp(now) or counts.loc[stamp]<minute)
        result.append({'date':stamp.isoformat(),'bar':{k.lower():float(r[k]) for k in cols},'partial':partial})
    return result


def minute_history(api,code,mode,now,schedule):
    """Manual chart only: actual most recent session, bounded provider pagination."""
    meta={'history_requested':True,'session_day':None,'history_status':'CALENDAR_UNAVAILABLE','rows':[]}
    if not schedule.get('calendar_verified'):
        return meta
    try:
        cal=get_krx_calendar(now.date())
        is_session=bool(cal.is_session(now.date().isoformat()))
        opening=schedule.get('open_kst')
        day=now.date() if is_session and opening and now.time()>=time.fromisoformat(opening) else previous_completed_date(cal,now.date(),is_session,False)
        day_schedule=krx_session(datetime.combine(day,time(21),tzinfo=KST))
        if not day_schedule.get('calendar_verified') or not day_schedule.get('open_kst') or not day_schedule.get('close_kst'):
            return meta
        meta['session_day']=day.isoformat()
        start=datetime.combine(day,time.fromisoformat(day_schedule['open_kst']),tzinfo=KST)
        close=datetime.combine(day,time.fromisoformat(day_schedule['close_kst']),tzinfo=KST)
        cutoff=min(now,close)
        cursor=cutoff.strftime('%H%M%S')
        day_key=day.strftime('%Y%m%d')
        rows={};stop='PAGE_LIMIT';pages=0;deadline=wall_time.monotonic()+20
        for _ in range(14):
            if wall_time.monotonic()>=deadline:
                stop='TIME_BUDGET';break
            try:
                response=api.get('/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice','FHKST03010230',{
                    'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':code,'FID_INPUT_HOUR_1':cursor,
                    'FID_INPUT_DATE_1':day_key,'FID_PW_DATA_INCU_YN':'Y','FID_FAKE_TICK_INCU_YN':''})
            except Exception:
                stop='QUERY_FAILED';break
            pages+=1
            if not isinstance(response,dict) or not isinstance(response.get('output2'),list):
                stop='INVALID_RESPONSE';break
            stamps=[]
            for raw in response['output2']:
                if not isinstance(raw,dict) or raw.get('stck_bsop_date')!=day_key:continue
                try:
                    stamp=datetime.strptime(day_key+raw['stck_cntg_hour'],'%Y%m%d%H%M%S').replace(tzinfo=KST)
                    if stamp<start or stamp>cutoff or stamp.second:continue
                    vals=tuple(float(raw[k]) for k in ('stck_oprc','stck_hgpr','stck_lwpr','stck_prpr','cntg_vol'))
                    o,h,l,c,v=vals
                    if not all(math.isfinite(x) for x in vals) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0 or not v.is_integer():continue
                except (KeyError,TypeError,ValueError,OverflowError):continue
                if stamp in rows and rows[stamp]!=vals:
                    return {**meta,'history_status':'CONFLICTING_ROWS','pages':pages}
                rows[stamp]=vals;stamps.append(stamp)
            if not stamps:stop='EMPTY_PAGE';break
            first=min(stamps)
            if first<=start:stop='REACHED_OPEN';break
            next_cursor=(first-timedelta(seconds=1)).strftime('%H%M%S')
            if next_cursor>=cursor:stop='CURSOR_STALLED';break
            cursor=next_cursor
        if not rows:return {**meta,'history_status':stop,'pages':pages}
        bars=pd.DataFrame.from_dict(rows,orient='index',columns=['Open','High','Low','Close','Volume']).sort_index()
        # Same minute convention as the existing chart. Closing auction is not
        # mixed into the preceding bucket, and no missing minute is fabricated.
        shown=minute_rows(bars,mode,cutoff,day_schedule)
        return {**meta,'rows':shown,'history_status':stop,'pages':pages,
                'first_minute':min(rows).isoformat(),'last_minute':max(rows).isoformat(),
                'previous_session':day!=now.date(),'session_open':bool(schedule.get('is_open') and day==now.date())}
    except Exception:
        return {**meta,'history_status':'HISTORY_UNAVAILABLE'}


def fetch(symbol,mode,key,secret,now=None,history=False):
    from data_sources import KIS
    from higher_timeframes import latest_kis_period, fetch_kis_native_period
    now=(now or datetime.now(KST)).astimezone(KST);schedule=krx_session(now)
    base={'mode':mode,'symbol':symbol,'calendar_verified':bool(schedule.get('calendar_verified')),'retrieved_at':now.isoformat(timespec='seconds'),'display_only':True,'rows':[]}
    if mode=='스윙':
        if chart_probe_allowed(now,schedule):
            r=latest_kis_period(symbol,'1d',now=now)
            if r.get('available'):base['rows']=[{'date':r['date'],'bar':r['bar'],'partial':True}]
        elif chart_probe_allowed(now,schedule,provisional=True) or (schedule.get('calendar_verified') and schedule.get('close_kst') and now.hour>=18):
            from chart_display import display_daily
            from daily_settlement_guard import verify_latest_kis_daily
            raw=fetch_kis_native_period(symbol,'1d',recent_only=True,now=now)
            completed,meta=verify_latest_kis_daily(raw,api=KIS(key,secret),code=symbol[:6],symbol=symbol,now=now)
            shown,provisional=display_daily(raw,completed,now,schedule=schedule)
            if not shown.empty and pd.Timestamp(shown.index[-1]).date()==now.date():
                r=shown.iloc[-1];base['rows']=[{'date':now.date().isoformat(),'bar':{k.lower():float(r[k]) for k in ('Open','High','Low','Close','Volume')},'partial':provisional.get('status')=='PROVISIONAL'}]
    elif mode in INTERVALS:
        if history:
            result=minute_history(KIS(key,secret),symbol[:6],mode,now,schedule)
            return {**base,**result,'available':bool(result['rows']),'reason':'차트 전용 · 분석 신호 미반영' if result['rows'] else '최근 거래일 KIS 분봉 자료 확인 불가'}
        if schedule.get('calendar_verified') and not schedule.get('open_kst'):return {**base,'available':False,'reason':'휴장일'}
        if not schedule.get('calendar_verified') and not chart_probe_allowed(now,schedule,provisional=True):return {**base,'available':False,'reason':'거래일 미확인 또는 조회 시간 외'}
        opening=schedule.get('open_kst') or SPECIAL_HOURS.get(now.date().isoformat(),('09:00','15:30',''))[0]
        if now.strftime('%H:%M')>=opening:base['rows']=minute_rows(KIS(key,secret).minutes(symbol[:6],now,sessions=1),mode,now,schedule)
    else:raise ValueError('지원하지 않는 분석주기')
    return {**base,'available':bool(base['rows']),'reason':'KIS 당일 봉 미확인' if not base['rows'] else '차트 전용 · 분석 신호 미반영'}
