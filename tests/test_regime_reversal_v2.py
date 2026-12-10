from collections import defaultdict
import numpy as np
import pandas as pd
import nova_regime_reversal_v2 as m

def fixture(n=100):
    days=[x.strftime("%Y%m%d") for x in pd.bdate_range("2026-01-05",periods=n)]
    g=pd.DataFrame(dict(day=days,code="000001",seq=np.arange(n),
        open=100.,high=101.,low=99.,close=100.,vol=100.,delta=0.,shares=1000.,cap=100000.))
    return g,days,dict(zip(days,np.linspace(120,90,n)))

def test_failed_break_only_in_down_regime():
    g,days,idx=fixture()
    g.loc[99,["open","high","low","close","vol"]]=[99,103,97,102,200]
    q,state,safe=m.masks(g,idx)
    assert state.iloc[-1]=="D" and safe.iloc[-1] and q.down_failed_break.iloc[-1]
    assert not m.masks(g,{d:100. for d in days})[0].down_failed_break.iloc[-1]

def test_accumulation_release_uses_prior_volume_and_target_regime():
    g,days,idx=fixture()
    for i in range(89,99):
        g.loc[i,["open","close","high","low"]]=[99.5+(i-89)*.1,100+(i-89)*.1,101,99]
    g.loc[99,["open","high","low","close","vol"]]=[101,104,100,103,200]
    # Keep quiet predicate deterministic for this unit: earlier close noise
    # establishes a larger historical width than the last 20 sessions.
    for i in range(30,70):
        g.loc[i,["open","close","high","low"]]=[100,100+(-1)**i*3,104,96]
    q,state,safe=m.masks(g,{d:100. for d in days})
    assert state.iloc[-1]=="S" and safe.iloc[-1]
    assert q.side_accumulation_release.iloc[-1]
    assert not m.masks(g,idx)[0].side_accumulation_release.iloc[-1]

def test_future_stock_and_index_changes_cannot_change_prior_masks():
    g,days,idx=fixture()
    a=m.masks(g.iloc[:90],{d:idx[d] for d in days[:90]})[0]
    g.loc[90:,["open","high","low","close","vol"]]=[300,310,290,300,9999]
    idx.update({d:9999. for d in days[90:]})
    pd.testing.assert_frame_equal(a,m.masks(g,idx)[0].iloc[:90])

def test_pending_not_treated_as_loss_and_comparison_scope(monkeypatch):
    g,days,idx=fixture()
    def fake(x,y):
        q=pd.DataFrame(False,index=x.index,columns=m.RULES)
        q.loc[x.index[-1],"down_failed_break"]=True
        return q,pd.Series("D",index=x.index),pd.Series(True,index=x.index)
    monkeypatch.setattr(m,"masks",fake)
    stats=defaultdict(m.v1.blank)
    m.replay(g,idx,"KOSPI",days,stats,{})
    a=stats[("KOSPI","historical_review","down_failed_break")]
    b=stats[("KOSPI","historical_review","down_reclaim_control")]
    assert a["eligible"]==b["eligible"] and a["clean_opportunities"]==b["clean_opportunities"]
    assert a["pending"]==1 and m.v1.summary(a)["mean_net_pct"] is None
