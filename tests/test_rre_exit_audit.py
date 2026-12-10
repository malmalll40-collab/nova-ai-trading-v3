import json
import numpy as np
import pandas as pd
import pytest
from nova_rre_exit_audit import simulate,signal_atr,net,ExitAudit

def test_same_bar_ambiguous_stop_first():
    bars=[(100,104,96,101)]+[(101,102,100,101)]*4
    assert simulate(bars,2,(1.5,1.5))==(100.,97.,"both_stop",1)

def test_gap_down_and_conservative_gap_up():
    bars=[(100,101,99,100),(94,96,93,95)]+[(95,96,94,95)]*3
    assert simulate(bars,2,(1.5,2.5))==(100.,94.,"gap_stop",2)
    bars[1]=(110,112,109,111)
    assert simulate(bars,2,(1.5,2.5))==(100.,105.,"gap_target",2)

def test_signal_atr_has_no_future_inputs():
    g=pd.DataFrame(dict(open=[100.]*21,high=[102.]*21,low=[98.]*21,close=[100.]*21))
    a=signal_atr(g,15);g.loc[16:,"high"]=1000
    assert a==4 and signal_atr(g,15)==a

def test_paired_reconciliation_cost_and_strict_json():
    g=pd.DataFrame(dict(open=[100.]*22,high=[102.]*22,low=[98.]*22,close=[100.]*22))
    g.loc[20,"close"]=101.
    a=ExitAudit()
    a.observe("KOSPI","A","20260105","side_support_reclaim","resolved",net(100,101,30),-2,g,15,None)
    a.observe("KOSPI","B","20260106","side_support_reclaim","unknown",None,None,g,16,None)
    r=dict(market="KOSPI",period="2026",rule="side_support_reclaim",entries=2,resolved=1,pending=0,unknown=1,split_boundary=0)
    q=json.loads(json.dumps(a.report([r]),allow_nan=False))["results"]
    assert len(q)==4 and all(x["resolved"]==1 and x["unknown"]==1 for x in q)
    assert q[0]["paired_delta_pp"]==0 and q[0]["stress50_mean_pct"]<q[0]["mean_net_pct"]
    with pytest.raises(ValueError):a.report([dict(r,unknown=0)])

def test_no_resolved_entries_are_not_zero_returns():
    a=ExitAudit()
    a.observe("KOSDAQ","A","20260105","side_retest","pending",None,None,None,0,None)
    r=dict(market="KOSDAQ",period="2026",rule="side_retest",entries=1,resolved=0,pending=1,unknown=0,split_boundary=0)
    q=a.report([r])["results"]
    assert all(x["mean_net_pct"] is None and x["stress50_mean_pct"] is None for x in q)
