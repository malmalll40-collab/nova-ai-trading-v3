import json
from datetime import date,datetime
from pathlib import Path
import pytest
from krx_publication import KST
from nova_rre_preopen_commitment import make_commitment
import nova_rre_commitment_store as m
OPEN="2026-12-15T09:00:00+09:00"
SCOPE=("20261214","20261215",OPEN)
AT="2026-12-15T08:40:00+09:00"
def scope_for(now):return SCOPE if now.isoformat()==AT else None
def fixture():
    r=make_commitment([("KOSPI","000001","down_failed_break")],"a"*64,*SCOPE,"123",b"k"*32)
    p=dict(repository="malmalll40-collab/nova-ai-trading-v3",workflow_path=".github/workflows/nova-rre-preopen-commitment.yml",
        event="workflow_dispatch",branch="main",run_id=123,run_attempt=1,run_status="completed",run_conclusion="success",
        head_sha="b"*40,artifact_id=456,artifact_name="rre-preopen-commitment-123",artifact_created_at=AT,artifact_sha256="c"*64)
    return r,p
def valid(r,p):return m.validate(r,p,scope_for=scope_for)
def test_envelope_canonical_no_raw_codes_no_provenance_claim():
    r,p=fixture();body,d=valid(r,p);q=json.loads(body)
    assert "000001" not in body.decode() and q["independent_metadata_provenance_verified"] is False and q["hmac_content_verified"] is False
    assert valid(dict(reversed(list(r.items()))),p)==(body,d)
def test_late_artifact_rejected():
    r,p=fixture();p["artifact_created_at"]="2026-12-15T09:01:00+09:00"
    with pytest.raises(Exception):valid(r,p)
def test_wrong_run_or_artifact_rejected():
    r,p=fixture();p["artifact_name"]="rre-preopen-commitment-124"
    with pytest.raises(Exception):valid(r,p)
    r,p=fixture();p["run_attempt"]=2
    with pytest.raises(Exception):valid(r,p)
def test_extra_fields_and_signal_authorization_rejected():
    r,p=fixture();r["raw_codes"]=["000001"]
    with pytest.raises(Exception):valid(r,p)
    r,p=fixture();r["signal_authorized"]=True
    with pytest.raises(Exception):valid(r,p)
def test_readback_tampering_rejected():
    r,p=fixture();body,d=valid(r,p);t=datetime.fromisoformat(AT)
    row=(date(2026,12,14),date(2026,12,15),123,456,t,d,body,t)
    assert m.decode(row,scope_for=scope_for)["kind"]=="METADATA_ENVELOPE_ONLY"
    with pytest.raises(Exception):m.decode((*row[:5],"0"*64,*row[6:]),scope_for=scope_for)
    with pytest.raises(Exception):m.decode((*row[:3],457,*row[4:]),scope_for=scope_for)
def test_sql_restricted_no_login_and_unique_cap():
    s=(Path(__file__).resolve().parents[1]/"research_rre_commitment_store_v1.sql").read_text()
    assert "NOLOGIN NOINHERIT NOSUPERUSER" in s and "decision_day date PRIMARY KEY" in s
    assert "run_id bigint NOT NULL UNIQUE" in s and "artifact_id bigint NOT NULL UNIQUE" in s
    assert ">=60" in s and "GRANT INSERT(decision_day" in s
    assert "GRANT UPDATE" not in s and "GRANT DELETE" not in s
