from datetime import datetime
from krx_publication import KST
import nova_kiwoom_remaining_pilot as m

def test_daily_and_intraday_expiry():
    assert m.eligible('daily',datetime(2026,12,8,19,tzinfo=KST))
    assert not m.eligible('daily',datetime(2026,12,9,19,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,9,16,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,9,9,9,59,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,9,9,10,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,9,9,39,59,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,9,9,40,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,9,11,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,9,10,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,9,9,59,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,9,40,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,9,13,10,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,13,9,59,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,13,10,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,13,39,59,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,13,40,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,10,8,59,59,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,10,15,30,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,10,14,30,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,11,9,10,tzinfo=KST))
    assert m.eligible('intraday',datetime(2026,12,11,13,10,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,11,15,30,tzinfo=KST))
    assert not m.eligible('intraday',datetime(2026,12,12,10,tzinfo=KST))

def fixture():
    return datetime(2026,12,8,19,tzinfo=KST),dict(NOVA_KIWOOM_REMAINING_DATE='2026-12-08',NOVA_KIWOOM_REMAINING_PHASE='daily',NOVA_KIWOOM_REGISTERED_IP='fixture',KIWOOM_APP_KEY='key',KIWOOM_APP_SECRET='secret',DATABASE_URL='db'),dict(status='OBSERVED',ipv4='fixture',in_reported_ranges=True)

def test_duplicate_and_ip_fail_before_auth(monkeypatch):
    n,e,o=fixture()
    monkeypatch.setattr(m,'issue_token',lambda *a:(_ for _ in ()).throw(AssertionError('no token')))
    assert m.run(None,{**o,'ipv4':'wrong'},e,n)['state']=='REGISTERED_IP_MISMATCH'
    assert m.run(None,o,e,n,lambda *a:False)['state']=='ALREADY_CLAIMED'

def test_daily_bounded_calls_and_no_order(monkeypatch):
    n,e,o=fixture();calls=[]
    monkeypatch.setattr(m,'issue_token',lambda *a:'token')
    monkeypatch.setattr(m,'capture',lambda *a,**k:dict(response_sha256='a',response_bytes=1))
    monkeypatch.setattr(m,'verify',lambda *a,**k:dict(state='INVESTOR_OK'))
    monkeypatch.setattr(m,'request',lambda s,t,k:dict(state='SCREEN_EMPTY'))
    monkeypatch.setattr(m.clock,'sleep',lambda *a:None)
    def save(*a):calls.append(a[3]);return 'digest'
    q=m.run(None,o,e,n,lambda *a:True,save)
    assert q['rest_calls']==2 and q['token_calls']==1 and q['websocket_connections']==0
    assert q['stored'] and not q['orders_enabled'] and q['results']['profile']=='SCREEN_EMPTY'

def test_profile_and_depth_strict_request_guard():
    import pytest
    from nova_kiwoom_program_pilot import post,INVESTOR_PATH,PROGRAM_PATH
    for path,api,body in [(INVESTOR_PATH,'ka10025',{}),(PROGRAM_PATH,'ka10004',{'stk_cd':'000660'})]:
        with pytest.raises(ValueError,match='REQUEST_SCOPE'):
            post(None,path,body,{'api-id':api,'cont-yn':'N','next-key':''})


def test_chart_observation_distinguishes_empty_single_and_sequence():
    from nova_kiwoom_chart_stream import parse_event,advances
    n=datetime(2026,12,9,11,0,3,tzinfo=KST)
    s=dict(calendar_verified=True,is_open=True,day='2026-12-09',open_kst='09:00',close_kst='15:30')
    e=dict(type='0B',item='005930',values={'9081':'KRX','290':'2','20':'110000','10':'105','16':'100','17':'110','18':'95','13':'1000'})
    a=parse_event(e,m.SYMBOL,n,s)
    e['values']['13']='1001'
    b=parse_event(e,m.SYMBOL,n,s)
    assert advances(a,b)
    assert m.chart_observation([],0)['state']=='CHART_SNAPSHOT_INSUFFICIENT'
    assert m.chart_observation([a],1)['state']=='CHART_SNAPSHOT_INSUFFICIENT'
    q=m.chart_observation([a,b],2)
    assert q['state']=='CHART_SNAPSHOT_SEQUENCE_OBSERVED' and q['latest_bar']['volume']==1001
    assert q['median_timestamp_age_seconds']==3 and q['invalid_snapshots']==2
    assert not q['ui_latency_verified'] and not q['complete_stream_verified'] and not q['signal_authorized']


def test_minute_observation_reuses_accepted_trades_without_claiming_complete_bars():
    s=dict(calendar_verified=True,is_open=True,day='2026-12-09',open_kst='09:00',close_kst='15:30')
    e=dict(state='TRADE_EVENT_RESEARCH_ONLY',symbol=m.SYMBOL,session_day=s['day'],reported_exchange='KRX',
        reported_phase='INTRADAY',trade_time='11:00:00',observed_at='2026-12-09T11:00:01+09:00',
        price_native=100,cumulative_volume_native=1000,buy_native=10,sell_native=0,net_native=10)
    assert m.minute_observation([],s)['state']=='MINUTE_OBSERVATION_INSUFFICIENT'
    q=m.minute_observation([e],s)
    assert q['state']=='MINUTE_WINDOWS_OBSERVED' and q['accepted_events']==1
    assert q['additional_provider_calls']==0 and not q['complete_candle_verified']
    assert set(q['windows'])=={'5','15'}
    assert all(v['bars'][0]['partial'] and v['bars'][0]['observed_volume_native']==10 for v in q['windows'].values())
    assert m.minute_observation([e,e],s)['state']=='MINUTE_OBSERVATION_VALIDATION_FAILED'
    assert m.minute_observation([e],dict(s,calendar_verified=False))['state']=='MINUTE_OBSERVATION_VALIDATION_FAILED'


def test_dec10_recheck_bounded_and_ip_block(monkeypatch):
    n=datetime(2026,12,10,9,15,tzinfo=KST)
    _,e,o=fixture()
    e.update(NOVA_KIWOOM_REMAINING_DATE='2026-12-10',NOVA_KIWOOM_REMAINING_PHASE='intraday')
    calls=[]
    def token(*a):
        calls.append('token');return 'fixture-token'
    monkeypatch.setattr(m,'issue_token',token)
    monkeypatch.setattr(m,'request',lambda *a:dict(state='DEPTH_FIXTURE'))
    monkeypatch.setattr(m,'websocket_sample',lambda *a:dict(state='TRADE_FIXTURE'))
    assert m.run(None,{**o,'ipv4':'wrong'},e,n)['state']=='REGISTERED_IP_MISMATCH'
    assert not calls
    assert m.run(None,o,e,n,lambda *a:False)['state']=='ALREADY_CLAIMED'
    assert not calls
    q=m.run(None,o,e,n,lambda *a:True,lambda *a:'digest')
    assert calls==['token'] and q['token_calls']==1 and q['rest_calls']==1 and q['websocket_connections']==1
    assert q['stored'] and not q['orders_enabled'] and q['results']=={'depth':'DEPTH_FIXTURE','trades':'TRADE_FIXTURE'}


def test_trade_rejection_diagnostics_never_store_untrusted_exception_text():
    assert m.trade_rejection_code(ValueError('SIGNED_VOLUME'))=='SIGNED_VOLUME'
    assert m.trade_rejection_code(ValueError('TRADE_FIELD_CONFLICT'))=='TRADE_FIELD_CONFLICT'
    assert m.trade_rejection_code(ValueError('unexpected fixture secret'))=='OTHER_VALIDATION_FAILURE'
    assert m.trade_rejection_code(KeyError('unexpected fixture secret'))=='OTHER_VALIDATION_FAILURE'


def test_repeat_policy_cooldown_integrity_and_provider_stop():
    import hashlib,json
    from datetime import timedelta
    now=datetime(2026,12,10,14,40,tzinfo=KST)
    report=dict(depth=dict(state='DEPTH_SNAPSHOT_RESEARCH_ONLY'),trades=dict(state='CONNECTED_INSUFFICIENT_VALID_EVENTS',stream_connected=True))
    def prev(r,seconds=60):
        b=json.dumps(r).encode()
        return hashlib.sha256(b).hexdigest(),b,now-timedelta(seconds=seconds)
    assert m.repeat_allowed(prev(report),now)
    assert not m.repeat_allowed(prev(report,59),now)
    assert not m.repeat_allowed(None,now)
    assert not m.repeat_allowed(('bad',prev(report)[1],prev(report)[2]),now)
    assert not m.repeat_allowed(prev(dict(report,depth=dict(state='HTTP_RATE_LIMITED'))),now)
    assert not m.repeat_allowed(prev(dict(report,trades=dict(state='QUERY_OR_VALIDATION_FAILED'))),now)

def test_repeat_attempt_requires_explicit_valid_number_and_admission(monkeypatch):
    n=datetime(2026,12,10,14,40,tzinfo=KST)
    _,e,o=fixture()
    e.update(NOVA_KIWOOM_REMAINING_DATE='2026-12-10',NOVA_KIWOOM_REMAINING_PHASE='intraday')
    def never(*a):raise AssertionError('unexpected provider call')
    monkeypatch.setattr(m,'issue_token',never)
    for raw in ('0','11','02','010','',None):
        assert m.run(None,o,dict(e,NOVA_KIWOOM_REMAINING_ATTEMPT=raw),n)['state']=='ATTEMPT_INVALID'
    for raw in ('2','3','4','5','6','7','8','9','10'):
        q=m.run(None,o,dict(e,NOVA_KIWOOM_REMAINING_ATTEMPT=raw),n,never,never,lambda *a:False,never)
        assert q['state']=='REPEAT_NOT_ADMITTED' and q['token_calls']==0

def test_repeat_uses_distinct_store_and_keeps_fail_closed(monkeypatch):
    n=datetime(2026,12,10,14,40,tzinfo=KST)
    _,e,o=fixture()
    e.update(NOVA_KIWOOM_REMAINING_DATE='2026-12-10',NOVA_KIWOOM_REMAINING_PHASE='intraday',NOVA_KIWOOM_REMAINING_ATTEMPT='2')
    def never(*a):raise AssertionError('legacy path or websocket called')
    monkeypatch.setattr(m,'issue_token',lambda *a:'fixture-token')
    def fail(*a):raise ValueError('HTTP_RATE_LIMITED')
    monkeypatch.setattr(m,'request',fail)
    monkeypatch.setattr(m,'websocket_sample',never)
    def saved(dsn,phase,now,reports,credentials,attempt):
        assert attempt==2 and reports['depth']['state']=='HTTP_RATE_LIMITED'
        return 'repeat-digest'
    q=m.run(None,o,e,n,never,never,lambda *a:a[-1]==2,saved)
    assert q['stored'] and q['digest']=='repeat-digest' and q['attempt']==2
    assert q['websocket_connections']==0 and q['rest_calls']==1 and not q['orders_enabled']


def test_fid_rejection_codes_are_allowlisted():
    for k in ('10','13','15','1314','1315','1316'):
        code='NATIVE_INTEGER_FID_'+k
        assert m.trade_rejection_code(ValueError(code))==code
    assert m.trade_rejection_code(ValueError('NATIVE_DECIMAL_FID_228'))=='NATIVE_DECIMAL_FID_228'
    assert m.trade_rejection_code(ValueError('NATIVE_INTEGER_FID_secret'))=='OTHER_VALIDATION_FAILURE'


def test_repeat_maximum_is_ten_and_daily_stays_one(monkeypatch):
    n,e,o=fixture()
    assert m.MAX_INTRADAY_ATTEMPTS==10
    def never(*a):raise AssertionError('provider called')
    monkeypatch.setattr(m,'issue_token',never)
    assert m.run(None,o,dict(e,NOVA_KIWOOM_REMAINING_ATTEMPT='10'),n)['state']=='ATTEMPT_INVALID'
    n=datetime(2026,12,10,14,40,tzinfo=KST)
    e.update(NOVA_KIWOOM_REMAINING_DATE='2026-12-10',NOVA_KIWOOM_REMAINING_PHASE='intraday',NOVA_KIWOOM_REMAINING_ATTEMPT='10')
    q=m.run(None,o,e,n,never,never,lambda *a:False,never)
    assert q['state']=='REPEAT_NOT_ADMITTED' and q['max_attempts']==10 and q['attempt']==10
