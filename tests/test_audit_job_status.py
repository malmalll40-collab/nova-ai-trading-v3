from datetime import datetime
from krx_publication import KST
from nova_audit_job_status import outcome_job_status

NOW=datetime(2026,12,15,22,41,tzinfo=KST)
STAMP=dict(mode="outcomes",checked_kst=NOW.isoformat())
BASE=dict(provider_calls=0,orders_enabled=False,signal_authorized=False,db_write=False)
def status(lane,report,session=True):
    return outcome_job_status(lane,report,NOW,is_session=lambda day:session)

def test_valid_read_only_atr_and_empty_evolution():
    atr=dict(BASE,state="OUTCOME_AUDIT",sre=STAMP,reports=[dict(BASE,state="ATR_OUTCOME_READ_ONLY"),dict(BASE,state="DOWN_ATR_OUTCOME_READ_ONLY")])
    assert status("atr",atr)==("AUDIT_READ_ONLY_COMPLETED",0)
    assert status("evolution",dict(BASE,state="NO_OBSERVATION_BATCHES",sre=STAMP))==("AUDIT_EMPTY",0)
    atr["reports"][1]["state"]="SOURCE_NOT_READY"
    assert status("atr",atr)==("AUDIT_UNCONFIRMED",1)

def test_eligible_blocked_and_non_session_are_distinct():
    for s in ("OUTSIDE_AUDIT_WINDOW","SOURCE_NOT_READY","DISABLED","LANES_DISABLED"):
        r=dict(BASE,state=s,sre=STAMP)
        assert status("evolution",r)==(s,1)
        assert status("evolution",r,False)==("NON_SESSION",0)

def test_wrong_early_future_or_malformed_timestamp_fails_closed():
    for value in (NOW.replace(hour=19).isoformat(),NOW.replace(hour=23).isoformat(),NOW.replace(day=14).isoformat(),NOW.replace(tzinfo=None).isoformat(),"bad",None):
        r=dict(BASE,state="EVOLUTION_OUTCOME_READ_ONLY",sre=dict(STAMP,checked_kst=value))
        assert status("evolution",r)==("AUDIT_UNCONFIRMED",1)
    for stamp in (None,{},[]):
        assert status("evolution",dict(BASE,state="NO_OBSERVATION_BATCHES",sre=stamp))==("AUDIT_UNCONFIRMED",1)

def test_untrusted_state_or_side_effects_never_pass():
    r=dict(BASE,state="EVOLUTION_OUTCOME_READ_ONLY",sre=STAMP)
    for change in (dict(provider_calls=1),dict(db_write=True),dict(orders_enabled=True),dict(signal_authorized=True),dict(state="UNKNOWN")):
        assert status("evolution",dict(r,**change))==("AUDIT_UNCONFIRMED",1)
    assert status("unknown",r)==("AUDIT_UNCONFIRMED",1)


def test_audit_stdout_is_receipt_json_and_status_is_stderr(capsys):
    import json
    from nova_audit_job_status import emit_outcome_report
    from nova_sre_night_audit import receipt
    atr=dict(BASE,state="OUTCOME_AUDIT",sre=STAMP,reports=[dict(BASE,state="ATR_OUTCOME_READ_ONLY"),dict(BASE,state="DOWN_ATR_OUTCOME_READ_ONLY")])
    for lane,report,expected in (("atr",atr,"AUDIT_READ_ONLY_COMPLETED"),("evolution",dict(BASE,state="NO_OBSERVATION_BATCHES",sre=STAMP),"AUDIT_EMPTY")):
        assert emit_outcome_report(lane,report,NOW,is_session=lambda day:True)==0
        streams=capsys.readouterr()
        assert json.loads(streams.out)==report
        assert streams.err=="AUDIT_JOB_STATUS="+expected+"\n"
        assert receipt(lane,json.loads(streams.out),NOW)["state"]==expected
    blocked=dict(BASE,state="OUTSIDE_AUDIT_WINDOW",sre=STAMP)
    assert emit_outcome_report("evolution",blocked,NOW,is_session=lambda day:True)==1
    streams=capsys.readouterr()
    assert json.loads(streams.out)==blocked
    assert streams.err=="AUDIT_JOB_STATUS=OUTSIDE_AUDIT_WINDOW\n"
    assert receipt("evolution",json.loads(streams.out),NOW) is None
