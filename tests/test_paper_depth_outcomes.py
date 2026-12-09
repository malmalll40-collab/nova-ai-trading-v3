from datetime import date,datetime,timedelta
import pytest
import nova_paper_depth_outcomes as m

DS=[date(2026,12,d) for d in (10,11,14,15,16,17,18,21,22,23,24)]
NOW=datetime.fromisoformat("2026-12-24T21:25:00+09:00")
def parent(d):
    op=datetime.fromisoformat(d.isoformat()+"T09:00:00+09:00")
    return (d,op-timedelta(minutes=15),op,"a"*64,b"parent",op-timedelta(minutes=14))
def entry(p):
    d,_,op,h,_,_=p
    return (d,op,op+timedelta(seconds=1),h,"b"*64,b"receipt",op+timedelta(seconds=2))
def settled():
    arm=dict(filled=1,unfilled=1,pnl_krw=10000,fees=600,daily_mark_mdd_pct=-2.,
             positions=[dict(pnl_krw=10000,entry_fee=300,exit_fee=300)],
             equity_curve=[dict(equity=m.CAPITAL+10000)])
    return dict(state="SETTLED_RESEARCH_ONLY",orders_enabled=False,db_write=False,arms={a:dict(arm) for a in m.ARMS})

def test_depth_audit_empty_no_fake_performance():
    z=m.evaluate([],[],{},[],NOW,[],{})
    assert z["state"]=="NO_DEPTH_ENTRIES" and z["entry_records"]==0
    assert all(a["mean_round_return_pct"] is None and a["win_pct"] is None for a in z["arms"].values())
    assert z["orders_enabled"] is False and z["db_write"] is False

def test_depth_audit_missing_round_not_zero_return(monkeypatch):
    monkeypatch.setattr(m,"read_parent",lambda *a:{})
    p=parent(DS[1])
    z=m.evaluate([], [p],{},DS,NOW,[],{})
    assert z["state"]=="INCOMPLETE_DEPTH_RESEARCH" and z["missing_entry_rounds"]==1
    assert all(a["mean_round_return_pct"] is None for a in z["arms"].values())

def test_depth_audit_partial_coverage_and_fixed_capital(monkeypatch):
    monkeypatch.setattr(m,"read_parent",lambda *a:{})
    p,q=parent(DS[1]),parent(DS[6])
    seen=[]
    def audit(row,parents,*a):
        seen.append(len(parents));return settled()
    monkeypatch.setattr(m.store,"audit",audit)
    z=m.evaluate([entry(p),entry(q)],[p,q],{},DS,NOW,[],{})
    assert seen==[1,2] and z["settled_rounds"]==2
    assert z["capital_basis"]=="RESET_EACH_ROUND_NOT_COMPOUNDED"
    assert all(a["pnl_krw"]==20000 and a["mean_round_return_pct"]==.1 and a["win_pct"]==100 and a["worst_round_daily_mdd_pct"]==-2 for a in z["arms"].values())
    assert z["comparison_order"]==[] and z["independent_performance_verified"] is False

def test_depth_audit_pending_and_blocked_distinct(monkeypatch):
    monkeypatch.setattr(m,"read_parent",lambda *a:{})
    p,q=parent(DS[1]),parent(DS[6])
    monkeypatch.setattr(m.store,"audit",lambda row,*a:dict(state="PENDING_MATURITY" if row[0]==p[0] else "REPLAY_BLOCKED",orders_enabled=False,db_write=False))
    z=m.evaluate([entry(p),entry(q)],[p,q],{},DS,NOW,[],{})
    assert z["pending_rounds"]==1 and z["blocked_rounds"]==1 and z["settled_rounds"]==0

def test_depth_audit_reject_duplicate_or_orphan():
    p=parent(DS[1])
    with pytest.raises(ValueError,match="ROUND_IDENTITY"):
        m.evaluate([entry(p)],[],{},DS,NOW,[],{})
    with pytest.raises(ValueError,match="ROUND_IDENTITY"):
        m.evaluate([entry(p),entry(p)],[p],{},DS,NOW,[],{})

def test_depth_audit_disabled_no_connection(monkeypatch):
    monkeypatch.setattr(m,"run",lambda *a:pytest.fail("unexpected connection"))
    assert m.guarded({})["state"]=="AUDIT_DISABLED"
    with pytest.raises(ValueError,match="CONFIG_MISSING"):
        m.guarded({m.AUDIT_FLAG:"1"})
