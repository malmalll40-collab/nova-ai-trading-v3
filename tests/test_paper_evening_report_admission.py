from pathlib import Path
import subprocess
import os
import pytest
import nova_paper_scorecard_sync as sync

def admission(file,env):
    src=(Path(__file__).resolve().parents[1]/".github/workflows"/file).read_text()
    line=next(x.strip() for x in src.splitlines() if 'echo "admitted=1"' in x)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"output"
        p=subprocess.run(["bash","-c",line],env=dict(os.environ,**env,GITHUB_OUTPUT=str(out)),check=True)
        return out.exists() and out.read_text()=="admitted=1\n"

def test_risk_schedule_requires_both_flags_and_manual_allowed():
    file="nova-paper-risk-variant-research.yml"
    for a,b in (("0","0"),("1","0"),("0","1"),("true","1")):
        assert not admission(file,dict(MODE="schedule",RISK=a,DEPTH=b))
    assert admission(file,dict(MODE="schedule",RISK="1",DEPTH="1"))
    assert admission(file,dict(MODE="workflow_dispatch",RISK="0",DEPTH="0"))

def test_exit_schedule_requires_audit_flag_manual_preflight_allowed():
    file="nova-paper-exit-research.yml"
    assert not admission(file,dict(EVENT="schedule",AUDIT="0",MODE=""))
    assert admission(file,dict(EVENT="schedule",AUDIT="1",MODE=""))
    assert admission(file,dict(EVENT="workflow_dispatch",AUDIT="0",MODE="preflight"))
    assert not admission(file,dict(EVENT="workflow_dispatch",AUDIT="0",MODE="audit"))

def test_artifact_workflow_scope_exact_and_disabled_never_network():
    assert sync.REPORT_WORKFLOWS["nova-paper-exit-report"]==(".github/workflows/nova-paper-exit-research.yml",)
    with pytest.raises(ValueError,match="WORKFLOW_SCOPE"):
        sync._fetch("nova-paper-exit-report",None,"paper_evolution",{},workflow=sync.WORKFLOW)
    with pytest.raises(ValueError,match="WORKFLOW_SCOPE"):
        sync._fetch(sync.NAME,None,"paper_league",{},workflow=".github/workflows/nova-paper-exit-research.yml")
    assert sync._fetch("nova-paper-exit-report",None,"paper_evolution",{},
        workflow=".github/workflows/nova-paper-exit-research.yml")["state"]=="SYNC_DISABLED"
