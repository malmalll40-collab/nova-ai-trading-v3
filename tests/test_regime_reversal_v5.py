import numpy as np
import pandas as pd
import pytest
import nova_regime_reversal_v5 as m

def days(n=20):return [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-01-05",periods=n)]
def test_breadth_lag_and_disjoint_comparison():
    d=days();n=[400]*len(d);u=[140]*len(d);u[10]=200
    q=m.breadth_from_counts(d,u,n)
    assert not q.down_gate.iloc[10] and q.down_gate.iloc[11]
    assert q.prior_share.iloc[11]==.5 and q.prior5_mean.iloc[11]==.35
def test_missing_or_low_coverage_blocks_without_fill():
    d=days();n=[400]*len(d);u=[240]*len(d);n[10]=299;u[10]=180
    q=m.breadth_from_counts(d,u,n)
    assert not q.available.iloc[11] and not q.side_gate.iloc[11]
    assert not q.available.iloc[16] and q.available.iloc[17]
def test_future_changes_cannot_change_prior_gate():
    d=days();u=[240]*len(d);n=[400]*len(d)
    a=m.breadth_from_counts(d[:12],u[:12],n[:12])
    u[12:]=[0]*8
    b=m.breadth_from_counts(d,u,n)
    pd.testing.assert_frame_equal(a,b.iloc[:12])
def test_flat_in_denominator_and_continuity(monkeypatch):
    d=days(4)
    g=pd.DataFrame(dict(seq=[0,1,2],close=[10.,11.,11.]))
    h=pd.DataFrame(dict(seq=[2,3],close=[8.,7.]))
    monkeypatch.setattr(m,"segments",lambda *_:[g,h])
    q=m.panel_breadth(pd.DataFrame(dict(code=["a","b"])),d)
    assert q.valid_pairs.tolist()==[0,1,1,1] and q.up_share.isna().all()
def test_filter_only_removes_parent_signals(monkeypatch):
    d=days();g=pd.DataFrame(dict(day=d))
    old=pd.DataFrame(True,index=g.index,columns=["down_reclaim_control","side_release_control","down_failed_break","side_retest","side_support_reclaim"])
    state=pd.Series("D",index=g.index);safe=pd.Series(True,index=g.index)
    monkeypatch.setattr(m.v3,"masks",lambda *_:(old,state,safe))
    monkeypatch.setattr(m.v4,"masks",lambda *_:(pd.DataFrame({"down_relative_turn":True},index=g.index),state,safe))
    q,_,_=m.masks(g,{},m.breadth_from_counts(d,[0]*len(d),[400]*len(d)))
    for rule,parent in m.FILTERS.items():assert q[parent].all() and not q[rule].any()
def test_invalid_counts_rejected():
    d=days(2)
    with pytest.raises(Exception):m.breadth_from_counts(d,[0,401],[400,400])
def test_no_annual_data_never_promotes():
    q=m.Audit().report([])
    assert len(q["annual_gates"])==8 and not any(x["all_years_descriptive_gate"] for x in q["annual_gates"])
    assert q["signal_authorized"] is False and q["independent_holdout"] is False
