from datetime import datetime,time
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pytest
import nova_evolution_forward_batch as b
import nova_evolution_forward_contract as f
KST=ZoneInfo("Asia/Seoul")

def fixture(monkeypatch):
    ds=list(pd.bdate_range(end="2026-12-23",periods=85).date)
    j=ds.index(f.ANCHOR);days=[d.strftime("%Y%m%d") for d in ds[:j]]
    frames={m:pd.DataFrame(dict(day=days,code=m+"1",open=100.,high=102.,low=98.,close=100.,vol=1000.,shares=10000.,cap=1000000.,delta=0.)) for m in b.PANEL_SHA}
    chosen={m:[m+"1",m+"2"] for m in b.PANEL_SHA}
    index={m:dict(zip(days,np.arange(len(days))+100.)) for m in b.PANEL_SHA}
    def panel(m,codes):
        if set(codes)!=set(chosen[m]) or len(codes)!=2:raise ValueError("PANEL")
    monkeypatch.setattr(b,"verify_panel",panel);monkeypatch.setattr(f,"verify_panel",panel)
    published=lambda now,s:ds[j-1]
    monkeypatch.setattr(b,"latest_published",published);monkeypatch.setattr(f,"latest_published",published)
    def forced(g,idx):
        return pd.DataFrame(dict(breakout=False,side_release=False),index=g.index),pd.Series("S",index=g.index),pd.Series(2.,index=g.index),None
    monkeypatch.setattr(f,"features",forced)
    now=datetime.combine(ds[j],time(8,45),KST);op=datetime.combine(ds[j],time(9),KST)
    source=[[d,"a"*64] for d in days if d>"20261125"]
    return frames,index,ds,now,op,chosen,source

def test_full_coverage_including_no_signal_and_missing(monkeypatch):
    q=b.prepare(*fixture(monkeypatch))
    for m,r in q["reports"].items():
        assert r["panel_count"]==2 and r["unavailable"]==[m+"2"]
        assert len(r["receipts"])==1 and r["receipts"][0]["arms"]==[]
    now,op,packed,h=b.validate(q)
    assert now<op and len(h)==64 and packed
    assert not q["independent_observation_verified"]

def test_missing_source_and_duplicate_block(monkeypatch):
    args=list(fixture(monkeypatch));args[-1]=args[-1][1:]
    with pytest.raises(ValueError,match="SOURCE_DAYS"):b.prepare(*args)
    args=list(fixture(monkeypatch));args[0]["KOSPI"]=pd.concat([args[0]["KOSPI"],args[0]["KOSPI"].iloc[:1]])
    with pytest.raises(ValueError,match="SOURCE_SCOPE"):b.prepare(*args)

def test_tampering_and_missing_coverage(monkeypatch):
    q=b.prepare(*fixture(monkeypatch));x=q["reports"]["KOSPI"]["receipts"][0]
    x["atr"]=99.
    with pytest.raises(ValueError,match="RECEIPT"):b.validate(q)
    q=b.prepare(*fixture(monkeypatch));q["reports"]["KOSPI"]["unavailable"]=[]
    with pytest.raises(ValueError,match="COVERAGE"):b.validate(q)

def test_store_refuses_invalid_before_connection(monkeypatch):
    import nova_evolution_forward_store as store
    import psycopg
    def forbidden(*a,**kw):raise AssertionError("unexpected connection")
    monkeypatch.setattr(psycopg,"connect",forbidden)
    with pytest.raises(ValueError,match="POLICY"):store.persist("fixture",{})
