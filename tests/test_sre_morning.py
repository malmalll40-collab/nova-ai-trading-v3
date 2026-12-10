from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from nova_sre_morning import gate,run,FLAGS
KST=ZoneInfo("Asia/Seoul")
def at(h,m):return datetime(2026,12,11,h,m,tzinfo=KST)
def opening(_):return at(9,0)
def env(lane):return {k:"1" for k in FLAGS[lane]}
def ready(**kw):
    return dict(source_metadata_ready=True,first_anchor_reached=True,writer_capacity_ready=True,writer_entry_day_exists=False,observation_window_ready=True,**kw)
def forbidden(*a):raise AssertionError("not admitted")
def test_morning_windows_and_holidays():
    assert gate("preflight",at(8,30),at(9,0)) is None
    assert gate("preflight",at(8,40),at(9,0))=="OUTSIDE_PREFLIGHT_WINDOW"
    assert gate("fallback",at(8,50),at(9,0)) is None
    assert gate("fallback",at(8,55),at(9,0))=="OUTSIDE_FALLBACK_WINDOW"
    assert gate("fallback",at(9,0),at(9,0))=="OUTSIDE_PREOPEN_WINDOW"
    assert gate("fallback",at(8,50),None)=="NON_SESSION"
def test_readonly_preflight_never_delegates():
    q=run("atr","preflight",env=env("atr"),clock=lambda:at(8,30),opening_for=opening,check=lambda *_:[ready(),ready()],observe=forbidden)
    assert q["state"]=="METADATA_READY_NOT_OBSERVATION" and q["db_write"] is False
def test_flags_and_source_gate():
    q=run("atr","fallback",env={},clock=lambda:at(8,50),opening_for=opening,check=forbidden,observe=forbidden)
    assert q["state"]=="LANE_DISABLED"
    r=ready();r["source_metadata_ready"]=False
    q=run("atr","fallback",env=env("atr"),clock=lambda:at(8,50),opening_for=opening,check=lambda *_:[r,ready()],observe=forbidden)
    assert q["state"]=="SOURCE_OR_CAPACITY_NOT_READY"
def test_evolution_non_anchor_and_existing_hold():
    for key,want,value in (("observation_window_ready","NOT_ELIGIBLE_OBSERVATION_DAY",False),("writer_entry_day_exists","EXISTING_LANE_HOLD",True)):
        r=ready();r[key]=value
        q=run("evolution","fallback",env=env("evolution"),clock=lambda:at(8,50),opening_for=opening,check=lambda *_:[r],observe=forbidden)
        assert q["state"]==want and not q["db_write"]
def test_clock_recheck_after_preflight():
    times=iter([at(8,50),at(8,55)])
    q=run("atr","fallback",env=env("atr"),clock=lambda:next(times),opening_for=opening,check=lambda *_:[ready(),ready()],observe=forbidden)
    assert q["state"]=="OUTSIDE_FALLBACK_WINDOW"
def test_original_runner_existing_lane_hold():
    q=run("atr","fallback",env=env("atr"),clock=lambda:at(8,50),opening_for=opening,check=lambda *_:[ready(),ready()],observe=lambda *_:dict(state="EXISTING_LANE_HOLD"))
    assert q["state"]=="EXISTING_LANE_HOLD" and not q["db_write"]
def test_success_requires_both_atr_receipts():
    result=dict(state="BOTH_LANES_READBACK",parent=dict(state="ATR_EVIDENCE_READBACK_OK"),down=dict(state="DOWN_ATR_EVIDENCE_READBACK_OK"))
    q=run("atr","fallback",env=env("atr"),clock=lambda:at(8,50),opening_for=opening,check=lambda *_:[ready(),ready()],observe=lambda *_:result)
    assert q["state"]=="ATR_FALLBACK_READBACK_OK" and q["db_write"] is True and q["orders_enabled"] is False
    result["down"]={}
    q=run("atr","fallback",env=env("atr"),clock=lambda:at(8,50),opening_for=opening,check=lambda *_:[ready(),ready()],observe=lambda *_:result)
    assert q["state"]=="FALLBACK_RESULT_UNCONFIRMED" and q["db_write"] is None
def test_ambiguous_failure_not_zero_write():
    def fail(*_):raise RuntimeError("secret")
    q=run("atr","fallback",env=env("atr"),clock=lambda:at(8,50),opening_for=opening,check=lambda *_:[ready(),ready()],observe=fail)
    assert q["state"]=="MORNING_REVIEW_BLOCKED" and q["db_write"] is None and "secret" not in str(q)
