import pytest
from nova_sre_incident_memory import encode,decode,suggest,CASES,SAFETY
def record(key):
    b,d=encode(key)
    return decode(key,d,b)
def test_repair_is_historical_and_not_automatic_authorization():
    r=record("KRX_STAGE_20261209")
    assert r["stock_rows"]==2770 and r["claim_preserved"] and not r["cause_verified"]
    assert all(r[k]==v for k,v in SAFETY.items())
def test_unresolved_case_is_not_success():
    r=record("KIS_LEGACY_20261211")
    q=suggest("KIS_QUOTA","LEGACY_UNFINISHED",[r])
    assert q["matches"][0]["status"]=="UNRESOLVED" and q["fresh_evidence_required"] and not q["claim_release"]
def test_matching_only_exact_reviewed_component_and_symptom():
    r=record("KRX_STAGE_20261209")
    assert suggest("KIS_QUOTA","PREEXISTING_CLAIM",[r])["state"]=="NO_REVIEWED_MATCH"
    assert suggest("KRX_STAGE","PREEXISTING_CLAIM",[r])["state"]=="REVIEW_MATCHES"
def test_modified_record_never_matches():
    r=record("KRX_STAGE_20261209")
    r["action"]="unsafe"
    assert suggest("KRX_STAGE","PREEXISTING_CLAIM",[r])["matches"]==[]
def test_digest_and_body_integrity():
    b,d=encode("KRX_STAGE_20261209")
    with pytest.raises(ValueError,match="CASE_INTEGRITY"):decode("KRX_STAGE_20261209","0"*64,b)
    with pytest.raises(ValueError,match="CASE_INTEGRITY"):decode("KRX_STAGE_20261209",d,b+b" ")
def test_unknown_case_rejected():
    with pytest.raises(ValueError,match="UNKNOWN_CASE"):encode("unreviewed")
