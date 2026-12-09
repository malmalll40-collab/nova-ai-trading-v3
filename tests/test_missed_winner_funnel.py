import pandas as pd
import pytest
from nova_missed_winner_funnel import audit,scan_diagnostic,GATES

def cohort():
    z=pd.DataFrame(dict(market=["KOSPI"]*5,day=["20261201"]*5,code=list("ABCDE"),rank_score=[5,4,3,2,1],clean=[None,True,True,True,False]))
    for k in GATES:z[k]=True
    z.loc[3,"risk"]=False
    return z

def test_funnel_keeps_unknown_selected_and_separates_rank():
    r=audit(cohort(),1)["groups"][0]
    assert (r["clean"],r["captured"],r["missed_rank"],r["missed_gate"],r["selected_unknown"])==(3,0,2,1,1)
    assert r["single_gate_failures"]["risk"]==1
    assert audit(cohort())["groups"][1]["group"]=="KOSPI"

def test_rank_never_depends_on_future_label():
    z=cohort()
    p=audit(z,2)["groups"][0]
    z["clean"]=True
    q=audit(z,2)["groups"][0]
    assert p["selected"]==q["selected"]==2
    assert q["captured"]==2

def test_multiple_gates_and_duplicate_rejected():
    z=cohort();z.loc[3,"trend"]=False
    assert audit(z)["groups"][0]["multiple_gate_failures"]==1
    with pytest.raises(ValueError,match="IDENTITY"):audit(pd.concat([z,z]))

def test_scan_diagnostic_no_fake_latency():
    z=dict(deep_target=60,deep_succeeded=35,deep_failed=5,deep_retry_attempts=3,deep_retry_recovered=2,scan_cache_counts={"HIT":20,"MISS":10,"BYPASS":5})
    q=scan_diagnostic(z)
    assert q["unprocessed"]==20 and q["cache_unclassified"]==5
    assert not q["latency_measured"] and not q["production_changed"]
    z["deep_retry_recovered"]=4
    with pytest.raises(ValueError,match="COUNTER_SCOPE"):scan_diagnostic(z)
