from datetime import datetime
from zoneinfo import ZoneInfo
import json
import pytest
from forward_shadow import daily_archive as a

def test_gap_order_and_dedup():
    assert a.gaps(['20261126','20261127','20261130'], {'20261127':{}})==['20261126','20261130']

def test_kst_slots_and_before_close():
    z=ZoneInfo('Asia/Seoul')
    assert a.slot(datetime(2026,12,4,7,59,tzinfo=z)) is None
    assert a.slot(datetime(2026,12,4,8,0,tzinfo=z))=='2026-12-04-published-early'
    assert a.slot(datetime(2026,12,4,8,19,tzinfo=z))=='2026-12-04-published-early'
    assert a.slot(datetime(2026,12,4,8,20,tzinfo=z))=='2026-12-04-published-late'
    assert a.slot(datetime(2026,12,4,19,29,tzinfo=z))=='2026-12-04-published-late'
    assert a.slot(datetime(2026,12,4,19,30,tzinfo=z))=='2026-12-04-published-evening'
    assert a.slot(datetime(2026,12,7,8,2,tzinfo=z))=='2026-12-07-published-early'
    assert a.slot(datetime(2026,12,7,8,22,tzinfo=z))=='2026-12-07-published-late'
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
    failed=('FAILED',{'error':'PROVIDER_RESPONSE_UNAVAILABLE','missing_days':['20261203'],
                      'provider_failure':{'category':'NETWORK_ERROR'},'provider_calls_attempted':1})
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
        monkeypatch.setattr(a.c,'read_one_diagnostic',lambda *args,**kwargs:(state,None,None))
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
    network={'day':'20261203','service':'stk_bydd_trd','category':'NETWORK_ERROR'}
    assert a.safe_provider_failure(dict(network,transport='READ_TIMEOUT'))==dict(network,transport='READ_TIMEOUT')
    assert a.safe_provider_failure(dict(network,transport='raw request details'))==network
    monkeypatch.setattr(a.c,'read_one_diagnostic',lambda *args,**kwargs:('success',{'OutBlock_1':[]},None))
    assert json.loads(a.c.get_payload(None,'stk_bydd_trd','20261203','not-a-real-key'))=={'OutBlock_1':[]}


def test_archive_intraday_admission_keeps_load_and_calendar_guards(monkeypatch):
    from forward_shadow import scheduler
    from research_operational_activation import JOBS,TERMINAL
    snapshot=dict(krx_regular_status='OPEN',calendar_verified=True,window_overflow=False,
        jobs={k:next(iter(TERMINAL)) for k in JOBS},
        kis_load=dict(foreground_active=0,physical_active=0,research_active=0,recent_provider_errors=0))
    monkeypatch.setattr(scheduler,'snapshot',lambda:snapshot)
    assert a.archive_admitted()
    assert not scheduler.admitted() # other research paths remain closed-market only
    for key in snapshot['kis_load']:
        snapshot['kis_load'][key]=1
        assert not a.archive_admitted()
        snapshot['kis_load'][key]=0
    snapshot['calendar_verified']=False
    assert not a.archive_admitted()
    snapshot['calendar_verified']=True
    snapshot['krx_regular_status']='UNKNOWN'
    assert not a.archive_admitted()

def test_busy_preflight_never_claims_slot(monkeypatch):
    def forbidden(*args):raise AssertionError('DB must not be accessed')
    monkeypatch.setattr(a,'tx',forbidden)
    now=datetime(2026,12,4,15,20,tzinfo=ZoneInfo('Asia/Seoul'))
    assert a.run('dsn','key','identity',now,lambda:False)['state']=='ADMISSION_DEFERRED'

def test_admission_retry_bounded_and_legacy_incident_only():
    stamp='2026-12-04-published-late';identity='a'*64
    summary=dict(error='ADMISSION_BLOCKED',missing_days=['20261203'],added_days=[],provider_failure=None)
    prev=('FAILED',summary)
    assert a.resume_slot(stamp,prev,identity) is None
    assert a.legacy_no_call(stamp,stamp,.124069,summary)
    assert not a.legacy_no_call(stamp,stamp,5,summary)
    assert not a.legacy_no_call('2026-12-07-published-late','2026-12-07-published-late',.1,summary)
    assert a.resume_slot(stamp,prev,identity,legacy_zero=True)==stamp+'-resume-admission-retry'
    assert a.resume_slot(stamp,prev,identity,legacy_zero=True,admission_retry_used=True) is None
    for n in (1,4,True,None):
        assert a.resume_slot(stamp,('FAILED',dict(summary,provider_calls_attempted=n)),identity) is None
    assert a.resume_slot(stamp,('FAILED',dict(summary,provider_calls_attempted=0)),identity)==stamp+'-resume-admission-retry'
    assert a.resume_slot(stamp,('FAILED',dict(summary,provider_calls_attempted=0,added_days=['20261201'])),identity) is None
    assert a.resume_slot(stamp,('RUNNING',dict(summary,provider_calls_attempted=0)),identity) is None


@pytest.mark.parametrize("previous,allowed",[
    (None,True),
    (("COMPLETE",{"error":None}),True),
    (("PARTIAL",{"error":None,"missing_days":["20261209"]}),True),
    (("FAILED",{"error":"PROVIDER_RESPONSE_UNAVAILABLE","provider_failure":{"category":"NETWORK_ERROR"},"provider_calls_attempted":1,"missing_days":["20261209"]}),True),
    (("FAILED",{"error":"PROVIDER_RESPONSE_UNAVAILABLE","provider_failure":{"category":"AUTH_DENIED"},"provider_calls_attempted":1,"missing_days":["20261209"]}),False),
    (("FAILED",{"error":"STORAGE_GUARD"}),False),
    (("RUNNING",{}),False),
    (("FAILED",{"error":"PROVIDER_RESPONSE_UNAVAILABLE"}),False),
])
def test_evening_recovery_admission(previous,allowed):
    assert a.evening_recovery_allowed(previous) is allowed


def test_same_slot_provider_retry_requires_explicit_network_evidence():
    stamp='2026-12-10-published-evening';identity='b'*64
    q=dict(error='PROVIDER_RESPONSE_UNAVAILABLE',missing_days=['20261209'],
           provider_failure=dict(category='NETWORK_ERROR'),provider_calls_attempted=1)
    assert a.resume_slot(stamp,('FAILED',q),identity)==stamp+'-resume-provider-retry'
    for change in (dict(provider_failure=None),dict(provider_failure=dict(category='AUTH_DENIED')),
                   dict(provider_failure=dict(category='RATE_LIMITED')),dict(provider_calls_attempted=0),
                   dict(provider_calls_attempted=True),dict(missing_days=[])):
        assert a.resume_slot(stamp,('FAILED',dict(q,**change)),identity) is None
    assert a.resume_slot(stamp,('RUNNING',q),identity) is None
    assert a.resume_slot(stamp,('FAILED',q),identity,retry_used=True) is None


def test_daily_archive_extends_only_stock_read_timeout():
    import requests

    attempts = []

    class SlowSession:
        def get(self, url, **options):
            attempts.append((options['timeout'], options['allow_redirects']))
            raise requests.ReadTimeout()

    session = SlowSession()
    for service in ('stk_bydd_trd', 'ksq_bydd_trd', 'kospi_dd_trd', 'kosdaq_dd_trd'):
        with pytest.raises(a.c.ProviderUnavailable) as exc:
            a.c.get_payload(session, service, '20261210', 'fixture')
        assert (exc.value.category, exc.value.transport) == ('NETWORK_ERROR', 'READ_TIMEOUT')

    assert attempts == [((5, 25), False), ((5, 25), False), ((5, 14), False), ((5, 14), False)]

def test_idle_wait_recovers_before_claim_and_never_crosses_slot(monkeypatch):
    now=datetime(2026,12,4,8,19,50,tzinfo=a.KST)
    sessions=[now.date()]
    stamp=a.archive_request_slot(now,sessions)
    states=iter(['JOB_BUSY','KIS_ACTIVE','READY'])
    monkeypatch.setattr(a,'admission_state',lambda:next(states))
    pauses=[]
    assert a.await_idle(stamp,sessions,clock=lambda:now,sleep=pauses.append)=='READY'
    assert pauses==[5,5]
    times=iter([now,now+a.timedelta(seconds=10)])
    states=iter(['JOB_BUSY','READY'])
    assert a.await_idle(stamp,sessions,clock=lambda:next(times),sleep=pauses.append)=='SLOT_CHANGED'


def test_busy_or_invalid_preclaim_is_bounded_and_never_touches_db(monkeypatch):
    now=datetime(2026,12,4,8,23,tzinfo=a.KST)
    def forbidden(*args):raise AssertionError('no claim or provider')
    monkeypatch.setattr(a,'tx',forbidden)
    for reason,n in [('RECENT_PROVIDER_ERRORS',6),('CALENDAR_UNVERIFIED',0),('SNAPSHOT_UNAVAILABLE',0)]:
        pauses=[]
        monkeypatch.setattr(a,'admission_state',lambda:reason)
        pre=lambda stamp,days:a.await_idle(stamp,days,clock=lambda:now,sleep=pauses.append)
        result=a.run('dsn','key','id',now,forbidden,preclaim=pre)
        assert result==dict(state='ADMISSION_DEFERRED',reason=reason,provider_calls_attempted=0,orders_enabled=False)
        assert pauses==[5]*n


def test_preclaim_rechecks_gate_and_keeps_diagnostics_private(monkeypatch):
    from forward_shadow import scheduler
    def broken():raise RuntimeError('private message')
    monkeypatch.setattr(scheduler,'snapshot',broken)
    assert a.admission_state()=='SNAPSHOT_UNAVAILABLE'
    now=datetime(2026,12,4,8,23,tzinfo=a.KST)
    q=a.run('dsn','key','id',now,lambda:False,preclaim=lambda *_:'READY')
    assert q['reason']=='LOCAL_BUSY' and q['provider_calls_attempted']==0
