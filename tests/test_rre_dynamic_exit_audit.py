import json
import pandas as pd
import pytest
from nova_rre_dynamic_exit_audit import simulate_dynamic,DynamicExitAudit
from nova_rre_exit_audit import net

def run(bars,policy,regime="D"):
    return simulate_dynamic(bars,2,policy,regime,99,100)

def test_trailing_stop_uses_completed_close_not_intraday_high():
    bars=[(100,110,97,105,100),(105,106,100,103,100)]+[(103,104,102,103,100)]*3
    assert run(bars,"trail_close2")==(100.,101.,"stop",2)
    bars[0]=(100,120,97,100,100)
    assert run(bars,"trail_close2")==(100.,103.,"close5",5)

def test_uncapped_preserves_rally_and_gap_stop():
    bars=[(100,110,98,109,100)]+[(110,125,108,120,100)]*4
    assert run(bars,"uncapped_stop2")==(100.,120.,"close5",5)
    bars[1]=(93,95,90,92,100)
    assert run(bars,"uncapped_stop2")==(100.,93.,"gap_stop",2)

def test_regime_stop_fixed_at_signal():
    bars=[(100,102,96.5,101,100)]+[(101,103,100,102,100)]*4
    assert run(bars,"regime_uncapped","S")==(100.,97.,"stop",1)
    assert run(bars,"regime_uncapped","D")==(100.,102.,"close5",5)

def test_weakness_is_next_open_and_gap_stop_has_priority():
    bars=[(100,101,97,98,80),(101,103,100,102,100)]+[(102,104,101,103,100)]*3
    assert run(bars,"weak_close_next_open")==(100.,101.,"weak_next_open",2)
    bars[1]=(94,96,93,95,100)
    assert run(bars,"weak_close_next_open")==(100.,94.,"gap_stop",2)
    bars[0]=(100,101,97,98,120);bars[1]=(101,103,100,102,100)
    assert run(bars,"weak_close_next_open")==(100.,103.,"close5",5)

def test_matched_audit_json_and_unresolved_reconciliation():
    g=pd.DataFrame(dict(open=[100.]*22,high=[102.]*22,low=[98.]*22,close=[100.]*22,vol=[100.]*22))
    a=DynamicExitAudit()
    a.observe("KOSPI","A","20260105","side_support_reclaim","resolved",net(100,100,30),-2,g,15,None)
    a.observe("KOSPI","B","20260106","side_support_reclaim","unknown",None,None,None,0,None)
    r=dict(market="KOSPI",period="2026",rule="side_support_reclaim",entries=2,resolved=1,pending=0,unknown=1,split_boundary=0)
    q=json.loads(json.dumps(a.report([r]),allow_nan=False))["results"]
    assert len(q)==5 and all(x["resolved"]==1 and x["unknown"]==1 for x in q)
    assert q[0]["paired_delta_pp"]==0 and q[0]["stress50_mean_pct"]<q[0]["mean_net_pct"]
    with pytest.raises(ValueError):a.report([dict(r,unknown=0)])
