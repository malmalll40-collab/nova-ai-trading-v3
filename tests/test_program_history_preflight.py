from datetime import date
import pytest
from nova_program_history_cloud import SYMBOLS,windows
from nova_program_history_preflight import check
def panel():
    days=windows()
    rows=[(s,date.fromisoformat(w[0]),date.fromisoformat(w[-1]),0,"PENDING") for s in SYMBOLS for w in days]
    return rows,days
def test_actual_calendar():
    days=windows()
    assert len(days)==12 and all(len(w)==20 for w in days)
    flattened={d for w in days for d in w}
    assert len(flattened)==240 and not {"20260603","20260717"} & flattened
def test_disabled_readonly():
    rows,days=panel()
    r=check(rows,days,{})
    assert r["pending"]==120 and r["provider_calls"]==0 and not r["configuration_ready"]
def test_queue_mismatch():
    rows,days=panel()
    with pytest.raises(ValueError,match="QUEUE_INCOMPLETE"):check(rows[:-1],days,{})
    with pytest.raises(ValueError,match="QUEUE_IDENTITY"):check(rows+[rows[0]],days,{})
def test_conflict_never_ready():
    rows,days=panel()
    rows[0]=(*rows[0][:3],2,"REVIEW_REQUIRED")
    env={k:"1" for k in ("NOVA_PROGRAM_CLOUD_ENABLED","NOVA_PROGRAM_PRIVATE_SUMMARY_GRANT","NOVA_PROGRAM_EGRESS_AUTHORIZED","KIWOOM_APP_KEY","KIWOOM_APP_SECRET")}
    r=check(rows,days,env)
    assert r["review_required"]==1 and not r["configuration_ready"]
def test_config_ready_not_connection_verified():
    rows,days=panel()
    rows[0]=(*rows[0][:3],1,"SUMMARY_RECORDED")
    env={k:"1" for k in ("NOVA_PROGRAM_CLOUD_ENABLED","NOVA_PROGRAM_PRIVATE_SUMMARY_GRANT","NOVA_PROGRAM_EGRESS_AUTHORIZED","KIWOOM_APP_KEY","KIWOOM_APP_SECRET")}
    r=check(rows,days,env)
    assert r["configuration_ready"] and r["summary_recorded"]==1 and not r["actual_provider_connection_verified"]
