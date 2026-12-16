from pathlib import Path
import pytest
import nova_paper_integration_readiness as m
import nova_paper_scorecard_sync as s
from test_paper_integration_readiness import good,ready,ENV

def test_new_readiness_checks_and_flags():
    q=m.run(ENV,evolution=good,depth=ready,registry=ready,risk=ready,exit_=ready)
    assert q["checks"]["risk"]["state"]==q["checks"]["exit"]["state"]=="READ_ONLY_READY"
    assert "RISK_REPORT_AUTOMATION_NOT_ENABLED" in q["blockers"]
    assert "EXIT_REPORT_AUTOMATION_NOT_ENABLED" in q["blockers"]
    assert not q["live_execution_connected"] and not q["auto_apply"]
    q=m.run(ENV,evolution=good,depth=ready,registry=ready,risk=lambda e:dict(ready(),db_write=True),
        exit_=lambda e:dict(ready(),state="CONFIG_MISSING"))
    assert q["checks"]["risk"]["state"]=="CHECK_BLOCKED"
    assert "EXIT_CONNECTION_NOT_VERIFIED" in q["blockers"]

def test_fixed_name_workflow_scope_before_network():
    def blocked():raise AssertionError("network")
    for name,path in (("unknown",s.WORKFLOW),(s.NAME,".github/workflows/nova-paper-exit-research.yml"),
        ("nova-paper-exit-report",".github/workflows/nova-paper-risk-variant-research.yml")):
        with pytest.raises(ValueError):s._fetch(name,None,"fixture",{},workflow=path,session_factory=blocked)
    for name,path in (("nova-paper-exit-report",s.WORKFLOW),("nova-paper-risk-variants",s.WORKFLOW),
        ("nova-paper-exit-report",".github/workflows/nova-paper-exit-research.yml")):
        assert s._fetch(name,None,"fixture",{},workflow=path,session_factory=blocked)["state"]=="SYNC_DISABLED"

def test_evening_reports_default_disabled_and_failure_isolated():
    raw=(Path(__file__).resolve().parents[1]/".github/workflows/nova-evolution-guarded-research.yml").read_text()
    job=raw.split("  additional-paper-reports:",1)[1]
    assert "- cron: '25 21 * * 1-5'\n      timezone: 'Asia/Seoul'" in raw
    assert "github.event.schedule == '25 21 * * 1-5'" in job
    assert "25 12 * * 1-5" not in raw
    assert "vars." not in job.split("    runs-on:",1)[0]
    assert "vars.NOVA_PAPER_VARIANT_RESEARCH_ENABLED || '0'" in job
    assert "vars.NOVA_PAPER_EXIT_AUDIT_ENABLED || '0'" in job
    assert job.count("continue-on-error: true")==3
    assert "steps.risk.outcome == 'success'" in job and "steps.exit.outcome == 'success'" in job
    assert "NOVA_PAPER_EXIT_ENABLED:" not in job and "NOVA_PAPER_RISK_VARIANT_REGISTRY_ENABLED:" not in job
