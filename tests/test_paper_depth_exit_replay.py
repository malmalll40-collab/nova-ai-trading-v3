from datetime import date,datetime,timedelta
import pandas as pd
import pytest
import nova_paper_depth_exit_replay as m
from nova_paper_cloud_ledger import fee

DAYS=["20261211","20261214","20261215","20261216","20261217"]
ITEM=dict(symbol="005930.KS",receipt_sha256="a"*64,filled=10,notional=100000,fee=300)
CANDIDATE=dict(atr=500,receipt_sha256="a"*64,market="KOSPI",code="005930")

def frame():
    return pd.DataFrame([dict(day=d,code="005930",open=10000,high=10400,low=9600,close=10100) for d in DAYS])

def test_exit_first_day_extremes_are_not_post_entry_evidence():
    g=frame();g.loc[0,["high","low"]]=[13000,8000]
    z=m.settle_position(ITEM,CANDIDATE,g,DAYS)
    assert z["stop"]==9000 and z["target"]==11500
    assert z["exit_day"]==DAYS[-1] and z["exit_reason"]=="HORIZON"
    assert z["marks"][0]==dict(day=DAYS[0],value=101000,closed=False)
    assert z["pnl_krw"]==101000-fee(101000,30)-100300

def test_exit_both_touched_stop_first_and_freeze_cash():
    g=frame();g.loc[1,["high","low"]]=[12000,8900]
    z=m.settle_position(ITEM,CANDIDATE,g,DAYS)
    assert z["exit_reason"]=="STOP" and z["exit_price"]==9000
    assert z["pnl_krw"]==90000-270-100300
    assert all(x["value"]==89730 and x["closed"] for x in z["marks"][1:])

def test_exit_gap_and_target_cap():
    g=frame();g.loc[1,["open","low"]]=[8500,8400]
    assert m.settle_position(ITEM,CANDIDATE,g,DAYS)["exit_price"]==8500
    g=frame();g.loc[1,["open","high"]]=[12000,12500]
    z=m.settle_position(ITEM,CANDIDATE,g,DAYS)
    assert z["exit_reason"]=="TARGET_GAP_CAPPED" and z["exit_price"]==11500

def test_exit_target_and_invalid_path():
    g=frame();g.loc[1,"high"]=11600
    assert m.settle_position(ITEM,CANDIDATE,g,DAYS)["exit_reason"]=="TARGET"
    with pytest.raises(ValueError,match="PATH"):
        m.settle_position(ITEM,CANDIDATE,g.iloc[:-1],DAYS)
    with pytest.raises(ValueError,match="ATR"):
        m.levels(100000,10,float("nan"))

def fixture(monkeypatch):
    ds=[date(2026,12,d) for d in (10,11,14,15,16,17,18)]
    observed=datetime.fromisoformat("2026-12-11T09:00:01+09:00")
    now=datetime.fromisoformat("2026-12-18T08:45:00+09:00")
    times={d:datetime.fromisoformat("2026-12-18T08:10:00+09:00") for d in DAYS}
    cap=m.POLICY["capital"];arms=m.f.POLICY["arms"]
    receipt=dict(entry_day=ds[1].isoformat(),observed_at=observed.isoformat(),receipt_sha256="b"*64,
        preview=dict(arms={a:dict(preview_cost=100300,candidates=[dict(ITEM)]) for a in arms}))
    rd=dict(arms={a:dict(candidates=[dict(CANDIDATE)]) for a in arms})
    monkeypatch.setattr(m.entry,"verify",lambda *a:dict(state="RECEIPT_MATCH"))
    monkeypatch.setattr(m.bridge,"build",lambda *a:dict(rounds=[rd]))
    monkeypatch.setattr(m.outcomes,"read_batch",lambda *a:{})
    monkeypatch.setattr(m.outcomes,"replay",lambda *a,**k:[dict(receipt_sha256="a"*64,arm=arm,status="resolved",market="KOSPI",code="005930") for arm in arms])
    rows=[(ds[1],observed,observed,"c"*64,b"",observed-timedelta(minutes=10))]
    return receipt,rows,{"KOSPI":frame()},ds,now,[[d,"d"*64] for d in DAYS],times,{}

def test_exit_full_round_reconciles_and_keeps_research_scope(monkeypatch):
    args=fixture(monkeypatch)
    z=m.evaluate(*args)
    assert z["state"]=="SETTLED_RESEARCH_ONLY"
    for a in z["arms"].values():
        assert len(a["equity_curve"])==5 and a["filled"]==1
        assert a["equity_curve"][-1]["equity"]==m.POLICY["capital"]+a["pnl_krw"]
    assert z["orders_enabled"] is False and z["db_write"] is False
    assert z["independent_performance_verified"] is False and z["comparison_order"]==[]

def test_exit_maturity_receipt_and_archive_gates(monkeypatch):
    args=list(fixture(monkeypatch))
    early=args.copy();early[4]=datetime.fromisoformat("2026-12-15T08:45:00+09:00")
    assert m.evaluate(*early)["state"]=="PENDING_MATURITY"
    missing=args.copy();missing[6]={}
    assert m.evaluate(*missing)["state"]=="OUTCOME_ARCHIVE_BLOCKED"
    monkeypatch.setattr(m.entry,"verify",lambda *a:dict(state="RECEIPT_BLOCKED"))
    assert m.evaluate(*args)["state"]=="ENTRY_RECEIPT_BLOCKED"

def test_exit_unknown_continuity_blocks_whole_cohort(monkeypatch):
    args=fixture(monkeypatch)
    monkeypatch.setattr(m.outcomes,"replay",lambda *a,**k:[dict(receipt_sha256="a"*64,arm=arm,status="unknown",market="KOSPI",code="005930") for arm in m.f.POLICY["arms"]])
    assert m.evaluate(*args)["state"]=="OUTCOME_CONTINUITY_BLOCKED"
