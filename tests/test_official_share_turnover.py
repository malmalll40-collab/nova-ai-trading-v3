import pandas as pd
import pytest
from nova_official_share_turnover import frames,compare

def test_turnover_changes_volume_only_and_refuses_price_or_gap():
    days=['20261124','20261125','20261126']
    a=(100,110,90,100,1000,1000,0)
    b=(100,110,90,100,2000,2000,0)
    rows=dict(zip(days,(a,b,b)))
    raw,scaled=frames(rows,days)
    pd.testing.assert_frame_equal(raw.iloc[:,:4],scaled.iloc[:,:4])
    assert list(raw.Volume)==[1000,2000,2000]
    assert list(scaled.Volume)==[1000.,1000.,1000.]
    assert frames(dict(zip(days,(a,a,a))),days) is None
    assert frames(dict(zip(days,(a,b,(100,110,90,100,2000,2000,10)))),days) is None
    assert frames({days[0]:a,days[2]:b},days) is None

def test_share_only_research_comparison_does_not_authorize(monkeypatch):
    import nova_official_share_turnover as m
    days=['20261124','20261125']
    a=(100,110,90,100,1000,1000,0);b=(100,110,90,100,2000,2000,0)
    def measured(f):
        return dict(raw='HOLD',strict='HOLD',validation_positive=False,selected_active=False,entries=0,wins=0,net_sum=0.,worst=None)
    monkeypatch.setattr(m,'measure',measured)
    q=compare({'005930.KS':dict(zip(days,(a,b)))},days,['005930.KS'])
    assert q['markets']['KOSPI']['share_change_only']==1
    assert q['markets']['KOSPI']['variants']['raw_volume']['mean_net_pct'] is None
    assert not q['corporate_events_verified'] and not q['signal_authorized']
