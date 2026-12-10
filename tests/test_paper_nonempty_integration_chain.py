"""Nonempty synthetic integration: exercise actual production module boundaries.

Only universe membership and signal generation are controlled fixtures. No
provider, network, database write, production orders or real performance claim.
The receipt, bridge, entry pack/readback, exit replay, risk report and live
journal are real implementations, not mocks. Dates are hypothetical fixtures.
"""
from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pytest
import nova_evolution_forward_contract as f
import nova_evolution_forward_batch as batch
import nova_paper_depth_store as store
import nova_paper_depth_outcomes as audit
import nova_paper_risk_variant_research as risk
import nova_paper_live_exit_journal as journal
import nova_paper_report_validation as reports
KST=ZoneInfo("Asia/Seoul")

def fixture(monkeypatch):
    ds=list(pd.bdate_range(end="2026-12-23",periods=85).date)
    j=ds.index(f.ANCHOR)
    pre=[d.strftime("%Y%m%d") for d in ds[:j]]
    all_days=[d.strftime("%Y%m%d") for d in ds[:j+5]]
    chosen={"KOSPI":["005930"],"KOSDAQ":["247540"]}
    def panel(m,codes):
        if sorted(codes)!=chosen[m]:raise ValueError("PANEL")
    monkeypatch.setattr(batch,"verify_panel",panel)
    monkeypatch.setattr(f,"verify_panel",panel)
    def forced(g,idx):
        return pd.DataFrame(dict(breakout=True,side_release=True),index=g.index),pd.Series("S",index=g.index),pd.Series(400.,index=g.index),None
    monkeypatch.setattr(f,"features",forced)
    frames={m:pd.DataFrame(dict(day=all_days,code=chosen[m][0],open=10000.,
        high=10400.,low=9600.,close=10000.,vol=1000.,shares=10000.,cap=100000000.,delta=0.)) for m in chosen}
    prefix={m:g[g.day.isin(pre)].copy() for m,g in frames.items()}
    idx={m:dict(zip(pre,np.arange(len(pre))+100.)) for m in chosen}
    now=datetime.combine(f.ANCHOR,time(8,45),KST)
    op=datetime.combine(f.ANCHOR,time(9),KST)
    source=[[d,"a"*64] for d in pre if d>"20261125"]
    q=batch.prepare(prefix,idx,ds,now,op,chosen,source)
    prepared,opening,raw,h=batch.validate(q)
    parent=(op.date(),prepared,opening,h,raw,now+timedelta(seconds=1))
    times={d:now-timedelta(minutes=10) for d,_ in source}
    obs=op+timedelta(seconds=2)
    books={}
    for m,codes in chosen.items():
        symbol=codes[0]+(".KS" if m=="KOSPI" else ".KQ")
        books[symbol]=dict(symbol=symbol,exchange="KRX",symbol_verified=True,exchange_verified=True,
            session_verified=True,quantity_shares_verified=True,price_krw_verified=True,source_verified=True,
            observed_at=obs.isoformat(),reference_time=obs.isoformat(),
            bids=[dict(price=9700,shares=1000)],asks=[dict(price=9800,shares=3),dict(price=9900,shares=1000)])
    day,opening,observed,parent_hash,entry_hash,packed=store.pack([parent],ds,obs,source,times,books)
    entry=(day,opening,observed,parent_hash,entry_hash,packed,obs+timedelta(seconds=1))
    hashes=list(source)
    for i,d in enumerate(ds[j:j+5]):
        key=d.strftime("%Y%m%d");hashes.append([key,"b"*64])
        times[key]=datetime.combine(ds[j+i+1],time(8,10),KST)
    after=datetime.combine(ds[j+5],time(8,45),KST)
    return parent,entry,frames,ds,obs,after,hashes,times,books

def test_nonempty_depth_risk_and_report_roundtrip(monkeypatch):
    p,e,frames,ds,obs,after,hashes,times,books=fixture(monkeypatch)
    q=store.read_batch(e,[p],ds,hashes,times)
    assert q["receipt"]["preview"]["arms"][risk.BASE]["preview_cost"]>0
    z=audit.evaluate([e],[p],frames,ds,after,hashes,times)
    assert z["state"]=="DEPTH_OUTCOMES_RESEARCH_ONLY",z
    assert z["settled_rounds"]==1 and z["arms"][risk.BASE]["filled"]==2
    v=risk.evaluate([e],[p],frames,ds,after,hashes,times)
    assert v["state"]=="VARIANT_COLLECTING" and v["settled_rounds"]==1
    assert not v["proposals"] and not v["auto_apply"]
    display=reports.risk_report(v)
    assert display["metrics"]["half_slot"]["fills"]==2
    assert not display["orders_enabled"] and not display["actual_fill_verified"]

def test_nonempty_entry_to_live_exit_recovery(monkeypatch):
    p,e,frames,ds,obs,after,hashes,times,books=fixture(monkeypatch)
    pre=[d for d in ds if d<=obs.date()]
    seeds=journal.seed(e,[p],pre,hashes,times)
    assert len(seeds)==6
    s=seeds[(risk.BASE,"005930.KS")]
    pos=s["position"]
    at=obs+timedelta(seconds=2)
    book=dict(books["005930.KS"],observed_at=at.isoformat(),reference_time=at.isoformat(),
        bids=[dict(price=8800,shares=1)],asks=[dict(price=8900,shares=1000)])
    a=journal.next_record(s,pos,book,at,pre)
    assert a["state"]=="EXIT_RECORD_READY" and a["payload"]["position"]["remaining"]==pos["quantity"]-1
    btime=at+timedelta(seconds=1)
    b=journal.next_record(s,a["payload"]["position"],dict(book,observed_at=btime.isoformat(),reference_time=btime.isoformat(),
        bids=[dict(price=8800,shares=1000)]),btime,pre)
    assert b["state"]=="EXIT_RECORD_READY"
    records=[(1,a["digest"],a["packed"],at),(2,b["digest"],b["packed"],btime)]
    z=journal.replay(s,records,pre,btime)
    assert z["position_closed"] and z["closed_pnl_krw"]==b["closed_pnl_krw"]
    assert not z["continuous_monitoring_verified"] and not z["orders_enabled"]

def test_missing_observed_outcome_never_yields_risk_proposal(monkeypatch):
    p,e,frames,ds,obs,after,hashes,times,books=fixture(monkeypatch)
    # A missing last-day bar destroys the historical continuity proof.
    frames["KOSPI"]=frames["KOSPI"].iloc[:-1]
    z=risk.evaluate([e],[p],frames,ds,after,hashes,times)
    assert z["state"]=="VARIANT_DATA_QUALITY_HOLD"
    assert z["settled_rounds"]==0 and not z["proposals"]
