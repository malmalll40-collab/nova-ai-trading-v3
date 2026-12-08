import pytest
from nova_kiwoom_minute_research import aggregate
S='005930.KS'
SESSION=dict(calendar_verified=True,is_open=True,day='2026-12-09',open_kst='09:00',close_kst='15:30')
def event(t,p,c,size=10):
    return dict(state='TRADE_EVENT_RESEARCH_ONLY',symbol=S,session_day=SESSION['day'],reported_exchange='KRX',reported_phase='INTRADAY',trade_time=t,
        observed_at=SESSION['day']+'T'+t+'+09:00',price_native=p,cumulative_volume_native=c,buy_native=size,sell_native=0,net_native=size)
def run(events,minutes=5,session=SESSION):
    return aggregate(events,symbol=S,session=session,minutes=minutes)

def test_buckets_ohlcv_and_exact_boundary():
    q=run([event('10:04:58',100,1000),event('10:04:59',103,1010),event('10:05:00',99,1020)])
    a,b=q['bars']
    assert (a['open'],a['high'],a['low'],a['close'],a['observed_volume_native'])==(100,103,100,103,20)
    assert b['start'].endswith('10:05:00+09:00') and b['observed_volume_native']==10
    assert all(x['partial'] and not x['complete_candle'] for x in q['bars'])
    assert not q['signal_authorized'] and q['provider_calls']==0

def test_fifteen_minute_and_special_open_anchor():
    q=run([event('10:14:59',100,1000),event('10:15:00',102,1010)],15,dict(SESSION,open_kst='10:00',close_kst='16:30'))
    assert len(q['bars'])==2 and q['bars'][0]['start'].endswith('10:00:00+09:00')

def test_gap_and_unobserved_buckets_not_filled():
    q=run([event('10:00:01',100,1000),event('10:15:00',110,1050)])
    assert q['gap_transitions']==1 and q['unobserved_intervals']==2 and len(q['bars'])==2
    assert q['bars'][-1]['observed_volume_native']==10 and q['bars'][-1]['gap_before_or_inside']

def test_bad_sequence_or_wrong_symbol_rejected():
    a=event('10:00:01',100,1000)
    for b in (a,event('10:00:00',100,1010),event('10:00:02',100,1005),dict(event('10:00:02',100,1010),symbol='000660.KS')):
        with pytest.raises(ValueError):run([a,b])

def test_reject_throttled_snapshot_and_unverified_calendar():
    with pytest.raises(ValueError):run([dict(type='daily_partial',symbol=S)])
    with pytest.raises(ValueError):run([event('10:00:01',100,1000)],session=dict(SESSION,calendar_verified=False))
    with pytest.raises(ValueError):run([event('15:30:00',100,1000)])
