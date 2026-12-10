import pytest
import nova_paper_evolution_sync as e
import nova_paper_report_validation as m
from nova_paper_live_exit_store import result
from nova_paper_risk_variant_research import base
from test_paper_evolution_sync import archive

def exit_fixture():
    arms={a:dict(positions=1,closed=1,partial_or_pending=0,without_exit_record=0,
        closed_pnl_krw=1000,events=1) for a in m.journal.f.POLICY["arms"]}
    return result("EXIT_RESEARCH_REPORT_ONLY",db_write=False,entry_rounds=1,events=3,arms=arms,
        accounting_scope="CLOSED_POSITIONS_ONLY_NOT_PORTFOLIO_RETURN")
def test_exit_report_compact_and_accounting():
    q=exit_fixture();q["raw"]="not returned"
    z=e.decode(archive(q,"exit"),"exit")
    assert z["events"]==3 and "raw" not in z and not z["actual_fill_verified"]
    q["events"]=2
    with pytest.raises(ValueError):e.decode(archive(q,"exit"),"exit")
def test_exit_report_rejects_unverified_scope():
    for k in ("orders_enabled","db_write","continuous_monitoring_verified","actual_fill_verified"):
        q=exit_fixture();q[k]=True
        with pytest.raises(ValueError):e.decode(archive(q,"exit"),"exit")
def test_risk_empty_and_false_adoption():
    q=base("VARIANT_COLLECTING",settled_rounds=0,proposals=[],rounds=[])
    z=e.decode(archive(q,"risk"),"risk")
    assert z["settled_rounds"]==0 and z["proposal_variants"]==[] and "rounds" not in z
    q["auto_apply"]=True
    with pytest.raises(ValueError):e.decode(archive(q,"risk"),"risk")
def test_risk_counts_and_proposal_scope():
    q=base("VARIANT_COLLECTING",settled_rounds=1,proposals=[],rounds=[])
    q["metrics"]={name:dict(fills=1,baseline_fills=1,excluded=0,fees_krw=300,
        mean_difference_pp=.1,mean_return_pct=.2,worst_daily_mark_mdd_pct=-1,baseline_worst_mdd_pct=-1)
        for name in m.risk.VARIANTS}
    assert e.decode(archive(q,"risk"),"risk")["settled_rounds"]==1
    q["metrics"]["half_slot"]["fills"]=6
    with pytest.raises(ValueError):e.decode(archive(q,"risk"),"risk")
