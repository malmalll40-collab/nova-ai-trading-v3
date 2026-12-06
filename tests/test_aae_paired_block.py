from datetime import date,timedelta
from nova_aae_paired_block import assess,interval

def fixture(n=125):
    days=[(date(2020,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(n+5)]
    rows=[]
    for d in days[:-5]:
        rows.extend([dict(day=d,market='KOSPI',regime='UP',rows=[
            dict(code='000001',lanes=['atr','energy'],pps_lanes=['atr','energy'],outcome=dict(net=3.,stress=2.7,bad=False)),
            dict(code='000002',lanes=['atr'],pps_lanes=[],outcome=dict(net=-3.,stress=-3.3,bad=True))]),
            dict(day=d,market='KOSDAQ',regime='UP',rows=[])])
    return rows,days

def test_paired_block_preserves_common_denominator_and_determinism():
    rows,days=fixture()
    q=assess(rows,days)
    assert q==assess(rows,days)
    a=q['results']['energy']
    assert a['state']=='POSITIVE_BOTH_BLOCK_LENGTHS'
    assert abs(a['paired_mean_delta_pp']-.825)<1e-12
    assert all(abs(v[0]-.825)<1e-12 and abs(v[1]-.825)<1e-12 for v in a['block_intervals_pp'].values())
    assert q['results']['pro']['state']=='INSUFFICIENT_SAMPLE'
    assert not q['live_promotion_authorized'] and not q['independent_future_verified']

def test_small_or_invalid_coverage_and_unknown_penalty():
    import pytest
    rows,days=fixture(40)
    assert interval([1.]*40,10) is None
    assert assess(rows,days)['results']['energy']['state']=='INSUFFICIENT_SAMPLE'
    with pytest.raises(ValueError):assess(rows[:-1],days)
    rows,days=fixture()
    rows[0]['rows'][1]['outcome']=None
    q=assess(rows,days)
    assert q['results']['energy']['paired_mean_delta_pp']>.825
