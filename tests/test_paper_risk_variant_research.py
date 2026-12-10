from datetime import datetime
import pandas as pd
import nova_paper_risk_variant_research as m

OBS=datetime.fromisoformat("2026-12-11T09:00:01+09:00")
DAYS=["20261211","20261214","20261215","20261216","20261217"]

def fixture(regime="D"):
    c=dict(market="KOSPI",code="005930",receipt_sha256="a"*64,
        observed_at="2026-12-11T08:45:00+09:00",next_open_at="2026-12-11T09:00:00+09:00",
        reference=10000,atr=500,regime=regime,arm=m.BASE)
    rd=dict(entry_day="2026-12-11",batch_digest="b"*64,cohort_complete=True,
        arms={a:dict(candidates=[c] if a==m.BASE else []) for a in m.audit.ARMS})
    book=dict(symbol="005930.KS",exchange="KRX",symbol_verified=True,exchange_verified=True,
        session_verified=True,quantity_shares_verified=True,price_krw_verified=True,source_verified=True,
        observed_at=OBS.isoformat(),reference_time="2026-12-11T09:00:00+09:00",
        bids=[dict(price=9900,shares=1000)],asks=[dict(price=10000,shares=1000)])
    g=pd.DataFrame([dict(day=d,code="005930",open=10000,high=10400,low=9600,close=10100) for d in DAYS])
    return rd,{"005930.KS":book},{"KOSPI":g}

def test_half_slot_reprices_and_keeps_full_capital_denominator():
    rd,books,frames=fixture()
    q=m.variant(rd,books,OBS,frames,DAYS,"half_slot")
    assert q["filled"]==1 and q["excluded"]==0
    # 99 shares after per-side fee, not a scaled existing PnL.
    pnl=99*10100-m.fee(99*10100,30)-99*10000-m.fee(99*10000,30)
    assert q["pnl_krw"]==pnl and q["return_pct"]==100*pnl/m.audit.CAPITAL

def test_regime_filter_excludes_down_without_lookahead():
    rd,books,frames=fixture("D")
    q=m.variant(rd,books,OBS,frames,DAYS,"up_side_only")
    assert q["filled"]==0 and q["excluded"]==1 and q["pnl_krw"]==0
    rd,books,frames=fixture("S")
    assert m.variant(rd,books,OBS,frames,DAYS,"up_side_only")["filled"]==1

def test_adaptive_exit_uses_tighter_stop_only_after_entry_day():
    rd,books,frames=fixture("D")
    g=frames["KOSPI"]
    g.loc[0,["high","low"]]=[13000,8000]
    g.loc[1,"low"]=9200
    q=m.variant(rd,books,OBS,frames,DAYS,"regime_bracket")
    assert q["pnl_krw"]<0
    # 199 shares, 1.5 ATR stop at 9250
    assert q["pnl_krw"]==199*9250-m.fee(199*9250,30)-199*10000-m.fee(199*10000,30)

def test_same_market_regime_preserves_original_exit_policy():
    rd,books,frames=fixture("A")
    assert m.variant(rd,books,OBS,frames,DAYS,"half_slot")==m.variant(rd,books,OBS,frames,DAYS,"half_slot_regime_bracket")

def test_no_observations_is_not_discovery_or_performance():
    q=m.evaluate([],[],{},[],OBS,[],{})
    assert q["state"]=="VARIANT_COLLECTING" and q["settled_rounds"]==0 and q["proposals"]==[]
    assert q["auto_apply"] is False and q["orders_enabled"] is False

def test_missing_or_blocked_baseline_refuses_discovery(monkeypatch):
    monkeypatch.setattr(m.audit,"evaluate",lambda *args:dict(state="INCOMPLETE_DEPTH_RESEARCH"))
    q=m.evaluate([],[],{},[],OBS,[],{})
    assert q["state"]=="VARIANT_DATA_QUALITY_HOLD" and q["proposals"]==[]

def test_disabled_and_unexpected_archive_report_fail_closed(monkeypatch):
    assert m.run({})["state"]=="VARIANT_DISABLED"
    monkeypatch.setattr(m.audit,"run",lambda *args,**kw:dict(state="OUTCOME_ARCHIVE_BLOCKED",policy_sha256="a"*64))
    q=m.run({"NOVA_PAPER_VARIANT_RESEARCH_ENABLED":"1","NOVA_ATR_SOURCE_READ_DSN":"fixture",m.audit.preflight.KEY:"fixture"})
    assert q["state"]=="VARIANT_SOURCE_BLOCKED" and q["proposals"]==[] and not q["db_write"]
