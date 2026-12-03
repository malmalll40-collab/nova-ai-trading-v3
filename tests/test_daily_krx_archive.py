from datetime import datetime
from zoneinfo import ZoneInfo
import json
import pytest
from forward_shadow import daily_archive as a

def test_gap_order_and_dedup():
    assert a.gaps(['20261126','20261127','20261130'], {'20261127':{}})==['20261126','20261130']

def test_kst_slots_and_before_close():
    z=ZoneInfo('Asia/Seoul')
    assert a.slot(datetime(2026,12,4,8,14,tzinfo=z)) is None
    assert a.slot(datetime(2026,12,4,8,15,tzinfo=z))=='2026-12-04-published-early'
    assert a.slot(datetime(2026,12,4,11,15,tzinfo=z))=='2026-12-04-published-late'
    assert a.slot(datetime(2026,12,5,12,tzinfo=z)) is None
    _,eligible,deferred=a.publication_scope(datetime(2026,12,4,7,59,tzinfo=z))
    assert eligible[-1]=='20261202' and deferred==['20261203']
    _,eligible,deferred=a.publication_scope(datetime(2026,12,4,8,0,tzinfo=z))
    assert eligible[-1]=='20261203' and not deferred
    from krx_publication import self_test
    self_test()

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

def test_resume_clean_partial_only():
    stamp='2026-12-03-late'
    identity='a'*64
    assert a.resume_slot(stamp,None,identity)==stamp
    assert a.resume_slot(stamp,('PARTIAL',{'error':None,'missing_days':['20261201']}),identity)==stamp+'-resume-'+identity
    failed=('FAILED',{'error':'PROVIDER_RESPONSE_UNAVAILABLE','missing_days':['20261203']})
    assert a.resume_slot(stamp,failed,identity)==stamp+'-resume-provider-retry'
    assert a.resume_slot(stamp,failed,identity,retry_used=True) is None
    assert a.resume_slot(stamp,('FAILED',{'error':'STORAGE_GUARD','missing_days':['20261203']}),identity) is None
    for previous in [('RUNNING',None),('COMPLETE',{'missing_days':[]}),
                     ('FAILED',{'error':'PROVIDER_RESPONSE_UNAVAILABLE'}),
                     ('PARTIAL',{'error':'PROVIDER_RESPONSE_UNAVAILABLE','missing_days':['20261201']}),
                     ('PARTIAL',{'error':None,'missing_days':[]})]:
        assert a.resume_slot(stamp,previous,identity) is None

def test_catchup_push_identity_is_main_workflow_only():
    from forward_shadow import daily_oidc as o
    claims={**o.EXPECTED,'event_name':'push','iss':o.ISSUER,'aud':o.AUDIENCE,'jti':'fresh'}
    assert o.identity(claims)
    for changes in ({'ref':'refs/heads/other'},{'workflow_ref':'other'},{'event_name':'pull_request'},{'aud':o.AUDIENCE.replace('scheduled-v3','scheduled')}):
        assert not o.identity({**claims,**changes})


def test_provider_failure_is_allowlisted_and_backward_compatible(monkeypatch):
    from datetime import date
    for state,category in {**a.c.ProviderUnavailable.STATES,'untrusted raw response secret':'UNKNOWN_PROVIDER_STATE'}.items():
        monkeypatch.setattr(a.c,'read_one',lambda *args:(state,None))
        with pytest.raises(ValueError,match='^PROVIDER_RESPONSE_UNAVAILABLE$') as exc:
            a.c.get_payload(None,'stk_bydd_trd','20261203','not-a-real-key')
        assert isinstance(exc.value,a.c.ProviderUnavailable)
        assert exc.value.category==category
        safe={'day':'20261203','service':'stk_bydd_trd','category':category}
        assert a.safe_provider_failure(safe)==safe
    assert a.safe_provider_failure({'day':'20261203','service':'stk_bydd_trd','category':'raw secret'}) is None
    assert a.safe_provider_failure({'day':'20261203','service':'invalid','category':'AUTH_DENIED'}) is None
    assert a.safe_provider_failure({'day':'bad date','service':'stk_bydd_trd','category':'AUTH_DENIED'}) is None
    assert a.safe_provider_failure(None) is None
    monkeypatch.setattr(a.c,'read_one',lambda *args:('success',{'OutBlock_1':[]}))
    assert json.loads(a.c.get_payload(None,'stk_bydd_trd','20261203','not-a-real-key'))=={'OutBlock_1':[]}
