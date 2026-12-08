from datetime import datetime,date
import nova_kiwoom_on_demand as m
from krx_publication import KST
NOW=datetime(2026,12,8,19,tzinfo=KST)
DAYS=[date(2026,12,d) for d in (1,2,3,4,7)]
S='247540.KQ'
ENV=dict(NOVA_KIWOOM_ON_DEMAND_ENABLED='1',NOVA_KIWOOM_ON_DEMAND_DATE='2026-12-08',NOVA_ACCESS_TOKEN='fixture',
    KIWOOM_APP_KEY='keyxxx',KIWOOM_APP_SECRET='secretxxx',DATABASE_URL='fixture',NOVA_KIWOOM_REGISTERED_IP='ip')

def test_explicit_date_and_conflicting_pilots():
    assert m.allowed(ENV,NOW)
    for patch in (dict(NOVA_KIWOOM_ON_DEMAND_ENABLED='0'),dict(NOVA_ACCESS_TOKEN=''),dict(NOVA_KIWOOM_REMAINING_DATE='2026-12-08'),dict(NOVA_PROGRAM_CLOUD_ENABLED='1'),dict(NOVA_RENDER_EGRESS_PROBE_DATE='2026-12-08')):
        assert not m.allowed(dict(ENV,**patch),NOW)
    assert not m.allowed(ENV,NOW.replace(day=9))

def test_cache_hit_avoids_ip_and_token(monkeypatch):
    monkeypatch.setattr(m,'sessions',lambda *a:DAYS)
    def forbidden(*a):raise AssertionError('no call')
    q=m.collect(None,ENV,S,NOW,scope=lambda *a:{S:{}},cache=lambda *a:dict(state='STORED_RESEARCH_ONLY',archive_day='2026-12-07',integrity_verified=True,reports={k:{'state':v} for k,v in [('strength','NATIVE_STRENGTH_RESEARCH_ONLY'),('investor','NATIVE_INVESTOR_RESEARCH_ONLY'),('program','PROGRAM_NATIVE_RESEARCH_ONLY'),('daily','DAILY_NUMERICAL_RESEARCH_ONLY')]}),check_ip=forbidden,claim_once=forbidden)
    assert q['state']=='CACHE_HIT' and q['token_calls']==q['quote_calls']==0

def test_wrong_symbol_ip_and_duplicate_fail_before_token(monkeypatch):
    monkeypatch.setattr(m,'sessions',lambda *a:DAYS)
    monkeypatch.setattr(m,'issue_token',lambda *a:(_ for _ in ()).throw(AssertionError('no token')))
    kw=dict(scope=lambda *a:{S:{}},cache=lambda *a:{},clock=lambda:NOW)
    assert m.collect(None,ENV,'000660.KS',NOW,**kw)['state']=='UNKNOWN_SYMBOL'
    assert m.collect(None,ENV,S,NOW,check_ip=lambda *a:{'status':'OBSERVED','ipv4':'wrong','in_reported_ranges':True},**kw)['state']=='REGISTERED_IP_MISMATCH'
    assert m.collect(None,ENV,S,NOW,check_ip=lambda *a:{'status':'OBSERVED','ipv4':'ip','in_reported_ranges':True},claim_once=lambda *a:'ALREADY_CLAIMED',**kw)['state']=='ALREADY_CLAIMED'

def test_failure_category_and_bounded_calls(monkeypatch):
    monkeypatch.setattr(m,'sessions',lambda *a:DAYS)
    monkeypatch.setattr(m,'issue_token',lambda *a:'tokenxxx')
    monkeypatch.setattr(m,'archived_kis',lambda *a:None)
    seen=[];saved=[]
    def capture(s,t,k,sym,*args):
        seen.append(k)
        if k=='program':raise ValueError('NATIVE_ACCOUNTING')
        return dict(state='TEST')
    monkeypatch.setattr(m,'capture',capture)
    q=m.collect(None,ENV,S,NOW,scope=lambda *a:{S:{}},cache=lambda *a:{},
        check_ip=lambda *a:dict(status='OBSERVED',ipv4='ip',in_reported_ranges=True),
        claim_once=lambda *a:'CLAIMED',save_once=lambda *a:saved.append(a[4]) or 'digest',
        clock=lambda:NOW,sleep=lambda *a:None)
    assert q['token_calls']==1 and q['quote_calls']==4 and q['stored']
    assert seen==list(m.KINDS) and saved[0]['program']['reason']=='NATIVE_ACCOUNTING'
    assert not q['signal_authorized'] and not q['orders_enabled']
    assert m.reason(ValueError('secret information'))=='TRANSPORT_OR_VALIDATION_UNKNOWN'

def test_provider_rejection_stops_remaining_requests(monkeypatch):
    monkeypatch.setattr(m,'sessions',lambda *a:DAYS)
    monkeypatch.setattr(m,'issue_token',lambda *a:'tokenxxx')
    monkeypatch.setattr(m,'capture',lambda *a:(_ for _ in ()).throw(ValueError('HTTP_REJECTED')))
    q=m.collect(None,ENV,S,NOW,scope=lambda *a:{S:{}},cache=lambda *a:{},
        check_ip=lambda *a:dict(status='OBSERVED',ipv4='ip',in_reported_ranges=True),
        claim_once=lambda *a:'CLAIMED',save_once=lambda *a:'digest',clock=lambda:NOW,sleep=lambda *a:None)
    assert q['quote_calls']==1 and q['results']['investor']['reason']=='SKIPPED_AFTER_FAILURE'

def test_partial_cache_never_counts_as_complete(monkeypatch):
    monkeypatch.setattr(m,'sessions',lambda *a:DAYS)
    cached=dict(state='STORED_RESEARCH_ONLY',archive_day='2026-12-07',integrity_verified=True,reports={'program':{'state':'QUERY_OR_VALIDATION_FAILED'}})
    assert not m.complete_cache(cached,DAYS[-1])
    q=m.collect(None,ENV,S,NOW,scope=lambda *a:{S:{}},cache=lambda *a:cached,clock=lambda:NOW,
        check_ip=lambda *a:dict(status='OBSERVED',ipv4='ip',in_reported_ranges=True),claim_once=lambda *a:'ALREADY_CLAIMED')
    assert q['state']=='ALREADY_CLAIMED' and q['token_calls']==0
