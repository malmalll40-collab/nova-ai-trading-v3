from collections import defaultdict
import numpy as np
import pandas as pd
import pytest
import nova_regime_gap_recovery_audit as m

def frame(n=100):
    days=[d.strftime("%Y%m%d") for d in pd.bdate_range("2026-06-01",periods=n)]
    g=pd.DataFrame(dict(day=days,code="000001",seq=np.arange(n),
        open=100.,high=101.,low=99.,close=100.,vol=100.,delta=0.,shares=1000.,cap=100000.))
    return g,days,{d:100. for d in days}

def test_side_rs_breakout_detects_flat_market():
    g,days,idx=frame()
    g.loc[len(g)-1,["open","high","low","close","vol","delta","cap"]]=[100,104,99,103,220,3,103000]
    masks,state,safe=m.masks(g,idx)
    assert state.iloc[-1]=="S" and safe.iloc[-1]
    assert masks.side_release.iloc[-1] and masks.side_rs_release.iloc[-1]

def test_new_rules_causal_under_future_stock_and_index_change():
    g,days,idx=frame()
    a,_,_=m.masks(g.iloc[:90],{d:idx[d] for d in days[:90]})
    g.loc[90:,["open","high","low","close","vol"]]=[300,310,290,300,9999]
    idx.update({d:9999. for d in days[90:]})
    b,_,_=m.masks(g,idx)
    pd.testing.assert_frame_equal(a,b.iloc[:90])

def test_recovery_requires_recent_down_and_improving_lagged_index():
    g,days,idx=frame()
    # Down regime followed by improvement, but still not a strong bull market.
    values=np.r_[np.full(70,100.),np.linspace(100,88,20),np.linspace(88,95,10)]
    idx=dict(zip(days,values))
    g.loc[99,["open","high","low","close","vol"]]=[100,104,99,103,220]
    masks,state,safe=m.masks(g,idx)
    assert state.iloc[-1] in ("D","S") and safe.iloc[-1]
    assert masks.recovery_reclaim.iloc[-1] and masks.recovery_breakout.iloc[-1]
    flat={d:100. for d in days}
    assert not m.masks(g,flat)[0].recovery_reclaim.iloc[-1]

def test_replay_pending_unknown_and_split_boundary_are_not_losses(monkeypatch):
    g,days,idx=frame()
    # Force selected rows only to isolate the accounting contract.
    def signals(x,y):
        q=pd.DataFrame(False,index=x.index,columns=m.RULES)
        q.loc[x.index[-1],"side_release"]=True
        return q,pd.Series("S",index=x.index),pd.Series(True,index=x.index)
    monkeypatch.setattr(m,"masks",signals)
    for sample,calendar,expected in [(g,days,"pending"),(g.iloc[:80],days,"unknown")]:
        stats=defaultdict(m.blank)
        m.replay_segment(sample,idx,"KOSPI",calendar,stats,{}, {})
        q=m.summary(stats[("KOSPI",m.phase(str(sample.day.iloc[-1])),"S","side_release")])
        assert q[expected]==1 and q["mean_net_pct"] is None
    g,days,idx=frame(115)
    # The first November session lies five or fewer sessions after this bar.
    end=next(i for i,d in enumerate(days) if d>="20261101")
    sample=g.iloc[:end]
    stats=defaultdict(m.blank)
    m.replay_segment(sample,idx,"KOSPI",days,stats,{}, {})
    q=m.summary(stats[("KOSPI","historical_review","S","side_release")])
    assert q["split_boundary"]==1 and q["unknown"]==0

def test_empty_or_missing_eligible_sample_not_zero_performance():
    g,days,idx=frame(115)
    z=m.evaluate({k:g.iloc[:0].copy() for k in m.MARKETS},{k:idx for k in m.MARKETS},days)
    assert z["historical_reuse"] and not z["independent_holdout"] and not z["orders_enabled"]
    assert z["recent_daily"] and all(x["signals"] is None for x in z["recent_daily"])
    assert all(x["mean_net_pct"] is None and x["win_pct"] is None for x in z["results"])

def test_reject_calendar_and_index_scope():
    g,days,idx=frame()
    with pytest.raises(ValueError,match="CALENDAR"):
        m.evaluate({}, {},days[::-1])
    with pytest.raises(ValueError,match="INDEX_SCOPE"):
        m.evaluate({k:g for k in m.MARKETS},{k:{} for k in m.MARKETS},days)
