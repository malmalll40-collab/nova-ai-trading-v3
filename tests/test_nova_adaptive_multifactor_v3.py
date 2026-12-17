import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v3 as v
import nova_adaptive_multifactor_v1 as v1

def positive_history():
    return {"pooled_gate":[(i,(2.,1.)) for i in range(200,260)]}

def test_decision_only_matured():
    h=positive_history()
    assert v.decision(h,280)=="pooled_gate"
    h["pooled_gate"].extend([(i,(-100.,-100.)) for i in range(275,300)])
    assert v.decision(h,280)=="pooled_gate"

def test_unknown_or_negative_or_small_abstains():
    assert v.decision({},280)=="cash"
    assert v.decision({"pooled_gate":[(i,(2.,1.)) for i in range(245,260)]},280)=="cash"
    h=positive_history()
    h["pooled_gate"].append((265,(np.nan,np.nan)))
    assert v.decision(h,280)=="cash"
    assert v.decision({"pooled_gate":[(i,(1.,-1.)) for i in range(200,260)]},280)=="cash"

def test_prior_performance_not_fixed_regime_and_tie():
    h=positive_history()
    h["regime_symbol_gate"]=[(i,(3.,2.)) for i in range(200,260)]
    assert v.decision(h,280)=="regime_symbol_gate"
    h["regime_symbol_gate"]=h["pooled_gate"].copy()
    assert v.decision(h,280)=="pooled_gate"

def test_walk_forward_coverage_and_no_authority():
    days=pd.bdate_range("2023-11-27",periods=550).strftime("%Y%m%d").tolist()
    rows=[]
    for market in v1.MARKETS:
        for i,day in enumerate(days):
            for j in range(6):
                f={k:((i*7+j*13+n*3)%23-11)/50 for n,k in enumerate(v1.FEATURES)}
                f["atr_ratio"]=.03
                rows.append(dict(f,market=market,day=day,seq=i,code=str(j),regime="S",
                    net=2*f["ret20"]+j*.1,stress=2*f["ret20"]+j*.1-.4))
    result=v.evaluate(pd.DataFrame(rows),days)
    assert all(x["opportunities"]==360 for x in result["results"]["ALL/ALL"].values())
    assert sum(result["policy_selection_counts"]["ALL/ALL"].values())==360
    assert result["approval"]=="HOLD" and not result["signal_authorized"]
