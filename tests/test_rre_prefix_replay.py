from datetime import date,datetime
import pandas as pd
import pytest
from krx_publication import KST
import nova_rre_prefix_replay as m

D="20261214"
AT=datetime(2026,12,15,8,40,tzinfo=KST)
SCOPE=(D,"20261215","2026-12-15T09:00:00+09:00")
KEY=b"k"*32
ROWS=[("KOSPI","000001","down_failed_break")]
SHA="a"*64
def test_exact_prefix_no_future_sessions():
    ds=[date(2026,11,25),date(2026,11,26),date(2026,12,14),date(2026,12,15)]
    a,b=m.prefix_days(D,AT,calendar=lambda *_:ds)
    assert a==["20261125"] and b==["20261126",D]
def test_unpublished_day_rejected():
    ds=[date(2026,11,25),date(2026,12,14),date(2026,12,15)]
    with pytest.raises(Exception):m.prefix_days(D,AT.replace(hour=7),calendar=lambda *_:ds)
def test_no_future_bar_replay():
    f={"KOSPI":pd.DataFrame(dict(day=[D,"20261215"]))}
    with pytest.raises(Exception):m.replay_rows((f,{},[D],{},SHA),D,extract=lambda *a:ROWS)
def test_reproduce_requires_source_and_hmac(monkeypatch):
    monkeypatch.setattr(m,"validate",lambda *a:None)
    monkeypatch.setattr(m.capture,"scope",lambda _:SCOPE)
    q=m.capture.make_commitment(ROWS,SHA,*SCOPE,"123",KEY)
    meta=dict(run_id=123,artifact_id=456,artifact_created_at=AT.isoformat())
    f={"KOSPI":pd.DataFrame(dict(day=[D]))}
    read=lambda *a:(f,{},[D],{},SHA)
    x=m.reproduce(q,meta,KEY,"fake",read=read,extract=lambda *a:ROWS)
    assert x["hmac_content_verified"] is True and x["independent_holdout"] is False
    with pytest.raises(Exception):m.reproduce(q,meta,b"x"*32,"fake",read=read,extract=lambda *a:ROWS)
    with pytest.raises(Exception):m.reproduce(q,meta,KEY,"fake",read=read,extract=lambda *a:[])
    with pytest.raises(Exception):m.reproduce(q,meta,KEY,"fake",read=lambda *a:(f,{},[D],{},"b"*64),extract=lambda *a:ROWS)
def test_missing_prefix_never_reconstructed(monkeypatch):
    monkeypatch.setattr(m,"read_seed",lambda *a:{k:{} for k in m.MARKETS})
    class DB:
        def execute(self,*a):return self
        def fetchone(self):return None
    with pytest.raises(Exception):m.append_prefix(DB(),{},[],{},[D],AT)
def test_source_timestamp_passed_to_unpack(monkeypatch):
    monkeypatch.setattr(m,"read_seed",lambda *a:{k:{} for k in m.MARKETS})
    class DB:
        def execute(self,*a):return self
        def fetchone(self):return (D,b"x",SHA,1,{},AT)
    def reject(row,day,prior,observed):
        assert observed==AT
        raise ValueError("ARCHIVE_SCOPE")
    monkeypatch.setattr(m,"unpack",reject)
    with pytest.raises(ValueError,match="ARCHIVE_SCOPE"):m.append_prefix(DB(),{},[],{},[D],AT)
def test_historical_preflight_is_not_prospective_or_hmac():
    assert m.PREFLIGHT_DAY<"20261214" and m.SAFETY["independent_holdout"] is False
    assert m.SAFETY["db_write"] is False and m.SAFETY["orders_enabled"] is False
