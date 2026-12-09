from collections import defaultdict
import numpy as np
import pandas as pd
import nova_candle_core_replay as a

def frame(n=80):
    c=np.linspace(100,120,n)
    return pd.DataFrame(dict(code="X",seq=np.arange(n),day=pd.date_range("2024-01-01",periods=n).strftime("%Y%m%d"),
        open=c-.1,close=c,high=c+1,low=c-1,vol=1000.))

def test_warning_excludes_signal_and_expires(monkeypatch):
    g=frame()
    m=pd.DataFrame({"bearish_harami":False},index=g.index);m.loc[10,"bearish_harami"]=True
    monkeypatch.setattr(a,"masks",lambda _:m)
    w=a.warning(g)
    assert list(np.flatnonzero(w))==list(range(11,16))

def test_fixed_cohort_no_refill_and_unknown(monkeypatch):
    from types import SimpleNamespace
    g=frame(77)
    monkeypatch.setattr(a,"decide",lambda *x:SimpleNamespace(signal="BUY",risk_veto=False))
    monkeypatch.setattr(a,"_core_at",lambda *x:{"status":"READY","signal":"BUY"})
    w=pd.Series(False,index=g.index);w.iloc[64]=True
    monkeypatch.setattr(a,"warning",lambda _:w)
    s=defaultdict(a.blank);last={}
    a.replay(g,{},s,last);rows=a.summary(s)
    for family in a.FAMILIES:
        get=lambda group:next(x for x in rows if x["family"]==family and x["group"]==group and x["period"]=="all")
        assert (get("all")["events"],get("all")["resolved"],get("all")["unknown"])==(3,2,1)
        assert get("warning")["events"]==1 and get("retained")["events"]==2

def test_real_rule_calls_future_prefix(monkeypatch):
    g=frame(90)
    # A monotonic RSI=100 fixture cannot pass momentum; exercise a valid pullback instead.
    g['low']=g.close-3
    from engine import feature_frame,Config,decide
    from core_comparison import _core_at
    f=g[["open","high","low","close","vol"]].copy();f.columns=["Open","High","Low","Close","Volume"]
    f.index=pd.to_datetime(g.day,format="%Y%m%d")
    m=dict(zip(f.index.strftime("%Y-%m-%d"),np.linspace(100,102,len(f))))
    full=feature_frame(f,"스윙");prefix=feature_frame(f.iloc[:76],"스윙")
    assert decide(full,Config.for_mode("스윙"),75).signal==decide(prefix,Config.for_mode("스윙"),75).signal
    assert _core_at(full,75,m)==_core_at(prefix,75,m)
    s=defaultdict(a.blank);a.replay(g,m,s,{})
    assert a.summary(s)

def test_discontinuous_input_rejected():
    import pytest
    g=frame();g.loc[70:,"seq"]+=1
    with pytest.raises(ValueError,match="CONTINUITY"):a.replay(g,{},defaultdict(a.blank),{})
