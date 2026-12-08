"""Offline 5/15-minute observation from individual validated 0B events.

Never aggregate throttled chart snapshots as if they were individual trades.
No network, database, browser or production signal integration. Native trade
quantity semantics remain provisional until live provider verification.
Every output is an incomplete observed window, including past buckets.
"""
from datetime import datetime,timedelta,time
from krx_publication import local,KST
from nova_kiwoom_symbol_research import symbol_ok

def aggregate(events,*,symbol,session,minutes):
    if minutes not in (5,15) or not symbol_ok(symbol):raise ValueError('SCOPE')
    if not session.get('calendar_verified') or not session.get('is_open'):raise ValueError('SESSION')
    if not isinstance(events,list) or not 1<=len(events)<=1000:raise ValueError('WINDOW')
    day=session['day']
    opening=datetime.fromisoformat(day+'T'+session['open_kst']).replace(tzinfo=KST)
    closing=datetime.fromisoformat(day+'T'+session['close_kst']).replace(tzinfo=KST)
    if not opening<closing:raise ValueError('SESSION')
    buckets={};prev=None;gaps=0;skipped=0
    for e in events:
        if not isinstance(e,dict) or e.get('state')!='TRADE_EVENT_RESEARCH_ONLY' or e.get('symbol')!=symbol or e.get('session_day')!=day or e.get('reported_exchange')!='KRX' or e.get('reported_phase')!='INTRADAY':raise ValueError('IDENTITY')
        t=datetime.fromisoformat(day+'T'+e['trade_time']).replace(tzinfo=KST)
        observed=local(datetime.fromisoformat(e['observed_at']))
        if not opening<=t<closing or not 0<=(observed-t).total_seconds()<=5:raise ValueError('TIME')
        p,c,b,s,n=(e[k] for k in ('price_native','cumulative_volume_native','buy_native','sell_native','net_native'))
        if any(type(v) is not int for v in (p,c,b,s,n)) or min(p,c)<=0 or min(b,s)<0 or not 0<b+s<=c or b-s!=n:raise ValueError('QUANTITY')
        size=b+s
        gap=False
        if prev is not None:
            pt,pc=prev
            if t<pt or c<=pc or c-pc<size:raise ValueError('SEQUENCE')
            gap=c-pc!=size
            gaps+=int(gap)
        start=opening+timedelta(minutes=minutes*int((t-opening).total_seconds()//(60*minutes)))
        end=min(start+timedelta(minutes=minutes),closing)
        key=start.isoformat()
        if key not in buckets:
            if buckets:
                last=datetime.fromisoformat(next(reversed(buckets)))
                skipped+=max(0,int((start-last).total_seconds()//(60*minutes))-1)
            buckets[key]=dict(start=key,end=end.isoformat(),open=p,high=p,low=p,close=p,
                observed_volume_native=0,events=0,gap_before_or_inside=False,
                partial=True,display_only=True,complete_candle=False)
        row=buckets[key];row['high']=max(row['high'],p);row['low']=min(row['low'],p);row['close']=p
        row['observed_volume_native']+=size;row['events']+=1
        row['gap_before_or_inside']|=gap
        prev=(t,c)
    return dict(state='MINUTE_WINDOW_RESEARCH_ONLY',symbol=symbol,session_day=day,minutes=minutes,
        bars=list(buckets.values()),gap_transitions=gaps,unobserved_intervals=skipped,
        first_bucket_left_boundary_unverified=True,last_bucket_right_boundary_unverified=True,
        complete_stream_verified=False,volume_semantics_verified=False,provider_calls=0,
        signal_authorized=False,orders_enabled=False)
