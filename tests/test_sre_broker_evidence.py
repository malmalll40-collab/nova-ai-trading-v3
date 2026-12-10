from datetime import datetime,date,timedelta,timezone
import hashlib,json
import pytest
from nova_sre_broker_evidence import kiwoom_receipt,compare
from research_kis_quota_recovery_audit import FIELDS
NOW=datetime(2026,12,10,7,tzinfo=timezone.utc)
DAY=date(2026,12,10)
def row(state="OBSERVED_EVENT_WINDOW_RESEARCH_ONLY"):
    body=json.dumps(dict(depth=dict(state="DEPTH_SNAPSHOT_RESEARCH_ONLY"),trades=dict(state=state,stream_connected=True))).encode()
    return (DAY,2,NOW-timedelta(seconds=20),NOW-timedelta(seconds=10),NOW,hashlib.sha256(body).hexdigest(),body)
def test_valid_kiwoom_receipt_does_not_authorize_kis():
    q=compare([dict(kind="foreground"),dict(kind="foreground"),dict(kind="research")],FIELDS[:4],[row()],NOW,3)
    assert q["kiwoom_receipt_counts"]["DEPTH_AND_EVENT_RECEIPT"]==1
    assert q["internal_unfinished_cap_reached"]
    assert not q["recovery_authorized"] and not q["kiwoom_evidence_applies_to_kis"] and not q["account_quota_verified"]
def test_depth_only_distinct_from_full_observation():
    assert kiwoom_receipt(row("CONNECTED_INSUFFICIENT_VALID_EVENTS"),NOW)=="DEPTH_ONLY_RECEIPT"
def test_invalid_hash_and_clock_fail_closed():
    r=row()
    assert kiwoom_receipt((*r[:-2],"0"*64,r[-1]),NOW)=="INVALID"
    assert kiwoom_receipt((*r[:4],NOW+timedelta(seconds=1),*r[5:]),NOW)=="INVALID"
def test_missing_and_failed_reports_not_success():
    assert kiwoom_receipt((*row()[:3],None,None,None,None),NOW)=="MISSING"
    assert kiwoom_receipt(row("QUERY_OR_VALIDATION_FAILED"),NOW)=="OTHER_TERMINAL_REPORT"
def test_duplicate_attempt_rejected():
    with pytest.raises(ValueError,match="DUPLICATE_KIWOOM_ATTEMPT"):
        compare([],FIELDS,[row(),row()],NOW,3)
def test_empty_ledger_not_account_proof():
    q=compare([],FIELDS,[],NOW,3)
    assert not q["internal_unfinished_cap_reached"] and not q["account_quota_verified"] and not q["claim_release"]
def test_invalid_body_shape_is_not_success():
    r=row();b=b'{"depth":null,"trades":null}'
    assert kiwoom_receipt((*r[:-2],hashlib.sha256(b).hexdigest(),b),NOW)=="INVALID"
