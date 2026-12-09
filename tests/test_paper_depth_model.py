import pytest
from nova_paper_depth_model import simulate
T="2026-12-10T09:10:00+09:00";N="2026-12-10T09:10:01+09:00"
def book():
    return dict(symbol="005930.KS",exchange="KRX",observed_at=N,reference_time=T,
        **{x:True for x in ("symbol_verified","exchange_verified","session_verified","quantity_shares_verified","price_krw_verified","source_verified")},
        bids=[dict(price=99,shares=4),dict(price=98,shares=6)],asks=[dict(price=100,shares=3),dict(price=101,shares=5)])
def run(b,**kw):
    return simulate(**dict(dict(symbol="005930.KS",side="buy",quantity=10,limit=None,created_at=T,now=N,book=b),**kw))
def test_unverified_kiwoom_depth_is_not_a_fill():
    assert run(dict(state="DEPTH_SNAPSHOT_RESEARCH_ONLY",response_symbol_verified=False))["state"]=="UNVERIFIED_BOOK"
def test_market_partial_consumption_and_cost():
    r=run(book());assert r["state"]=="SNAPSHOT_PARTIAL" and r["filled"]==8 and r["unfilled"]==2
    assert r["notional"]==805 and r["fee"]==3 and not r["actual_fill_verified"] and not r["orders_enabled"]
def test_limit_and_sell_depth():
    r=run(book(),limit=100);assert r["filled"]==3 and r["notional"]==300
    r=run(book(),side="sell",limit=99);assert r["filled"]==4 and r["notional"]==396
    assert run(book(),limit=99)["state"]=="SNAPSHOT_NO_FILL"
def test_stale_future_and_preorder_snapshot_rejected():
    assert run(book(),now="2026-12-10T09:10:03+09:00")["state"]=="STALE_OR_PREORDER_BOOK"
    assert run(book(),created_at=N)["state"]=="STALE_OR_PREORDER_BOOK"
    assert run(book(),now=T)["state"]=="STALE_OR_PREORDER_BOOK"
def test_invalid_crossed_and_duplicate_depth_rejected():
    b=book();b["bids"][0]["price"]=100;assert run(b)["state"]=="INVALID_BOOK"
    b=book();b["asks"][1]["price"]=100;assert run(b)["state"]=="INVALID_BOOK"
    b=book();b["asks"][0]["shares"]=True;assert run(b)["state"]=="INVALID_BOOK"
