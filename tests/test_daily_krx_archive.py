from datetime import datetime
from zoneinfo import ZoneInfo
import json
import pytest
from forward_shadow import daily_archive as a

def test_gap_order_and_dedup():
    assert a.gaps(['20261126','20261127','20261130'], {'20261127':{}})==['20261126','20261130']

def test_kst_slots_and_before_close():
    z=ZoneInfo('Asia/Seoul')
    assert a.slot(datetime(2026,12,3,15,30,tzinfo=z)) is None
    assert a.slot(datetime(2026,12,3,19,10,tzinfo=z))=='2026-12-03-early'
    assert a.slot(datetime(2026,12,3,22,10,tzinfo=z))=='2026-12-03-late'

def test_calendar_catches_missing_sessions():
    from datetime import date
    assert a.expected_days(date(2026,12,3))==['20261126','20261127','20261130','20261201','20261202','20261203']

def test_archive_bundle_hash_date_and_service_checks():
    day='20261203'
    payloads={s:json.dumps({'OutBlock_1':[{'BAS_DD':day}]}).encode() for s in a.c.SERVICES}
    packed,digest=a.encode(payloads)
    assert set(a.verify(packed,digest,day))==set(a.c.SERVICES)
    with pytest.raises(ValueError,match='BUNDLE_HASH'):a.verify(packed,'0'*64,day)
    with pytest.raises(ValueError,match='DATE_MISMATCH'):a.verify(packed,digest,'20261202')
    del payloads[next(iter(payloads))]
    packed,digest=a.encode(payloads)
    with pytest.raises(ValueError,match='BUNDLE_SERVICES'):a.verify(packed,digest,day)
