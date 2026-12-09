from datetime import datetime,time
import numpy as np
import pandas as pd
import pytest
import nova_evolution_forward_contract as a
from zoneinfo import ZoneInfo
KST=ZoneInfo("Asia/Seoul")
def fixture(monkeypatch):
    ds=list(pd.bdate_range(end="2026-12-23",periods=85).date)
    j=ds.index(a.ANCHOR)
    days=[d.strftime("%Y%m%d") for d in ds]
    g=pd.DataFrame(dict(day=days,code="X",open=100.,high=102.,low=98.,close=100.,vol=1000.))
    idx=dict(zip(days,np.arange(len(days))+100.))
    monkeypatch.setattr(a,"verify_panel",lambda m,c:None)
    monkeypatch.setattr(a,"latest_published",lambda now,s:max(d for d in s if d<now.date()))
    def forced(f,idx):
        assert set(idx)==set(f.day)
        return pd.DataFrame(dict(breakout=True,side_release=True),index=f.index),pd.Series("S",index=f.index),pd.Series(2.,index=f.index),None
    monkeypatch.setattr(a,"features",forced)
    op=datetime.combine(ds[j],time(9),KST)
    now=datetime.combine(ds[j],time(8,45),KST)
    return ds,j,g,idx,now,op
def test_observe_settle_and_prefix_binding(monkeypatch):
    ds,j,g,idx,now,op=fixture(monkeypatch)
    q=a.observe(g.iloc[:j],idx,ds,now,op,"KOSPI",["X"],"a"*64)
    assert q["arms"]==a.POLICY["arms"]
    assert not q["signal_authorized"]
    after=datetime.combine(ds[j+5],time(8,45),KST)
    p=a.settle(q,g.iloc[:j+5],ds,after,"b"*64)
    assert p["state"]=="RESEARCH_SETTLED" and len(p["results"])==3
    revised=g.iloc[:j+5].copy();revised.loc[0,"vol"]=999.
    with pytest.raises(ValueError,match="ANCHOR_CHANGED"):a.settle(q,revised,ds,after,"b"*64)
def test_future_bars_late_observation_and_unmatured(monkeypatch):
    ds,j,g,idx,now,op=fixture(monkeypatch)
    with pytest.raises(ValueError,match="CONTINUITY"):a.observe(g.iloc[:j+1],idx,ds,now,op,"KOSPI",["X"],"a"*64)
    with pytest.raises(ValueError,match="OBSERVATION_WINDOW"):a.observe(g.iloc[:j],idx,ds,op,op,"KOSPI",["X"],"a"*64)
    q=a.observe(g.iloc[:j],idx,ds,now,op,"KOSPI",["X"],"a"*64)
    with pytest.raises(ValueError,match="NOT_MATURE"):a.settle(q,g.iloc[:j+5],ds,now,"b"*64)
def test_unknown_and_tampered_receipt(monkeypatch):
    ds,j,g,idx,now,op=fixture(monkeypatch)
    q=a.observe(g.iloc[:j],idx,ds,now,op,"KOSPI",["X"],"a"*64)
    after=datetime.combine(ds[j+5],time(8,45),KST)
    p=a.settle(q,g.iloc[:j+4],ds,after,"b"*64)
    assert p["state"]=="UNKNOWN_CONTINUITY" and all(x["status"]=="unknown" for x in p["results"])
    q["atr"]=99.
    with pytest.raises(ValueError,match="RECEIPT"):a.settle(q,g.iloc[:j+5],ds,after,"b"*64)
