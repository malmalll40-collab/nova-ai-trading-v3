from datetime import date,datetime,time
from zoneinfo import ZoneInfo
import pytest
import nova_evolution_connection_preflight as p
import nova_evolution_guarded_automation as a
KST=ZoneInfo("Asia/Seoul")
ENV={"NOVA_EVOLUTION_FORWARD_ENABLED":"1","NOVA_ATR_SOURCE_READ_DSN":"fixture","NOVA_EVOLUTION_WRITER_DSN":"fixture"}
def test_archive_scope_and_anchor(monkeypatch):
    ds=[date(2026,11,25),date(2026,11,26),date(2026,12,10),date(2026,12,11)]
    now=datetime.combine(ds[-1],time(8,40),KST)
    monkeypatch.setattr(p,"latest_published",lambda n,s:ds[-2])
    class Calendar:
        def session_open(self,d):return datetime.combine(ds[-1],time(9),KST)
    monkeypatch.setattr(p,"get_krx_calendar",lambda d:Calendar())
    # Match pandas calendar interface.
    import pandas as pd
    Calendar.session_open=lambda self,d:pd.Timestamp(datetime.combine(ds[-1],time(9),KST))
    rows=[]
    for d in ds[1:-1]:
        day=d.strftime("%Y%m%d")
        rows.append((day,"a"*64,2,dict(day=day,source="KRX_OFFICIAL",complete=True,market_counts={"KOSPI":1,"KOSDAQ":1}),now))
    q=p.scope(now,ds,rows)
    assert q["source_metadata_ready"] and q["observation_window_ready"]
    assert not p.scope(now,ds,rows[:-1])["source_metadata_ready"]
    assert not p.scope(now,ds,[(*rows[0][:1],"bad",*rows[0][2:]),rows[1]])["source_metadata_ready"]
def test_disabled_and_early_no_connections(monkeypatch):
    def forbidden(*a,**k):raise AssertionError("network")
    monkeypatch.setattr(a,"preflight",forbidden)
    assert a.run("observe",env={})["state"]=="DISABLED"
    now=datetime(2026,12,11,8,30,tzinfo=KST)
    assert a.run("observe",env=ENV,now=now)["state"]=="OUTSIDE_OBSERVATION_WINDOW"
    assert a.run("outcomes",env=ENV,now=now)["state"]=="OUTSIDE_AUDIT_WINDOW"
def test_preflight_without_enable_and_missing_source(monkeypatch):
    q=dict(source=dict(source_metadata_ready=False,observation_window_ready=True),writer_capacity_ready=True,writer_batch_count=0)
    monkeypatch.setattr(a,"preflight",lambda *v:q)
    def forbidden(*a,**k):raise AssertionError("warm")
    monkeypatch.setattr(a,"prewarm",forbidden)
    env=dict(ENV,NOVA_EVOLUTION_FORWARD_ENABLED="0")
    assert a.run("preflight",env=env)==q
    now=datetime(2026,12,11,8,40,tzinfo=KST)
    assert a.run("observe",env=ENV,now=now)["state"]=="SOURCE_NOT_READY"
def test_non_anchor_capacity_and_empty_outcomes(monkeypatch):
    q=dict(source=dict(source_metadata_ready=True,observation_window_ready=False),writer_capacity_ready=False,writer_batch_count=0)
    monkeypatch.setattr(a,"preflight",lambda *v:q)
    now=datetime(2026,12,11,8,40,tzinfo=KST)
    assert a.run("observe",env=ENV,now=now)["state"]=="NOT_OBSERVATION_WINDOW"
    q["source"]["observation_window_ready"]=True
    assert a.run("observe",env=ENV,now=now)["state"]=="CAPACITY_BLOCKED"
    assert a.run("outcomes",env=ENV,now=now.replace(hour=21))["state"]=="NO_OBSERVATION_BATCHES"
def test_verified_cache_only_and_outcome_read_only(monkeypatch):
    q=dict(source=dict(source_metadata_ready=True,observation_window_ready=True),writer_capacity_ready=True,writer_batch_count=1)
    monkeypatch.setattr(a,"preflight",lambda *v:q)
    monkeypatch.setattr(a,"prewarm",lambda *v:dict(state="VERIFIED_CACHE_CREATED",observed_sessions=729,panel_sizes={"KOSPI":400,"KOSDAQ":400}))
    calls=[]
    def run(path,**kw):
        assert path.exists()
        calls.append(kw)
        return dict(state="fixture")
    monkeypatch.setattr(a,"runner",run)
    now=datetime(2026,12,11,8,40,tzinfo=KST)
    assert a.run("observe",env=ENV,now=now)["state"]=="fixture"
    assert a.run("outcomes",env=ENV,now=now.replace(hour=21))["state"]=="fixture"
    assert [(v["mode"],v["apply"]) for v in calls]==[("observe",True),("outcomes",False)]
    monkeypatch.setattr(a,"prewarm",lambda *v:dict(state="INVALID"))
    with pytest.raises(ValueError,match="CACHE_VERIFICATION"):a.run("observe",env=ENV,now=now)

def test_archive_handoff_obeys_same_early_gate(monkeypatch):
    monkeypatch.setattr(a,"preflight",lambda *v:pytest.fail("unexpected connection"))
    now=datetime(2026,12,11,8,34,tzinfo=KST)
    assert a.run("observe_after_archive",env=ENV,now=now)["state"]=="OUTSIDE_OBSERVATION_WINDOW"

@pytest.mark.parametrize("mode",["observe","observe_after_archive"])
def test_existing_day_never_rewarms_or_writes(monkeypatch,mode):
    q=dict(source=dict(source_metadata_ready=True,observation_window_ready=True),writer_capacity_ready=True,writer_entry_day_exists=True,writer_batch_count=1)
    monkeypatch.setattr(a,"preflight",lambda *v:q)
    monkeypatch.setattr(a,"prewarm",lambda *v:pytest.fail("unexpected warm"))
    monkeypatch.setattr(a,"runner",lambda *v,**kw:pytest.fail("unexpected runner"))
    now=datetime(2026,12,11,8,40,tzinfo=KST)
    result=a.run(mode,env=ENV,now=now)
    assert result["state"]=="EXISTING_LANE_HOLD" and result["db_write"] is False

def test_archive_handoff_never_changes_late_mode(monkeypatch):
    q=dict(source=dict(source_metadata_ready=True,observation_window_ready=False),writer_capacity_ready=True,writer_entry_day_exists=False,writer_batch_count=0)
    monkeypatch.setattr(a,"preflight",lambda *v:q)
    monkeypatch.setattr(a,"runner",lambda *v,**kw:pytest.fail("unexpected runner"))
    now=datetime(2026,12,11,20,40,tzinfo=KST)
    assert a.run("observe_after_archive",env=ENV,now=now)["state"]=="NOT_OBSERVATION_WINDOW"
