from datetime import date,datetime,timedelta
import hashlib
import json
import pytest
import nova_unified_forward_archive as a

DAYS=[(date(2026,12,14)+timedelta(days=i)).strftime("%Y%m%d") for i in range(10)]
STAMP=datetime.fromisoformat("2026-12-20T18:00:00+09:00")
NOW=STAMP+timedelta(minutes=1)

def fixture():
    empty=dict(signals=0,known=0,unknown=0,clean=0,adverse5=0,stress_mean=None,conservative=None)
    q=dict(state="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY",receipt_verified=True,run_id=42,decision_day=DAYS[0],entry_day=DAYS[1],exit_day=DAYS[5],policy_sha256=a.f.digest(a.f.POLICY),capture_artifact_id=55,capture_artifact_sha256="b"*64,results={k:dict(empty) for k in a.m.ARMS},independent_performance_verified=False,**a.c.SAFETY)
    meta=dict(review_artifact_id=56,review_run_id=43,review_artifact_sha256="c"*64,reviewed_at=STAMP.isoformat(),head_sha="d"*40,reviewed_pin="e"*40)
    return q,meta

def test_archive_roundtrip():
    q,m=fixture();row=a.pack(q,m,DAYS)
    z=a.decode((*row,NOW),DAYS,NOW)
    assert z["report"]==q and z["metadata"]==m
    assert len(row[6])<=8192

def test_tamper_hash_and_row_identity():
    q,m=fixture();row=list(a.pack(q,m,DAYS))
    row[6]+=b" "
    with pytest.raises(ValueError,match="BODY_HASH"):a.decode((*row,NOW),DAYS,NOW)
    row=list(a.pack(q,m,DAYS));row[2]=99
    with pytest.raises(ValueError,match="READBACK"):a.decode((*row,NOW),DAYS,NOW)

def test_no_raw_members_or_late_inconsistent_metadata():
    q,m=fixture();q["codes"]=["000001"]
    with pytest.raises(ValueError,match="REPORT_SCHEMA"):a.pack(q,m,DAYS)
    q,m=fixture();m["reviewed_at"]="2026-12-14T09:00:00+09:00"
    with pytest.raises(ValueError,match="REVIEW_TIME"):a.pack(q,m,DAYS)

def test_untrusted_or_disabled_runner():
    with pytest.raises(ValueError,match="TRUSTED_MAIN"):a.run({},"archive",56)
    env=dict(GITHUB_REPOSITORY=a.c.REPO,GITHUB_REF="refs/heads/main",GITHUB_RUN_ATTEMPT="1",GITHUB_EVENT_NAME="workflow_dispatch")
    with pytest.raises(ValueError,match="DISABLED"):a.run(env,"archive",56)

def test_no_future_store():
    q,m=fixture();row=a.pack(q,m,DAYS)
    with pytest.raises(ValueError,match="STORED_TIME"):a.decode((*row,NOW+timedelta(days=1)),DAYS,NOW)
