import numpy as np
import pandas as pd
import pytest
import nova_regime_breakout_research as m

def test_market_regime_uses_only_prior_index():
    days=pd.bdate_range('2024-01-01',periods=80).strftime('%Y%m%d').tolist()
    idx=pd.DataFrame([dict(day=d,market=market,close=100.+i) for market in m.MARKETS for i,d in enumerate(days)])
    a=m.regimes(idx,days)
    idx.loc[idx.day.eq(days[-1]),'close']=1.
    assert m.regimes(idx,days)==a
    assert a['KOSPI'][days[-1]]=='A'

def test_peer_excludes_self_and_requires_15_others():
    f=pd.DataFrame(dict(day=['20240101']*16,code=[str(i) for i in range(16)],ret20=np.arange(16)))
    p=m.peer_context(f)
    assert p.peer_median.iloc[0]==8 and p.peer_median.iloc[-1]==7
    assert m.peer_context(f.iloc[:15]).peer_median.isna().all()
    with pytest.raises(ValueError,match='PEER_IDENTITY'):m.peer_context(pd.concat([f,f]))

def test_compare_subset_and_separate_paths():
    days=pd.bdate_range('2024-01-01',periods=10).strftime('%Y%m%d').tolist()
    f=pd.DataFrame([dict(day=d,code=str(i),seq=j,seg=i,ret20=float(i),
        ready=True,net=4.,stress=3.7,mae=-1.,breakout=True,release=i%2==0)
        for i in range(16) for j,d in enumerate(days)])
    q=m.compare(f,{d:'S' for d in days})['results']['S']
    assert q['opportunities']==160
    assert q['methods']['breakout']['entries']==32
    assert q['methods']['squeeze']['entries']==16
    assert q['methods']['peer_rs']['entries']==16
    assert q['methods']['combined']['entries']==8
    assert q['methods']['combined']['captured']==40


def test_panel_expansion_preserves_fixed_first_thirty():
    codes=[str(i).zfill(6) for i in range(200)]
    from nova_rebound_entry_research import panel
    assert m.sample_panel(codes,100)[:30]==panel(codes)==m.sample_panel(codes)
    assert len(m.sample_panel(codes[::-1],100))==100
    assert m.sample_panel(codes[::-1],100)==m.sample_panel(codes,100)
    with pytest.raises(ValueError,match='PANEL_SIZE'):m.sample_panel(codes,200)

def test_stock_concentration_does_not_treat_one_stock_as_independent():
    from types import SimpleNamespace
    rows=[SimpleNamespace(code='A',stress=10.),SimpleNamespace(code='A',stress=4.),SimpleNamespace(code='B',stress=-2.)]
    q=m.concentration(rows)
    assert q['unique_stocks']==2 and q['worst_leave_one_stock_stress_pct']==-2.
    assert q['largest_stock_share_pct']==200/3 and not q['confidence_interval']
    assert m.concentration(rows[:2])['worst_leave_one_stock_stress_pct'] is None
    assert m.concentration([])['largest_stock_share_pct'] is None
