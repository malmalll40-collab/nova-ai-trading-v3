from datetime import datetime
from zoneinfo import ZoneInfo
from nova_sre_supervisor import synthesize,run,guarded,DIGEST
from nova_sre_incident_memory import SAFETY,CASES,encode,decode
NOW=datetime(2026,12,11,6,10,tzinfo=ZoneInfo("Asia/Seoul"))
STAGE=dict(SAFETY,state="REVIEWED_HISTORICAL_REPAIR_READBACK_OK",stock_rows=2770,index_rows=2,digest=DIGEST,claim_preserved=True,prospective_receipt=False)
BROKER=dict(SAFETY,state="BROKER_EVIDENCE_COMPARISON",unfinished_slots=3,recovery_authorized=False,account_quota_verified=False,kiwoom_evidence_applies_to_kis=False,db_write=False)
NIGHT={k:dict(SAFETY,state="NOT_REQUESTED") for k in ("atr","evolution")}
def memory():
    result=[]
    for k in CASES:
        b,h=encode(k);result.append(decode(k,h,b))
    return result
def test_verified_readbacks_never_authorize_recovery():
    q=synthesize(STAGE,BROKER,memory(),NIGHT,NOW)
    assert q["state"]=="REVIEW_COMPLETE_NOT_RECOVERY_AUTHORIZED"
    assert q["broker"]=="UNFINISHED_CLAIMS_HOLD"
    assert all(q[k]==v for k,v in SAFETY.items()) and not q["recovery_authorized"]
def test_missing_connections_do_not_fake_success():
    q=run(env={},now=NOW)
    assert q["state"]=="PARTIAL_REVIEW_BLOCKED" and q["memory"]=="MEMORY_UNAVAILABLE"
def test_corrupt_or_missing_memory_fails_closed():
    m=memory();m[0]["action"]="unsafe"
    for rows in (m,memory()[:1],memory()+memory()):
        q=synthesize(STAGE,BROKER,rows,NIGHT,NOW)
        assert q["memory"]=="MEMORY_UNAVAILABLE" and all(not h["matches"] for h in q["history"])
def test_historical_receipt_not_prospective():
    q=synthesize(dict(STAGE,prospective_receipt=True),BROKER,memory(),NIGHT,NOW)
    assert q["stage"]=="REVIEW_BLOCKED"
def test_broker_cross_authorization_rejected():
    q=synthesize(STAGE,dict(BROKER,kiwoom_evidence_applies_to_kis=True),memory(),NIGHT,NOW)
    assert q["broker"]=="REVIEW_BLOCKED"
def test_no_unfinished_still_needs_entitlement():
    q=synthesize(STAGE,dict(BROKER,unfinished_slots=0),memory(),NIGHT,NOW)
    assert q["broker"]=="ENTITLEMENT_AND_COVERAGE_REVIEW" and not q["recovery_authorized"]
def test_night_fallback_is_only_recommendation():
    q=synthesize(STAGE,BROKER,memory(),dict(NIGHT,atr=dict(SAFETY,state="NO_RECEIPT_READ_ONLY_FALLBACK")),NOW)
    assert q["night"]["atr"]=="NO_RECEIPT_READ_ONLY_FALLBACK" and not q["automatic_recovery"]
def test_errors_never_emit_credentials():
    def broken():raise ValueError("secret-fixture")
    q=guarded(broken)
    assert q["state"]=="REVIEW_BLOCKED" and "secret-fixture" not in str(q)
