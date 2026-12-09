from datetime import datetime,time,timedelta
from copy import deepcopy
import pandas as pd
import pytest
import nova_evolution_forward_outcomes as o
import nova_evolution_forward_contract as f
import nova_evolution_forward_batch as b
import nova_evolution_forward_runner as runner
from zoneinfo import ZoneInfo
import numpy as np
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



def sample(monkeypatch):
    args=fixture(monkeypatch)
    frames,idx,ds,now,opening,chosen,source=args
    j=ds.index(f.ANCHOR)
    q=b.prepare(*args)
    for m in q["reports"]:
        r=q["reports"][m]["receipts"][0]
        r["arms"]=["breakout_next_open","breakout_limit_half_atr"]
        r["receipt_sha256"]=f.receipt_hash(r)
    times={d:now-timedelta(minutes=5) for d,_ in source}
    for d in ds[j:j+5]:
        day=d.strftime("%Y%m%d")
        source.append([day,"b"*64]);times[day]=now+timedelta(days=1)
        for m in frames:
            row=frames[m].iloc[-1:].copy();row["day"]=day
            frames[m]=pd.concat([frames[m],row],ignore_index=True)
    # prepare retains reference to source list: restore frozen observation scope.
    q["source_days"]=[x for x in source if x[0]<=q["asof"].replace("-","")]
    monkeypatch.setattr(o,"latest_published",lambda t,s:max(d for d in s if d<t.date()))
    monkeypatch.setattr(f,"latest_published",lambda t,s:max(d for d in s if d<t.date()))
    return q,frames,ds,now,source,times

def test_mature_outcomes_and_pending(monkeypatch):
    q,frames,ds,now,hashes,times=sample(monkeypatch)
    j=ds.index(f.ANCHOR);after=datetime.combine(ds[j+5],time(8,45),KST)
    z=o.replay(q,frames,ds,now,hashes,times,now)
    assert len(z)==4 and all(r["status"]=="pending" for r in z)
    z=o.replay(q,frames,ds,after,hashes,times,now)
    assert len(z)==4 and all(r["status"]=="resolved" for r in z)
    summary=o.summarize(z)
    assert summary["breakout_next_open"]["resolved"]==2
    assert summary["breakout_limit_half_atr"]["mean_net_pct"]>summary["breakout_next_open"]["mean_net_pct"]

def test_missing_and_revised_source(monkeypatch):
    q,frames,ds,now,hashes,times=sample(monkeypatch)
    j=ds.index(f.ANCHOR);after=datetime.combine(ds[j+5],time(8,45),KST)
    frames["KOSPI"]=frames["KOSPI"].iloc[:-1]
    z=o.replay(q,frames,ds,after,hashes,times,now)
    assert sum(r["status"]=="unknown" for r in z)==2
    times[q["source_days"][0][0]]=now+timedelta(seconds=1)
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):o.replay(q,frames,ds,after,hashes,times,now)

def test_readback_and_summary_integrity(monkeypatch):
    q,frames,ds,now,hashes,times=sample(monkeypatch)
    t,op,packed,h=b.validate(q)
    row=(op.date(),t,op,h,packed,t+timedelta(seconds=2))
    assert o.read_batch(row)==q
    with pytest.raises(ValueError,match="BATCH_DIGEST"):o.read_batch((*row[:4],packed+b" ",row[-1]))
    r=dict(entry_day=q["entry_day"],market="KOSPI",code="X",arm="breakout_next_open",status="unknown",net_pct=None)
    assert o.summarize([r])["breakout_next_open"]["unknown_minus100_per_mature_event_pct"]==-100
    with pytest.raises(ValueError,match="IDENTITY"):o.summarize([r,r])

def test_outcome_mode_read_only(monkeypatch):
    assert runner.run(None,mode="outcomes",env={})["state"]=="DISABLED"
    with pytest.raises(ValueError,match="MODE"):runner.run(None,mode="outcomes",apply=True,env={})
    monkeypatch.setattr(o,"run",lambda a,b,c:dict(state="fixture",db_write=False))
    assert runner.run("cache",mode="outcomes",env={"NOVA_EVOLUTION_FORWARD_ENABLED":"1","NOVA_ATR_SOURCE_READ_DSN":"source","NOVA_EVOLUTION_WRITER_DSN":"writer"})==dict(state="fixture",db_write=False)
