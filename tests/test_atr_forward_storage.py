from datetime import datetime,timedelta
import pytest
from krx_publication import KST
import nova_atr_forward_contract as f
import nova_atr_forward_store as s
import nova_atr_forward_source as src

def fixture(now=datetime(2026,12,14,8,30,tzinfo=KST)):
    days=[['20261211','a'*64]]
    h=f.digest(dict(history=f.STOCK_SHA,days=days))
    q=dict(eligible_history_count=0,panel_count=400,unverified_or_insufficient_count=400,complete_panel_review=False,asof='2026-12-11',policy_sha256=f.POLICY_SHA,signal_authorized=False,orders_enabled=False,rows=[])
    return dict(state='ATR_PREPARED_RESEARCH_ONLY',policy_sha256=f.POLICY_SHA,prepared_at=now.isoformat(),entry_open=(now+timedelta(minutes=10)).isoformat(),entry_day=now.date().isoformat(),asof='2026-12-11',archive_sha256=h,source_days=days,reports={m:dict(q) for m in f.PANEL_SHA},signal_authorized=False,orders_enabled=False,independent_observation_verified=False)

def test_missing_history_not_zero_coverage():
    r=fixture()
    assert s.validate(r)[3]
    r['reports']['KOSPI']['complete_panel_review']=True
    with pytest.raises(ValueError,match='COVERAGE'):s.validate(r)
def test_source_digest_and_late():
    r=fixture();r['source_days'][0][1]='b'*64
    with pytest.raises(ValueError,match='SOURCE'):s.validate(r)
    r=fixture();r['entry_open']=r['prepared_at']
    with pytest.raises(ValueError,match='DATE'):s.validate(r)
def test_source_rejects_future_stored_row():
    now=datetime(2026,12,14,8,30,tzinfo=KST)
    with pytest.raises(ValueError,match='ARCHIVE_SCOPE'):src.unpack(('20261211',b'x','a'*64,1,{},now+timedelta(seconds=1)),'20261211',{},now)
