from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from nova_sre_night_audit import receipt,receipt_status,decide,name,REPO,PRIMARY,BACKUP

NOW=datetime(2026,12,11,22,20,tzinfo=ZoneInfo("Asia/Seoul"))
BASE=dict(provider_calls=0,orders_enabled=False,signal_authorized=False,db_write=False)
STAMP=dict(mode="outcomes",checked_kst=NOW.isoformat())
def test_empty_receipt_is_not_observation():
    q=receipt("evolution",dict(BASE,state="NO_OBSERVATION_BATCHES",sre=STAMP),NOW)
    assert q["state"]=="AUDIT_EMPTY" and not q["independent_observation_verified"]
def test_only_both_atr_readonly_lanes_qualify():
    report=dict(BASE,state="OUTCOME_AUDIT",sre=STAMP,reports=[dict(BASE,state="ATR_OUTCOME_READ_ONLY"),dict(BASE,state="NO_OBSERVATION_BATCHES")])
    assert receipt("atr",report,NOW)["state"]=="AUDIT_READ_ONLY_COMPLETED"
    report["reports"][1]["state"]="SOURCE_NOT_READY"
    assert receipt("atr",report,NOW) is None
def test_wrong_mode_or_day_or_write_never_receipted():
    r=dict(BASE,state="EVOLUTION_OUTCOME_READ_ONLY",sre=STAMP)
    assert receipt("evolution",dict(r,db_write=True),NOW) is None
    assert receipt("evolution",dict(r,sre=dict(STAMP,mode="observe")),NOW) is None
    assert receipt("evolution",dict(r,sre=dict(STAMP,checked_kst=NOW.replace(day=10).isoformat())),NOW) is None
def page(key,rows):return dict(total_count=len(rows),**{key:rows})
def run(id,status="completed"):
    return dict(id=id,status=status,head_branch="main",head_repository=dict(full_name=REPO),event="schedule")
def fake(primary=(),backup=(),artifacts=()):
    def get(path,query):
        if path.endswith(PRIMARY["atr"]+"/runs"):return page("workflow_runs",list(primary))
        if path.endswith(BACKUP+"/runs"):return page("workflow_runs",list(backup))
        return page("artifacts",list(artifacts))
    return get
def test_outside_window_or_holiday_never_queries():
    no=lambda *a:pytest.fail("API")
    assert decide("atr",NOW.replace(hour=21),99,no,lambda d:True)=="OUTSIDE_BACKUP_WINDOW"
    assert decide("atr",NOW,99,no,lambda d:False)=="OUTSIDE_BACKUP_WINDOW"
def test_active_workflow_blocks():
    assert decide("atr",NOW,99,fake(primary=[run(1,"in_progress")]),lambda d:True)=="ACTIVE_RUN_HOLD"
def test_receipt_prevents_duplicate_and_self_is_ignored():
    g=fake(primary=[run(1)],backup=[run(99,"in_progress")],artifacts=[dict(name=name("atr",NOW.date()),expired=False)])
    assert decide("atr",NOW,99,g,lambda d:True)=="AUDIT_RECEIPT_EXISTS"
def test_no_receipt_allows_only_readonly_fallback():
    assert decide("atr",NOW,99,fake(primary=[run(1)],backup=[run(99,"in_progress")]),lambda d:True)=="NO_RECEIPT_READ_ONLY_FALLBACK"
def test_incomplete_api_page_fails_closed():
    with pytest.raises(ValueError,match="INCOMPLETE_API_PAGE"):
        decide("atr",NOW,99,lambda *a:dict(total_count=101,workflow_runs=[]),lambda d:True)

def test_receipt_requires_actual_audit_timestamp_in_window_and_not_future():
    r=dict(BASE,state="EVOLUTION_OUTCOME_READ_ONLY",sre=STAMP)
    for stamp in (NOW.replace(hour=19).isoformat(), NOW.replace(hour=23).isoformat(), "invalid", None):
        assert receipt("evolution",dict(r,sre=dict(STAMP,checked_kst=stamp)),NOW) is None
    assert receipt("evolution",r,NOW)["state"]=="AUDIT_READ_ONLY_COMPLETED"

def test_receipt_status_distinguishes_noop_and_unconfirmed():
    empty=dict(BASE,state="NO_OBSERVATION_BATCHES",sre=STAMP)
    assert receipt_status("evolution",empty,NOW,lambda d:False)==("NON_SESSION",None)
    assert receipt_status("evolution",empty,NOW,lambda d:True)[0]=="AUDIT_EMPTY"
    assert receipt_status("evolution",dict(empty,state="OUTSIDE_AUDIT_WINDOW"),NOW,lambda d:True)==("OUTSIDE_AUDIT_WINDOW",None)
    assert receipt_status("evolution",dict(empty,state="SOURCE_NOT_READY"),NOW,lambda d:True)==("SOURCE_NOT_READY",None)
    assert receipt_status("evolution",{},NOW,lambda d:True)==("AUDIT_RECEIPT_UNCONFIRMED",None)
