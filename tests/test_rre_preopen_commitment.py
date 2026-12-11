import json
from datetime import date,datetime
import pytest
import pandas as pd
import nova_rre_preopen_commitment as m
from krx_publication import KST

DS=[date(2026,12,14),date(2026,12,15)]
OPEN=datetime(2026,12,15,9,tzinfo=KST)
SCOPE=("20261214","20261215",OPEN.isoformat())
KEY=b"k"*32
ROWS=[("KOSPI","000001","down_failed_break")]
def now(h,minute):return datetime(2026,12,15,h,minute,tzinfo=KST)

def test_scope_preopen_and_no_late_capture():
    assert m.scope(now(8,30),sessions=DS,opening=OPEN)==SCOPE
    assert m.scope(now(8,55),sessions=DS,opening=OPEN) is None
    assert m.scope(now(7,59),sessions=DS,opening=OPEN) is None
    assert m.scope(datetime(2026,12,14,8,30,tzinfo=KST),sessions=DS[:1],opening=OPEN) is None
def test_dedicated_key():
    assert m.key_bytes("ab"*32)==bytes.fromhex("ab"*32)
    with pytest.raises(Exception):m.key_bytes("")
def test_commitment_no_symbol_export_and_key_changes():
    q=m.make_commitment(ROWS,"a"*64,*SCOPE,"123",KEY)
    assert "000001" not in json.dumps(q)
    assert q["commitment_hmac_sha256"]!=m.make_commitment(ROWS,"a"*64,*SCOPE,"123",b"x"*32)["commitment_hmac_sha256"]
    assert q["external_artifact_timestamp_verified"] is False
def test_content_and_time_verification():
    q=m.make_commitment(ROWS,"a"*64,*SCOPE,"123",KEY)
    kwargs=dict(expected_run_id="123",expected_scope=SCOPE,expected_source_hash="a"*64)
    assert m.verify_commitment(q,ROWS,KEY,now(8,40),**kwargs)["independent_metadata_provenance_verified"] is False
    with pytest.raises(Exception):m.verify_commitment(q,ROWS,KEY,now(9,1),**kwargs)
    with pytest.raises(Exception):m.verify_commitment(q,[],KEY,now(8,40),**kwargs)
def test_missing_source_never_commits():
    def read(dsn,extra_evaluator):return dict(last_day="20261211",missing_or_after_gap=["20261214"],reversal_v2=None)
    q=m.capture("fake",KEY,"123",clock=lambda:now(8,30),read=read,scope_for=lambda _:SCOPE)
    assert q["state"]=="SOURCE_NOT_READY" and "commitment_hmac_sha256" not in q
def test_deadline_rechecked_after_read():
    scopes=iter([SCOPE,None])
    def read(dsn,extra_evaluator):return dict(last_day=SCOPE[0],missing_or_after_gap=[],reversal_v2=ROWS,archive_sha256="a"*64)
    q=m.capture("fake",KEY,"123",clock=lambda:now(8,30),read=read,scope_for=lambda _:next(scopes))
    assert q["state"]=="CAPTURE_DEADLINE_PASSED"
def test_zero_signals_is_valid_commitment():
    def read(dsn,extra_evaluator):return dict(last_day=SCOPE[0],missing_or_after_gap=[],reversal_v2=[],archive_sha256="a"*64)
    q=m.capture("fake",KEY,"123",clock=lambda:now(8,30),read=read,scope_for=lambda _:SCOPE)
    assert q["state"]=="PREOPEN_COMMITMENT_DRAFT" and q["db_write"] is False
def test_existing_future_resolved_path():
    a=m.window.Audit(["20261214"])
    g=pd.DataFrame(dict(open=[100.]*6,high=[106.]*6,low=[99.]*6,close=[105.]*6))
    n=m.window.net(100.,105.,30)
    a.observe("KOSPI","000001","20261214","down_failed_break","resolved",n,-1.,g,0,None)
    q=next(x for x in a.report() if x["market"]=="KOSPI" and x["rule"]=="down_failed_break")
    assert q["performance"]["resolved"]==1 and q["first_touch"]["up_first_pct"]==100
    json.dumps(q,allow_nan=False)
