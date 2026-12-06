import pandas as pd
from research_energy_pro.regime_gate_diagnostic import compare

def test_counterfactual_down_regime_does_not_change_ranking_or_impute_unknown():
    d='20261101'
    features=pd.DataFrame([dict(day=d,market='KOSPI',code=f'{i:06d}',stock_gate=True,market_gate=False,core=False,atr_pct=.03,turnover_log=10-i) for i in range(3)])
    panel=pd.DataFrame([dict(day=d,market='KOSPI',code='000000',net_pct=2.,stress_pct=1.7,mae_pct=-2.),dict(day=d,market='KOSPI',code='000002',net_pct=100.,stress_pct=99.,mae_pct=0.)])
    regime=pd.DataFrame([dict(day=d,market='KOSPI',regime='DOWN'),dict(day=d,market='KOSDAQ',regime='DOWN')])
    q=compare(features,panel,regime)['DOWN']
    a=q['counterfactual_no_market_gate']
    assert q['unchanged_market_gate']['selected']==0
    assert a['selected']==2 and a['known']==1 and a['unknown']==1
    assert a['opportunity_market_days']==2 and a['mean_net_pct']==2.
    assert abs(a['stress_per_slot_pct']-(1.7-100)/4)<1e-10

def test_counterfactual_both_gates_identical_when_market_passes():
    d='20261102'
    f=pd.DataFrame([dict(day=d,market='KOSPI',code='000001',stock_gate=True,market_gate=True,core=True,atr_pct=.03,turnover_log=10.)])
    p=pd.DataFrame([dict(day=d,market='KOSPI',code='000001',net_pct=1.,stress_pct=.7,mae_pct=-1.)])
    r=pd.DataFrame([dict(day=d,market='KOSPI',regime='UP')])
    q=compare(f,p,r)['UP']
    assert q['unchanged_market_gate']==q['counterfactual_no_market_gate']
