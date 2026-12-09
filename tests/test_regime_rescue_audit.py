from collections import defaultdict
import numpy as np
import pandas as pd
import nova_regime_rescue_audit as a

def frame(n=153):
    c=np.full(n,100.)
    return pd.DataFrame(dict(day=pd.date_range("2024-01-01",periods=n).strftime("%Y%m%d"),
        code="X",seq=np.arange(n),open=c,close=c,high=c+1,low=c-1,vol=np.full(n,1000.)))

def force_all(g,state):
    return pd.DataFrame({m:np.ones(len(g),dtype=bool) for m in a.METHODS})

def test_future_bars_do_not_change_candidates():
    g=frame(170); g.loc[150,["close","high","vol"]]=[103,104,1800]
    st=pd.Series(["D"]*len(g))
    first=a.candidates(g,st).iloc[:151].copy()
    g.loc[151:,["close","high","vol"]]=[200,201,9999]
    pd.testing.assert_frame_equal(first,a.candidates(g,st).iloc[:151])

def test_unresolved_inclusive_denominator_and_cross_regime_lock(monkeypatch):
    monkeypatch.setattr(a,"candidates",force_all)
    g=frame();states={d:("D" if i<147 else "S") for i,d in enumerate(g.day)}
    stats=defaultdict(a.blank);last={}
    a.replay(g,states,stats,last)
    q=a.summary(stats[("combined_proxy","all")])
    assert (q["eligible"],q["known_opportunities"],q["unknown_opportunities"])==(9,4,5)
    assert (q["entries"],q["resolved"],q["unresolved"])==(2,1,1)
    assert q["resolved_mean_stress_pct"] is None
    assert stats[("combined_proxy","S")]["entries"]==1

def test_clean_missed_is_not_unknown(monkeypatch):
    def none(g,state):
        return pd.DataFrame({m:np.zeros(len(g),dtype=bool) for m in a.METHODS})
    monkeypatch.setattr(a,"candidates",none)
    g=frame(150);g.loc[149,["close","high"]]=[105,106]
    stats=defaultdict(a.blank)
    a.replay(g,{d:"S" for d in g.day},stats,{})
    q=a.summary(stats[("baseline_proxy","all")])
    assert q["missed_clean"]==1 and q["unknown_opportunities"]==5
    assert q["clean_recall_known_pct"]==0

def test_incomplete_horizon_not_zero_return():
    g=frame(150)
    assert a.outcome(g,145) is None
    net,stress,mae=a.outcome(g,144)
    assert stress<net<0 and mae<0
