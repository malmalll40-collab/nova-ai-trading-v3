from datetime import datetime,timedelta,date
import pandas as pd
import pytest
from krx_publication import KST
import nova_atr_down_store as s
import nova_atr_down_outcomes as o

def report(now=None,op=None):
    now=now or datetime(2026,12,11,8,30,tzinfo=KST)
    op=op or now.replace(hour=9)
    asof=(now.date()-timedelta(days=1)).isoformat()
    days=[[asof.replace("-",""),"a"*64]]
    h=s.b.digest(dict(history=s.b.STOCK_SHA,index_seed=s.ix.SEED_SHA,days=days))
    r=dict(state="DOWN_ATR_PREVIEW_ONLY",policy_sha256=s.d.POLICY_SHA,source_sha256=h,
           asof=asof,expected_entry_day=op.date().strftime("%Y%m%d"),panel_count=400,
           eligible_history_count=1,unverified_or_insufficient_count=399,complete_panel_review=False,
           rows=[],signal_authorized=False,orders_enabled=False,independent_observation_verified=False)
    return dict(state="DOWN_ATR_PREVIEW_ONLY",policy_sha256=s.d.POLICY_SHA,
                prepared_at=now.isoformat(),entry_open=op.isoformat(),asof=asof,source_days=days,
                reports={m:dict(r,market=m,rows=[]) for m in s.ix.MARKETS},
                signal_authorized=False,orders_enabled=False,independent_observation_verified=False,db_write=False)

def candidate(q):
    r=q["reports"]["KOSPI"]
    x=dict(market="KOSPI",code="X",rule=s.d.RULES[2],anchor="20261210",signal_day="20261210",
           policy_sha256=s.d.POLICY_SHA,source_sha256=r["source_sha256"],prepared_at=q["prepared_at"],
           expected_entry_day=r["expected_entry_day"],expected_open_at=q["entry_open"],
           original_stop=90.,atr=5.,new_stop=85.,target=115.,anchor_down=True,entry_prior_down=True,
           signal_authorized=False,orders_enabled=False,independent_observation_verified=False)
    x["id"]=s.b.digest({k:x[k] for k in ("market","code","anchor","rule","policy_sha256")})
    x["receipt_sha256"]=s.b.receipt_hash(x)
    r["rows"].append(x)
    return x

def test_batch_roundtrip_and_digest_rejection():
    q=report();candidate(q)
    now,op,raw,h=s.validate(q)
    row=(op.date(),now,op,h,raw,now+timedelta(seconds=1))
    assert s.read_batch(row)==q
    with pytest.raises(ValueError,match="BATCH_DIGEST"):
        s.read_batch((op.date(),now,op,h,raw+b" ",now))

def test_duplicate_and_down_regime_rejection():
    q=report();x=candidate(q)
    q["reports"]["KOSPI"]["rows"].append(dict(x))
    with pytest.raises(ValueError,match="CANDIDATE"):
        s.validate(q)
    q["reports"]["KOSPI"]["rows"].pop()
    x["entry_prior_down"]=False
    x["receipt_sha256"]=s.b.receipt_hash(x)
    with pytest.raises(ValueError,match="CANDIDATE"):
        s.validate(q)

def test_outcome_stop_first_and_maturity():
    x=candidate(report())
    days=["20261210","20261211"]
    def row(day,op,hi,lo,cl,delta):
        return dict(day=day,code="X",open=op,high=hi,low=lo,close=cl,vol=100,shares=10,cap=cl*10,delta=delta)
    g=pd.DataFrame([row(days[0],95,100,90,94,0),row(days[1],94,120,84,100,6)])
    assert o.settle(x,g,days)["state"]=="STOP"
    g.loc[1,["open","low"]]=[84,83]
    assert o.settle(x,g,days)["state"]=="CANCEL_GAP"
    assert o.settle(x,g.iloc[:1],days)["state"]=="PENDING_OR_DATA_BREAK"
    extended=days+[d.strftime("%Y%m%d") for d in pd.date_range("2026-12-12",periods=19)]
    assert o.settle(x,g.iloc[:1],extended)["state"]=="UNRESOLVED_MATURE"

def test_summary_separates_pending_and_unknown():
    rule=s.d.RULES[0]
    q=o.summarize([dict(id="a",rule=rule,state="TARGET",net_pct=3.,stress_pct=2.),
                   dict(id="b",rule=rule,state="UNRESOLVED_MATURE"),
                   dict(id="c",rule=rule,state="PENDING_OR_DATA_BREAK")])[rule]
    assert q["resolved"]==1 and q["unresolved_mature"]==1 and q["mean_stress_pct"]==2.
    assert q["unknown_minus100_sensitivity_pct"]==-49.
    assert o.summarize([])[rule]["mean_stress_pct"] is None

def test_source_revision_and_late_receipt_rejected():
    q=report();now=datetime.fromisoformat(q["prepared_at"])
    day=q["source_days"][0][0]
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):
        o.replay(q,{},[],[[day,"b"*64]],{day:now},now)
    with pytest.raises(ValueError,match="SOURCE_REVISION_OR_LATE"):
        o.replay(q,{},[],q["source_days"],{day:now+timedelta(seconds=1)},now)
