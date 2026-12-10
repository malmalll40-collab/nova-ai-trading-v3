import numpy as np
import pandas as pd
import nova_regime_reversal_v4 as m

def fixture():
    days=[d.strftime("%Y%m%d") for d in pd.bdate_range("2026-01-05",periods=100)]
    g=pd.DataFrame(dict(day=days,code="000001",seq=np.arange(100),open=100.,high=101.,low=99.,close=100.,vol=100.,delta=0.,shares=1000.,cap=100000.))
    return g,days,dict(zip(days,np.linspace(120,90,100)))

def test_masks_ignore_future_stock_and_index():
    g,days,idx=fixture()
    before=m.masks(g.iloc[:90],{d:idx[d] for d in days[:90]})[0]
    g.loc[90:,["open","high","low","close","vol"]]=[300,310,290,300,9999]
    idx.update({d:9999. for d in days[90:]})
    pd.testing.assert_frame_equal(before,m.masks(g,idx)[0].iloc[:90])
def test_controls_identical_and_regime_partition():
    from nova_regime_reversal_v3 import masks
    g,days,idx=fixture()
    g.loc[97,["open","high","low","close","vol"]]=[99,103,97,102,200]
    q,state,safe=m.masks(g,idx);b,_,_=masks(g,idx)
    for k in ("down_reclaim_control","down_failed_break","side_release_control","side_retest"):
        pd.testing.assert_series_equal(q[k],b[k])
    for k in m.RULES:assert not q.loc[~safe|state.ne(m.TARGETS[k]),k].any()
def test_range_release_requires_prior_contraction():
    g,days,idx=fixture();idx={d:100. for d in days}
    g.loc[90:94,["high","low"]]=[100.5,99.5]
    g.loc[95,["open","high","low","close","vol"]]=[100,103,99.8,102.8,150]
    q,_,_=m.masks(g,idx)
    assert q.side_range_release.iloc[95]
    g.loc[90:94,["high","low"]]=[102,98]
    assert not m.masks(g,idx)[0].side_range_release.iloc[95]
def test_no_flat_volume_pressure():
    g,_,idx=fixture()
    g.loc[95,["open","high","low","close","vol"]]=[100,103,99.8,102.8,150]
    assert not m.masks(g,idx)[0].down_pressure_reclaim.any()
def test_day_balance_and_common_control_not_trade_weighted():
    rows=[("20260105","resolved",10,9,-1)]*9+[("20260106","resolved",-4,-5,-6),("20260107","unknown",None,None,None)]
    control=[("20260105","resolved",2,1,-1),("20260106","resolved",1,0,-1),("20260108","resolved",50,49,-1)]
    q=m.describe(rows,control)
    assert q["resolved"]==10 and q["unknown"]==1 and q["signal_days"]==2
    assert q["equal_day_stress_mean_pct"]==2 and q["same_day_control_delta_pp"]==1.5
    assert q["largest_day_share_pct"]==90 and q["common_control_days"]==2
    assert q["unknown_minus100_sensitivity_pct"]<0
def test_empty_and_unresolved_not_zero_returns():
    q=m.describe([("20260105","pending",None,None,None)],[])
    assert q["mean_net_pct"] is None and q["equal_day_stress_mean_pct"] is None and q["same_day_control_delta_pp"] is None
    assert q["resolved"]==0 and q["pending"]==1
def test_annual_gate_no_promotion_on_empty():
    a=m.Audit()
    q=a.report([])
    assert len(q["annual_gates"])==8 and not any(x["all_years_descriptive_gate"] for x in q["annual_gates"])
    assert q["signal_authorized"] is False and q["independent_holdout"] is False
