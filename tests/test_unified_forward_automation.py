from datetime import datetime,timedelta
import json
import pandas as pd
import pytest
import nova_unified_forward_preflight as p
import nova_unified_auto_review as a
import nova_unified_forward_archive as z

NOW=datetime.fromisoformat("2026-12-23T12:15:00+09:00")

def test_preflight_historical_membership_and_time(monkeypatch):
    days=pd.bdate_range(end="2026-12-09",periods=146).strftime("%Y%m%d").tolist()
    raw=pd.DataFrame({"BAS_DD":days})
    idx=pd.DataFrame({"day":days})
    regimes={d:"S" for d in days}
    regimes[days[-2]]="A";regimes[days[-1]]="D"
    monkeypatch.setattr(p.f.orig,"regimes",lambda i,d:{"KOSPI":regimes})
    def rows(r,i,d):
        assert r.BAS_DD.max()==i.day.max()==d[-1]
        return [("core_pps_up" if regimes[d[-1]]=="A" else "relative_turn_down","000001",True)]
    ticks=iter(range(8))
    q=p.evaluate(raw,idx,days,"a"*64,3,select=rows,compare=rows,clock=lambda:next(ticks))
    assert q["state"]=="HISTORICAL_PREFLIGHT_OK" and q["prospective_receipt"] is False
    assert [x["regime"] for x in q["diagnostics"]]==["A","D"]
    assert q["db_write"] is False and q["signal_authorized"] is False
    with pytest.raises(ValueError,match="MEMBERSHIP_PARITY"):
        p.evaluate(raw,idx,days,"a"*64,0,select=rows,compare=lambda *x:[])

def test_preflight_rejects_prospective_date():
    with pytest.raises(ValueError,match="HISTORICAL_ONLY"):
        p.evaluate(None,None,[p.f.FIRST],"a"*64,0)

def test_due_waits_exact_five_sessions(monkeypatch):
    days=["20261214","20261215","20261216","20261217","20261218","20261221","20261222"]
    monkeypatch.setattr(a.c.cr,"EXPECTED",days)
    monkeypatch.setattr(a.c.cr,"analysis_publication",lambda t:(days[:5],[]))
    assert a.due(NOW) is None
    monkeypatch.setattr(a.c.cr,"analysis_publication",lambda t:(days[:6],[]))
    assert a.due(NOW)==("20261214","20261215")
    monkeypatch.setattr(a.c.cr,"analysis_publication",lambda t:(days,[]))
    assert a.due(NOW)==("20261215","20261216")

def test_missing_capture_never_calls_review(monkeypatch,tmp_path):
    monkeypatch.setattr(a.c,"check_head",lambda *args:None)
    monkeypatch.setattr(a,"due",lambda now:("20261214","20261215"))
    monkeypatch.setattr(a,"capture_run",lambda *args:None)
    env=dict(GITHUB_REPOSITORY=a.c.REPO,GITHUB_REF="refs/heads/main",
        GITHUB_RUN_ATTEMPT="1",GITHUB_EVENT_NAME="schedule",
        NOVA_UNIFIED_FORWARD_ENABLED="1",NOVA_UNIFIED_FORWARD_REVIEWED_SHA="a"*40,
        GITHUB_SHA="a"*40,RUNNER_TEMP=str(tmp_path))
    def fail(*args,**kw):raise AssertionError("unexpected review")
    q=a.run(env,clock=lambda:NOW,client=object(),review=fail)
    assert q["state"]=="MISSING_PREOPEN_CAPTURE"
    assert not list(tmp_path.iterdir()) and q["db_write"] is False

def test_auto_archive_only_approved_daily_review(monkeypatch,tmp_path):
    event=tmp_path/"event.json";event.write_text(json.dumps({"workflow_run":{"id":123}}))
    env=dict(GITHUB_REPOSITORY=z.c.REPO,GITHUB_REF="refs/heads/main",GITHUB_RUN_ATTEMPT="1",
        GITHUB_EVENT_NAME="workflow_run",GITHUB_EVENT_PATH=str(event),GITHUB_SHA="a"*40,
        NOVA_UNIFIED_FORWARD_ENABLED="1",NOVA_UNIFIED_ARCHIVE_ENABLED="1",
        NOVA_UNIFIED_FORWARD_REVIEWED_SHA="a"*40,NOVA_UNIFIED_ARCHIVE_WRITER_DSN="test",GH_TOKEN="test")
    monkeypatch.setattr(z.c,"check_head",lambda *args:None)
    monkeypatch.setattr(z,"days_config",lambda:["20261214"])
    run=dict(id=123,path=z.c.WORKFLOW,repository=dict(id=z.c.REPO_ID),
        head_repository=dict(id=z.c.REPO_ID),head_branch="main",run_attempt=1,
        status="completed",conclusion="success",event="schedule",head_sha="a"*40)
    listing=dict(total_count=1,artifacts=[dict(name="unified-preopen-123")])
    class Client:
        def get(self,path):return listing if "/artifacts" in path else run
    monkeypatch.setattr(z.c,"GitHub",lambda token:Client())
    def fail(*args,**kw):raise AssertionError("unexpected DB operation")
    monkeypatch.setattr(z,"store",fail)
    assert z.run(env,"auto")["state"]=="NO_DAILY_REVIEW_TO_ARCHIVE"
    run["head_branch"]="feature"
    with pytest.raises(ValueError,match="REVIEW_RUN"):z.run(env,"auto")
    run["head_branch"]="main";env["NOVA_UNIFIED_ARCHIVE_ENABLED"]="0"
    with pytest.raises(ValueError,match="DISABLED"):z.run(env,"auto")

def test_environment_flags_checked_after_job_admission():
    from pathlib import Path
    import re
    root=Path(__file__).resolve().parents[1]/".github"/"workflows"
    for name,expected in (("nova-unified-forward.yml",4),("nova-unified-forward-archive.yml",1)):
        body=(root/name).read_text()
        assert not any("vars.NOVA_UNIFIED_" in line for line in body.splitlines() if line.startswith("    if:"))
        blocks=re.split(r"(?m)^  [a-z_]+:\n",body.split("jobs:\n",1)[1])
        gates=[x for x in blocks if "id: enabled" in x]
        assert len(gates)==expected
        for block in gates:
            steps=re.split(r"(?m)^      - ",block.split("    steps:\n",1)[1])[1:]
            assert "id: enabled" in steps[0] and "secrets." not in steps[0]
            assert all("if: steps.enabled.outputs.ready == '1'" in step for step in steps[1:])


def test_active_workflows_and_bounded_breadth_recovery():
    from pathlib import Path
    from nova_breadth_forward_runner import recovery_due
    root=Path(__file__).resolve().parents[1]/".github"/"workflows"
    main=(root/"nova-unified-forward.yml").read_text()
    archive=(root/"nova-unified-forward-archive.yml").read_text()
    assert main.count("cron:")==2 and all(main.count(s)==2 for s in ("26 23 * * 0-4","15 3 * * 1-5"))
    assert "workflows: ['NOVA unified forward research']" in archive
    assert "github.event.workflow_run.head_repository.full_name" in archive
    assert "NOVA_UNIFIED_ARCHIVE_ENABLED" in archive
    b=(root/"nova-breadth-forward-observation.yml").read_text()
    assert b.count("cron:")==3
    recovery_line=next(line for line in b.splitlines() if "NOVA_BREADTH_RECOVERY:" in line)
    for spec in ("35 23 * * 0-4","47 23 * * 0-4","20 11 * * 1-5"):
        assert b.count(f"cron: '{spec}'")==1
        assert f"github.event.schedule == '{spec}'" in b.replace(recovery_line, "")
    assert "github.event.schedule == '47 23 * * 0-4'" in recovery_line
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in b
    assert "github.event.workflow_run.event == 'workflow_dispatch'" in b
    assert "github.event.workflow_run.path == '.github/workflows/nova-evolution-guarded-research.yml'" in b
    assert "group: nova-breadth-forward-observation" in b and "cancel-in-progress: false" in b
    assert "secrets." not in b.split("  research:")[0]
    assert b.count("python -m nova_breadth_forward_runner")==1
    assert b.count("needs.clock.outputs.due == 'true'")==2
    assert "start.date() == now.date() and start <= now" in b
    assert "time(8,41) <= start.time() < time(8,43)" in b
    assert "NOVA_BREADTH_RECOVERY:" in b
    for clock, expected in [("08:40:59",False),("08:41:00",True),("08:54:59",True),("08:55:00",False),("20:20:00",False)]:
        assert recovery_due(datetime.fromisoformat("2026-12-15T"+clock+"+09:00")) is expected
    assert recovery_due(datetime.fromisoformat("2026-12-14T23:47:00+00:00"))
