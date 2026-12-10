import hashlib,json
from datetime import date,datetime,timedelta
import pytest
from krx_publication import KST
import nova_kiwoom_microstructure_features as m

NOW=datetime(2026,12,10,15,4,tzinfo=KST)
DAY=NOW.date()
def fixture():
    meta=dict(provider='KIWOOM',symbol=m.SYMBOL,research_only=True,orders_enabled=False,signal_authorized=False)
    d=dict(meta,state='DEPTH_SNAPSHOT_RESEARCH_ONLY',bid_total10_native=36157,ask_total10_native=118849,
        depth_imbalance='-0.5335',observed_at=(NOW-timedelta(seconds=9)).isoformat())
    t=dict(meta,state='OBSERVED_EVENT_WINDOW_RESEARCH_ONLY',session_day=DAY.isoformat(),events=20,gap_transitions=0,invalid_events=0,
        stream_connected=True,observed_buy_native=831,observed_sell_native=224,observed_net_native=607,observed_buy_fraction='0.7877',
        first_observed_at=(NOW-timedelta(seconds=8)).isoformat(),last_observed_at=(NOW-timedelta(seconds=3)).isoformat(),
        strength_observation=dict(observations=20,first_native_pct='116.36',last_native_pct='116.37'))
    return dict(depth=d,trades=t)

def run(q,**kw):
    b=json.dumps(q).encode()
    args=dict(day=DAY,attempt=3,claimed=NOW-timedelta(seconds=10),observed=NOW-timedelta(seconds=2),
        stored=NOW-timedelta(seconds=1),now=NOW,digest=hashlib.sha256(b).hexdigest(),body=b)
    args.update(kw)
    return m.project(**args)

def test_mixed_book_and_execution_not_a_signal():
    r=run(fixture())
    assert r['state']=='FEATURE_OBSERVED_RESEARCH_ONLY' and r['alignment']=='MIXED'
    assert r['trade_imbalance']=='0.5754' and r['depth_imbalance']=='-0.5335'
    assert not r['signal_authorized'] and not r['performance_established'] and r['independent_outcomes']==0

def test_fail_closed_on_integrity_clock_and_scope():
    q=fixture()
    with pytest.raises(ValueError,match='DIGEST'):run(q,digest='bad')
    with pytest.raises(ValueError,match='CLOCK'):run(q,now=NOW-timedelta(seconds=5))
    q['trades']['symbol']='000660.KS'
    with pytest.raises(ValueError,match='SCOPE'):run(q)

def test_incomplete_and_gap_samples_are_not_features():
    q=fixture();q['trades']['events']=0
    assert run(q)['state']=='INSUFFICIENT_EVIDENCE'
    q=fixture();q['trades']['gap_transitions']=1
    assert run(q)['state']=='INSUFFICIENT_EVIDENCE'
    q=fixture();q['trades']['state']='CONNECTED_INSUFFICIENT_VALID_EVENTS'
    assert run(q)['state']=='INSUFFICIENT_EVIDENCE'

def test_accounting_and_alignment():
    q=fixture();q['trades']['observed_net_native']=0
    with pytest.raises(ValueError,match='ACCOUNTING'):run(q)
    q=fixture();q['depth'].update(bid_total10_native=60,ask_total10_native=40,depth_imbalance='0.2000')
    assert run(q)['alignment']=='ALIGNED_POSITIVE'
