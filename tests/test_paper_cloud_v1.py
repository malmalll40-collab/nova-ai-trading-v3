from uuid import UUID
import pytest
from nova_paper_cloud_ledger import account,event,replay
from nova_paper_execution_model import freeze,settle
A=str(UUID(int=1))
T="2026-12-09T01:00:00+00:00"
def a(strategy="manual"):return account(A,strategy,10000000,15,15,T)
def e(i,k,q,p,s="005930.KS"):return event(str(UUID(int=i)),k,s,q,p,T)
def test_manual_ledger_matches_browser_rounding():
    s=replay(a(),[e(2,"buy",10,100000),e(3,"mark",0,110000),e(4,"sell",4,110000),e(5,"sell",6,110000)])
    assert s["equity"]==10096850 and s["realized"]==96850 and s["positions"]=={} and s["wins"]==2
def test_invalid_ledger_fails_closed():
    for rows in ([e(2,"sell",1,100)],[e(2,"buy",100,100000000)],[e(2,"mark",0,100)],[e(2,"buy",1,100)]*2):
        with pytest.raises(ValueError):replay(a(),rows)
def test_independent_strategy_accounts():
    x=replay(a("atr"),[e(2,"buy",10,100000)])
    y=replay(a("sideways"),[])
    assert x["cash"]==8998500 and y["cash"]==10000000 and not x["orders_enabled"]
D=["2026-12-09","2026-12-10","2026-12-11","2026-12-14"]
def plan(kind="next_open"):
    return freeze(T,D[0],D[1],D,kind,100 if kind=="next_limit" else None,90,120,3,0,0)
def bars():
    return {d:dict(open=105,high=115,low=101,close=110) for d in D[1:]}
def test_no_same_day_entry_or_future_bar_use():
    with pytest.raises(ValueError):freeze(T,D[0],D[0],D,"next_open",None,90,120,3,0,0)
    assert settle(plan(),bars(),D[2])["state"]=="PENDING"
def test_limit_touch_without_penetration_no_fill():
    b=bars();b[D[1]]["low"]=100
    assert settle(plan("next_limit"),b,D[-1])["state"]=="NO_FILL"
def test_stop_priority_same_bar_and_gap_cancel():
    b=bars();b[D[1]].update(low=89,high=125)
    s=settle(plan(),b,D[-1]);assert s["exit_reason"]=="STOP" and s["exit_price"]==90
    b[D[1]].update(open=89,low=88);assert settle(plan(),b,D[-1])["state"]=="GAP_CANCELLED"
def test_intraday_limit_does_not_credit_same_bar_target():
    b=bars();b[D[1]].update(low=99,high=125)
    s=settle(plan("next_limit"),b,D[-1]);assert s["exit_reason"]=="HORIZON" and s["entry_price"]==100
def test_unknown_not_filled_if_missing_or_invalid_completed_data():
    b=bars();del b[D[-1]];assert settle(plan(),b,D[-1])["state"]=="UNKNOWN"
    b=bars();b[D[-1]]["low"]=0;assert settle(plan(),b,D[-1])["state"]=="UNKNOWN"
