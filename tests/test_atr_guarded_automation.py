from datetime import date,datetime
import pytest
import nova_atr_guarded_automation as m
from krx_publication import KST

ENV=dict(NOVA_ATR_AUTOMATION_ENABLED="1",NOVA_ATR_FORWARD_ENABLED="1",NOVA_ATR_DOWN_FORWARD_ENABLED="1")

def test_disabled_never_runs(monkeypatch):
    monkeypatch.setattr(m.parent,"run",lambda *a,**k:pytest.fail("unexpected call"))
    assert m.run("observe",env={})["state"]=="DISABLED"
    assert m.run("observe",env=dict(ENV,NOVA_ATR_DOWN_FORWARD_ENABLED="0"))["state"]=="LANES_DISABLED"

def test_calendar_and_clock_gate(monkeypatch):
    from types import SimpleNamespace
    day=date(2026,12,14)
    def sessions(start,end):
        assert (end-start).days==7
        return (day,)
    monkeypatch.setattr(m,"reviewed_sessions",sessions)
    monkeypatch.setattr(m,"get_krx_calendar",lambda *a:SimpleNamespace(session_open=lambda *a:SimpleNamespace(to_pydatetime=lambda:datetime(2026,12,14,9,tzinfo=KST))))
    assert m.schedule_gate("observe",datetime(2026,12,14,8,39,tzinfo=KST))=="OUTSIDE_OBSERVATION_WINDOW"
    assert m.schedule_gate("observe",datetime(2026,12,14,8,45,tzinfo=KST)) is None
    assert m.schedule_gate("observe",datetime(2026,12,14,9,tzinfo=KST))=="OUTSIDE_OBSERVATION_WINDOW"
    assert m.schedule_gate("outcomes",datetime(2026,12,14,20,29,tzinfo=KST))=="OUTSIDE_AUDIT_WINDOW"
    assert m.schedule_gate("observe",datetime(2026,12,13,8,45,tzinfo=KST))=="NON_SESSION"

def test_missing_archive_blocks_both_lanes(monkeypatch):
    monkeypatch.setattr(m,"schedule_gate",lambda *a:None)
    def runner(mode,**kw):
        assert mode=="preflight"
        return dict(source=dict(source_metadata_ready=False,first_anchor_reached=False))
    monkeypatch.setattr(m.parent,"run",runner)
    monkeypatch.setattr(m.down,"run",runner)
    assert m.run("observe",env=ENV)["state"]=="SOURCE_NOT_READY"

def test_verified_cache_and_explicit_apply(monkeypatch):
    monkeypatch.setattr(m,"schedule_gate",lambda *a:None)
    calls=[]
    def runner(lane,mode,**kw):
        calls.append((lane,mode,kw))
        if mode=="preflight":return dict(source=dict(source_metadata_ready=True,first_anchor_reached=True))
        if mode=="prewarm":return dict(state="VERIFIED_CACHE_CREATED",observed_sessions=729,panel_sizes={"KOSPI":400,"KOSDAQ":400})
        assert mode=="observe" and kw["apply"] is True
        return dict(state="READBACK_OK")
    monkeypatch.setattr(m.parent,"run",lambda mode,**kw:runner("parent",mode,**kw))
    monkeypatch.setattr(m.down,"run",lambda mode,**kw:runner("down",mode,**kw))
    assert m.run("observe",env=ENV)["state"]=="BOTH_LANES_READBACK"
    assert [x[:2] for x in calls]==[("parent","preflight"),("down","preflight"),("parent","prewarm"),("parent","observe"),("down","observe")]
    assert calls[-1][2]["cache_dir"]==calls[-2][2]["cache_dir"]

def test_audit_is_read_only_and_omits_rows(monkeypatch):
    monkeypatch.setattr(m,"schedule_gate",lambda *a:None)
    def runner(mode,**kw):
        if mode=="preflight":return dict(source=dict(source_metadata_ready=True,first_anchor_reached=True))
        assert mode=="outcomes" and "apply" not in kw
        return dict(state="AUDIT",rows=[{"code":"X"}])
    monkeypatch.setattr(m.parent,"run",runner)
    monkeypatch.setattr(m.down,"run",runner)
    q=m.run("outcomes",env=ENV)
    assert q["state"]=="OUTCOME_AUDIT" and all("rows" not in r for r in q["reports"])


def test_archive_handoff_disabled_never_connects():
    assert m.archive_handoff(env=ENV,connect=lambda *a,**k:pytest.fail("unexpected connection"))["state"]=="ARCHIVE_HANDOFF_DISABLED"

def test_archive_handoff_after_close_never_connects(monkeypatch):
    monkeypatch.setattr(m,"schedule_gate",lambda *a:"OUTSIDE_OBSERVATION_WINDOW")
    assert m.archive_handoff(env=dict(ENV,NOVA_ATR_ARCHIVE_TRIGGER_ENABLED="1"),connect=lambda *a,**k:pytest.fail("unexpected connection"))["state"]=="OUTSIDE_OBSERVATION_WINDOW"

@pytest.mark.parametrize("exists,expected",[(True,"EXISTING_LANE_HOLD"),(False,"CALLED_OBSERVE")])
def test_archive_handoff_checks_both_lanes_read_only(monkeypatch,exists,expected):
    from datetime import datetime
    now=datetime(2026,12,11,8,45,tzinfo=KST)
    monkeypatch.setattr(m,"schedule_gate",lambda *a:None)
    calls=[]
    class DB:
        def __enter__(self):return self
        def __exit__(self,*a):return False
        def execute(self,sql,args=None):
            calls.append(sql)
            if "current_database()" in sql:self.row=("nova_research","nova_atr_writer")
            elif "clock_timestamp()" in sql:self.row=(now,)
            elif "WHERE entry_day" in sql:self.row=(1,) if exists and "nova_atr_down" in sql else None
            else:self.row=None
            return self
        def fetchone(self):return self.row
    monkeypatch.setattr(m,"run",lambda mode,**kw:dict(state="CALLED_OBSERVE") if mode=="observe" else pytest.fail("wrong mode"))
    q=m.archive_handoff(env=dict(ENV,NOVA_ATR_ARCHIVE_TRIGGER_ENABLED="1",NOVA_ATR_WRITER_DSN="fixture"),connect=lambda *a,**k:DB(),now=now)
    assert q["state"]==expected
    assert calls[0]=="SET TRANSACTION READ ONLY" and sum("WHERE entry_day" in s for s in calls)==2

def test_scheduled_observe_requires_existing_activation_but_not_archive_flag(monkeypatch):
    monkeypatch.setattr(m,"schedule_gate",lambda *a:"OUTSIDE_OBSERVATION_WINDOW")
    no_db=lambda *a,**k:pytest.fail("unexpected database connection")
    assert m.observe_once(env={},connect=no_db)["state"]=="LANES_DISABLED"
    assert m.observe_once(env=ENV,connect=no_db)["state"]=="OUTSIDE_OBSERVATION_WINDOW"
