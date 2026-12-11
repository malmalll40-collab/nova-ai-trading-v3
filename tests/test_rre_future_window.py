import json
import pandas as pd
import numpy as np
import pytest
import nova_rre_future_window as m
def future(n):
    return [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-12-14",periods=n)]
def test_fixed_window_and_followup():
    d=future(80);s,w=m.scope(["20261211"]+d)
    assert s==d[:60] and w==d[:65]
def test_no_interim_performance_even_with_60_signal_days(monkeypatch):
    monkeypatch.setattr(m.v2,"compare",lambda *a,**k:pytest.fail("must not replay immature window"))
    q=m.evaluate({}, {}, future(64))
    assert q["state"]=="WINDOW_NOT_MATURE" and q["results"] is None
    assert q["signal_sessions_available"]==60 and q["total_future_sessions_available"]==64
def test_empty_window_safe():
    q=m.evaluate({}, {}, ["20261209"])
    assert q["results"] is None and q["total_future_sessions_available"]==0
    assert q["signal_authorized"] is False and q["independent_holdout_verified"] is False
def test_scope_rejects_duplicate_dates():
    with pytest.raises(Exception):m.scope(["20261214","20261214"])
def test_bounded_replay_does_not_use_later_dates(monkeypatch):
    d=future(80);f={"KOSPI":pd.DataFrame(dict(day=d))}
    ix={"KOSPI":dict.fromkeys(d,100.)}
    def compare(frames,idx,days,**kwargs):
        assert days==d[:65] and frames["KOSPI"].day.tolist()==d[:65]
        assert list(idx["KOSPI"])==d[:65]
    monkeypatch.setattr(m.v2,"compare",compare)
    q=m.evaluate(f,ix,d)
    assert q["last_signal_day"]==d[59] and q["last_outcome_day"]==d[64]
    assert not any(r["descriptive_gate"] for r in q["results"])
    json.dumps(q,allow_nan=False)
def test_observer_ignores_outside_signal_window():
    a=m.Audit(["20261214"])
    a.observe("KOSPI","x","20261211","down_failed_break","pending",None,None,None,0,None)
    a.observe("KOSPI","x","20261215","down_failed_break","pending",None,None,None,0,None)
    assert not a.rows
def test_unknown_is_not_success_and_numpy_report_serializes():
    a=m.Audit(["20261214"])
    a.observe("KOSPI","x","20261214","down_failed_break","unknown",None,None,None,0,None)
    q=next(r for r in a.report() if r["market"]=="KOSPI" and r["rule"]=="down_failed_break")
    assert q["performance"]["unknown"]==1 and q["first_touch"]["up_first_lower_bound_all_entries_pct"]==0
    assert not q["descriptive_gate"]
    json.dumps(q,allow_nan=False)
