import numpy as np
import pandas as pd
import pytest
import nova_candle_pattern_evolution as m

def frame(down=True,n=30):
    c=np.linspace(120,90,n) if down else np.linspace(90,120,n)
    return pd.DataFrame(dict(open=c+.3,close=c,high=c+1,low=c-1))

def set_bar(g,i,o,h,l,c):
    g.loc[i,["open","high","low","close"]]=[o,h,l,c]

def test_twenty_pattern_catalog():
    assert len(m.PATTERNS)==len(set(m.PATTERNS))==20
    assert m.HORIZONS==(1,3,5,10,20)

def test_hammer_and_hanging_man_distinct_context():
    for down,name,other in [(True,"hammer","hanging_man"),(False,"hanging_man","hammer")]:
        g=frame(down)
        set_bar(g,15,99,100.1,96,100)
        q=m.masks(g)
        assert q.loc[15,name] and not q.loc[15,other]

def test_inverted_hammer_and_shooting_star():
    for down,name,other in [(True,"inverted_hammer","shooting_star"),(False,"shooting_star","inverted_hammer")]:
        g=frame(down)
        set_bar(g,15,99,103,98.9,100)
        q=m.masks(g)
        assert q.loc[15,name] and not q.loc[15,other]

def test_bullish_and_bearish_engulfing():
    g=frame()
    set_bar(g,14,104,105,100,101)
    set_bar(g,15,100,106,99,105)
    assert m.masks(g).loc[15,"bullish_engulfing"]
    g=frame(False)
    set_bar(g,14,100,105,99,104)
    set_bar(g,15,105,106,98,99)
    assert m.masks(g).loc[15,"bearish_engulfing"]

def test_future_cannot_change_masks():
    g=frame()
    q=m.masks(g.iloc[:20])
    g.loc[20:,"high"]*=2
    pd.testing.assert_frame_equal(q,m.masks(g).iloc[:20])

def test_flat_and_invalid_prices():
    g=pd.DataFrame({k:[100.]*30 for k in ["open","high","low","close"]})
    assert not m.masks(g).any().any()
    g.loc[10,"high"]=99
    with pytest.raises(ValueError,match="INVALID_OHLC"):m.masks(g)

def test_outcome_unknown_and_bearish_no_short_profit(monkeypatch):
    g=frame(n=25)
    q=pd.DataFrame(False,index=g.index,columns=m.PATTERNS)
    q.loc[4,"bearish_engulfing"]=True
    q.loc[24,"hammer"]=True
    monkeypatch.setattr(m,"masks",lambda _:q)
    r=m.audit_segment(g,["D"]*len(g))
    down=next(x for x in r if x["pattern"]=="bearish_engulfing" and x["horizon"]==5 and x["regime"]=="all")
    assert down["resolved"]==down["directional_hits"]==1 and down["net_sum"]<0
    up=next(x for x in r if x["pattern"]=="hammer" and x["horizon"]==20 and x["regime"]=="all")
    assert up["events"]==up["unknown"]==1 and up["resolved"]==0

def test_nonoverlap_and_regime_validation(monkeypatch):
    g=frame()
    q=pd.DataFrame(False,index=g.index,columns=m.PATTERNS)
    q.loc[[5,6,10,11],"hammer"]=True
    monkeypatch.setattr(m,"masks",lambda _:q)
    rows=m.audit_segment(g,["D"]*len(g))
    r=next(x for x in rows if x["pattern"]=="hammer" and x["horizon"]==5 and x["regime"]=="all")
    assert r["events"]==2 and r["resolved"]==2
    with pytest.raises(ValueError,match="REGIME_SCOPE"):m.audit_segment(g,["?"]*len(g))
