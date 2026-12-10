import json
import pandas as pd
import pytest
from nova_rre_prior_context_audit import prior_context,bucket,PriorContextAudit,BINS
from nova_rre_exit_audit import net

def frame():
    return pd.DataFrame(dict(open=[100.]*35,high=[102.]*35,low=[98.]*35,close=[100.]*35,vol=[100.]*35))

def test_prior_context_ignores_signal_day_and_future():
    g=frame();before=prior_context(g,25)
    g.loc[25:,"close"]=10000;g.loc[25:,"vol"]=0
    assert prior_context(g,25)==before
    assert set(before.values())=={"middle"}

def test_disjoint_volume_and_range_comparison():
    g=frame();g.loc[20:24,"vol"]=150
    g.loc[20:24,"high"]=101;g.loc[20:24,"low"]=99
    q=prior_context(g,25)
    assert q["volume_ratio5"]=="high" and q["range_ratio5"]=="low"

def test_missing_denominators_explicit():
    g=frame();g["vol"]=0;g["high"]=g["low"]=g["close"]
    q=prior_context(g,25)
    assert q["signed_volume10"]==q["volume_ratio5"]==q["range_ratio5"]==q["close_location5"]=="unavailable"
    assert q["prior_return5"]=="middle"

def test_fixed_bucket_boundaries():
    assert bucket(-.2,BINS["signed_volume10"])=="middle"
    assert bucket(.2,BINS["signed_volume10"])=="high"
    assert bucket(float("nan"),BINS["signed_volume10"])=="unavailable"

def test_partition_reconciles_and_serializes_all_statuses():
    g=frame();g.loc[30,"close"]=104;g.loc[30,"high"]=104
    a=PriorContextAudit()
    a.observe("KOSPI","A","20260105","side_support_reclaim","resolved",net(100,104,30),-2,g,25,None)
    a.observe("KOSPI","B","20260106","side_support_reclaim","unknown",None,None,g,25,None)
    r=dict(market="KOSPI",period="2026",rule="side_support_reclaim",entries=2,resolved=1,pending=0,unknown=1,split_boundary=0)
    q=json.loads(json.dumps(a.report([r]),allow_nan=False))["results"]
    assert len(q)==5 and all(sum(x["entries"] for x in f["groups"])==2 for f in q)
    assert all(sum(x["clean_count"] for x in f["groups"])==1 for f in q)
    with pytest.raises(ValueError):a.report([dict(r,unknown=0)])
