from datetime import timedelta
import copy
import pytest
import nova_sector_program_pilot as p
import nova_sector_program_observation as o
from tests.test_sector_program_pilot import Fake,DAYS,ASOF,NOW

@pytest.fixture
def receipt(monkeypatch):
    monkeypatch.setattr(p,'get_krx_session_dates',lambda *a:DAYS)
    stamps=iter([NOW,NOW+timedelta(seconds=3)])
    return o.capture(Fake(),symbol='000660.KS',market='KOSPI',sector_code='1234',asof=ASOF,clock=lambda:next(stamps))

def test_observed_after_provider_requests(receipt):
    r=o.validate(receipt)
    assert r['observed_at']==(NOW+timedelta(seconds=3)).isoformat()
    assert len(r['series']['index_days'])==21 and len(r['series']['program_days'])==5
    assert not r['membership_verified'] and not r['live_promotion_authorized']

def test_hash_and_feature_recompute(receipt):
    bad=copy.deepcopy(receipt);bad['body']['result']['series']['net_shares'][0]=999
    with pytest.raises(ValueError,match='HASH'):o.validate(bad)
    with pytest.raises(ValueError):o.validate(o.wrap(bad['body']))
    bad=copy.deepcopy(receipt);bad['body']['result']['sector']['excess_return_5d_pp']=999
    with pytest.raises(ValueError,match='FEATURE_MISMATCH'):o.validate(o.wrap(bad['body']))

def test_policy_and_calendar_refuse_forgery(receipt):
    bad=copy.deepcopy(receipt);bad['body']['result']['membership_verified']=True
    with pytest.raises(ValueError,match='POLICY'):o.validate(o.wrap(bad['body']))
    bad=copy.deepcopy(receipt);bad['body']['result']['series']['index_days'][1]='2026-01-01'
    with pytest.raises(ValueError):o.validate(o.wrap(bad['body']))

def test_local_storage_exclusive(receipt,tmp_path):
    path=tmp_path/'receipt.json';o.save_new(path,receipt)
    assert o.read(path)==receipt
    with pytest.raises(FileExistsError):o.save_new(path,receipt)

def test_duplicate_json_refused(tmp_path):
    path=tmp_path/'bad.json';path.write_text('{"body":{},"body":{},"sha256":"x"}')
    with pytest.raises(ValueError,match='DUPLICATE_KEY'):o.read(path)

def test_frozen_filters_and_decision_availability(receipt):
    with pytest.raises(ValueError,match='NOT_AVAILABLE_AT_DECISION'):
        o.comparison_flags(receipt,symbol='000660.KS',asof=ASOF,decision_at=NOW)
    r=o.comparison_flags(receipt,symbol='000660.KS',asof=ASOF,decision_at=NOW+timedelta(seconds=3))
    assert r['baseline'] and r['program_only'] and not r['sector_only'] and not r['combined']
    assert not r['promotion_authorized'] and not r['orders_enabled']
