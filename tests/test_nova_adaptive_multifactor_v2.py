import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v2 as v
import nova_adaptive_multifactor_v1 as v1

def test_gate_can_abstain_and_tiebreak():
    q=pd.DataFrame(dict(code=["b","a"],score=[2.,2.],prob=[.6,.6],atr_ratio=[.04,.04]))
    assert v.choose(q,"score","prob").code=="a"
    assert v.choose(q.assign(prob=.5),"score","prob") is None
    assert v.choose(q.assign(atr_ratio=.06),"score","prob") is None
    assert v.choose(q.assign(score=.2),"score","prob") is None

def test_cash_and_unknown_use_same_opportunity_denominator():
    r=v.summarize([None,(2.,1.),(np.nan,np.nan),None])
    assert r["trades"]==2 and r["cash_days"]==2 and r["unknown"]==1
    assert r["penalized_stress_per_opportunity_pct"]==-24.75
    assert v.summarize([None])["penalized_stress_per_opportunity_pct"]==0

def test_cost_conversion_matches_exact_formula():
    entry,exit_=100.,104.
    base=100*(exit_*(1-v1.BASE_COST/10000)/(entry*(1+v1.BASE_COST/10000))-1)
    stress=100*(exit_*(1-v1.STRESS_COST/10000)/(entry*(1+v1.STRESS_COST/10000))-1)
    assert np.isclose(v.stress_prediction(base),stress)

def test_walk_forward_matches_cash_denominator_and_future_label_guard():
    days=pd.bdate_range("2023-11-27",periods=420).strftime("%Y%m%d").tolist()
    rows=[]
    for market in v1.MARKETS:
        for i,day in enumerate(days):
            for j in range(6):
                f={k:((i*7+j*13+n*3)%23-11)/50 for n,k in enumerate(v1.FEATURES)}
                f["atr_ratio"]=.03
                rows.append(dict(f,market=market,day=day,seq=i,code=str(j),regime="S",net=2*f["ret20"]+j*.1,stress=2*f["ret20"]+j*.1-.4))
    q=pd.DataFrame(rows)
    result=v.evaluate(q,days)
    a=result["results"]["ALL/ALL"]
    assert all(x["opportunities"]==360 for x in a.values())
    assert a["cash"]["cash_days"]==360
    assert a["momentum20"]["trades"]==360
    assert result["approval"]=="HOLD" and not result["signal_authorized"]
    start=len(days)-v1.HORIZON-v1.HOLDOUT
    changed=q.copy()
    changed.loc[changed.seq+v1.HORIZON>=start,"net"]=999.
    pd.testing.assert_frame_equal(v1.training(q,start),v1.training(changed,start))
