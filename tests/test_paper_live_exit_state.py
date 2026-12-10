from datetime import datetime,timedelta
import nova_paper_live_exit_state as m

OPEN=datetime.fromisoformat("2026-12-11T09:00:00+09:00")
CLOSE=OPEN.replace(hour=15,minute=30)
def pos():
    return m.initial("005930.KS","a"*64,OPEN.isoformat(),10,100000,500)
def book(bid=9000,shares=10,second=5):
    at=OPEN+timedelta(seconds=second)
    return dict(symbol="005930.KS",exchange="KRX",symbol_verified=True,exchange_verified=True,
        session_verified=True,quantity_shares_verified=True,price_krw_verified=True,source_verified=True,
        observed_at=at.isoformat(),reference_time=at.isoformat(),
        bids=[dict(price=bid,shares=shares)],asks=[dict(price=bid+100,shares=100)])
def step(p,b,second=5,**kw):
    return m.step(p,b,OPEN+timedelta(seconds=second),OPEN,CLOSE,**kw)
def test_stop_uses_visible_bid_not_stop_price():
    q=step(pos(),book(8500))
    assert q["state"]=="VIRTUAL_EXIT_COMPLETE"
    assert q["event"]["notional"]==85000 and q["event"]["intent"]=="STOP"
    assert q["closed_pnl_krw"]==85000-m.fee(85000,30)-100300
    assert not q["orders_enabled"] and not q["db_write"]

def test_partial_stop_stays_active_and_never_reuses_quote():
    b=book(8500,4)
    q=step(pos(),b);p=q["position"]
    assert q["state"]=="VIRTUAL_EXIT_PARTIAL" and p["remaining"]==6
    assert step(p,b)["state"]=="DUPLICATE_OR_OLDER_QUOTE"
    q=step(p,book(10000,10,6),6)
    assert q["state"]=="VIRTUAL_EXIT_COMPLETE" and q["event"]["filled"]==6
    assert q["position"]["sold_notional"]==94000
    assert step(q["position"],book(10000,10,7),7)["state"]=="POSITION_CLOSED"

def test_target_limit_and_stop_override():
    q=step(pos(),book(11500,4));p=q["position"]
    assert q["event"]["intent"]=="TARGET" and p["remaining"]==6
    q=step(p,book(11000,10,6),6)
    assert q["state"]=="VIRTUAL_EXIT_WAIT" and q["event"]["filled"]==0
    q=step(q["position"],book(8900,10,7),7)
    assert q["state"]=="VIRTUAL_EXIT_COMPLETE" and q["event"]["intent"]=="STOP"

def test_unverified_stale_and_tampered_data_blocks():
    p=pos();b=book();b["source_verified"]=False
    assert step(p,b)["state"]=="UNVERIFIED_BOOK"
    assert step(p,book(),8)["state"]=="STALE_OR_PREENTRY"
    p["remaining"]=1
    assert step(p,book())["state"]=="EXIT_INPUT_BLOCKED"

def test_monitoring_and_quote_hash_chain():
    p=pos();q=step(p,book(10000))
    assert q["state"]=="MONITORING" and q["position"]["remaining"]==10
    assert q["event"]["previous_state_sha256"]==p["state_sha256"]
    z=step(q["position"],book(10000,10,6),6)
    assert z["event"]["previous_event_sha256"]==q["event"]["event_sha256"]

def test_horizon_and_session_gates():
    p=pos()
    assert step(p,book(),horizon_exit=True)["state"]=="HORIZON_WINDOW_BLOCKED"
    assert m.step(p,book(),CLOSE,OPEN,CLOSE)["state"]=="OUTSIDE_SESSION"
    seconds=int((CLOSE-OPEN).total_seconds())-30
    q=step(p,book(10000,10,seconds),seconds,horizon_exit=True)
    assert q["state"]=="VIRTUAL_EXIT_COMPLETE" and q["event"]["intent"]=="HORIZON"

def test_zero_liquidity_never_synthesizes_a_fill():
    q=step(pos(),book(8500,0))
    assert q["state"]=="MONITORING" and q["position"]["remaining"]==10
    q=step(pos(),book(8500,2))
    z=step(q["position"],book(8500,0,6),6)
    assert z["state"]=="VIRTUAL_EXIT_WAIT" and z["position"]["remaining"]==8
