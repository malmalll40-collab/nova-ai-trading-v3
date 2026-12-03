from datetime import datetime
from zoneinfo import ZoneInfo
import recommendation_freshness as f
import market_scanner as m

KST=ZoneInfo('Asia/Seoul')
def when(day,h,m=0):
    return datetime(2026,12,day,h,m,tzinfo=KST)

def test_current_completed_day_and_publication_are_distinct():
    assert f.targets(when(3,14))=={'calendar_verified':True,'completed':'20261202','krx':'20261202','fsc':'20261202'}
    assert f.targets(when(3,16))=={'calendar_verified':True,'completed':'20261203','krx':'20261202','fsc':'20261202'}
    assert f.targets(when(3,19))=={'calendar_verified':True,'completed':'20261203','krx':'20261203','fsc':'20261202'}
    assert f.targets(when(5,19))['completed']=='20261204'

def test_old_and_future_results_are_held_without_mutation():
    result={'data_date':'20261202','recommendations':[{'signal':'BUY'}],'recommended_count':1,
            'interest_candidates':[{'rank':1}],'signal_pattern_research':{'rows':[{}]}}
    assert f.assess(result,'krx',when(3,16))['state']=='WAIT_PUBLICATION'
    blocked=f.project(result,'krx',when(3,19))
    assert blocked['freshness_guard']['state']=='STALE' and blocked['freshness_guard']['refresh_due']
    assert blocked['recommendations']==[] and blocked['recommended_count']==0 and blocked['interest_candidates']==[]
    assert blocked['signal_pattern_research'] is None and len(result['recommendations'])==1
    assert not f.cache_allowed(result,'krx',when(3,19))
    assert f.project(dict(result,data_date='20261204'),'krx',when(3,19))['freshness_guard']['state']=='DATE_INVALID'

def test_current_data_keeps_original_rank_and_fsc_lag_is_not_current():
    result={'data_date':'20261202','recommendations':[{'signal':'BUY','rank':1}]}
    assert f.project(result,'krx',when(3,14))['recommendations']==result['recommendations']
    assert f.assess(result,'fsc',when(3,19))['state']=='WAIT_PUBLICATION'
    assert f.cache_allowed(result,'krx',when(3,14))
    assert f.auto_source({'KRX_API_KEY':'k','FSC_STOCK_API_KEY':'f'})=='krx'
    assert f.auto_source({'FSC_STOCK_API_KEY':'f'})=='fsc'

def test_calendar_failure_holds_and_archive_unavailable_is_separate(monkeypatch):
    def fail(*args):raise ValueError('unavailable')
    monkeypatch.setattr(f,'get_krx_calendar',fail)
    assert f.assess({'data_date':'20261203'},'krx',when(3,19))['state']=='CALENDAR_UNKNOWN'
    assert f.project({'data_date':'20261203','recommendations':[{}]},'krx',when(3,19))['recommendations']==[]
    assert f.archive_status(when(3,19),dsn='')['affects_recommendation'] is False

def test_stale_market_source_is_blocked_before_deep_analysis():
    class Fake:
        def candidate_dates(self,now):return ['20261203','20261202']
        def fetch_day(self,day,market):
            return [] if day=='20261203' else [dict(symbol='005930.KS',name='a',market='kospi',close=50000,
              volume=100000,turnover_krw=10000000000,market_cap_krw=500000000000,change_pct=2)]
    def forbidden(*args):raise AssertionError('stale scan must not analyze')
    result=m.run_market_scan(market='kospi',api_key='fixture',client=Fake(),analyze=forbidden,
        now=when(3,19),current_guard=True)
    assert result['data_date']=='20261202' and result['freshness_hold'] and result['deep_target']==0
    assert result['recommendations']==[] and result['signal_pattern_research'] is None

def test_historical_reference_has_no_actionable_buy_or_stale_targets():
    day='20261202'
    result={'data_date':day,'recommendations':[{'symbol':'005930.KS','asof':day,'rank':1,'signal':'BUY','reference':50000,'stop':48000,'target':55000}],
            'interest_candidates':[{'symbol':'000660.KS','asof':day,'rank':1}],
            'signal_pattern_research':{'asof':day,'research_only':True,'rows':[]}}
    out=f.project(result,'krx',when(3,19))
    ref=out['historical_reference']
    assert out['freshness_hold'] and not out['freshness_guard']['allow_current_buy']
    assert out['recommendations']==[] and out['signal_pattern_research'] is None
    assert ref['not_actionable'] and ref['basis_day']==day
    assert ref['strict_rows'][0]['signal']=='HOLD' and ref['strict_rows'][0]['not_actionable']
    assert 'stop' not in ref['strict_rows'][0] and 'target' not in ref['strict_rows'][0]
    assert ref['interest_rows'][0]['historical_only'] and ref['pattern']['research_only']
    assert f.project(out,'krx',when(3,20))['historical_reference']==ref
    assert f.project(out,'krx',when(11,19))['historical_reference'] is None
    assert f.project(dict(result,data_date='20261204'),'krx',when(3,19))['historical_reference'] is None

def test_stale_exact_date_search_evaluates_both_profiles_as_reference(monkeypatch):
    import nova_v584_pattern_scan as pattern
    day='20261202'
    class Fake:
        def candidate_dates(self,now):return ['20261203',day]
        def fetch_day(self,d,market):
            return [] if d!=day else [dict(symbol='005930.KS',name='a',market='kospi',close=50000,
              volume=100000,turnover_krw=10000000000,market_cap_krw=500000000000,change_pct=2)]
    seen=[]
    def analyze(symbol,d):
        seen.append((symbol,d));return {'source':'kis'}
    def evaluate(row,detail,d):
        assert detail['scan_expected_asof']==day==d
        return dict(symbol=row['symbol'],name=row['name'],asof=d,signal='BUY',reference=50000,stop=48000,target=55000),None
    def candidate(row,detail,d,expected):
        assert d==expected==day
        return dict(symbol=row['symbol'],name=row['name'],asof=d,score=80,research_only=True,not_actionable=True),None
    monkeypatch.setattr(m,'evaluate_candidate',evaluate)
    monkeypatch.setattr(pattern,'candidate',candidate)
    for profile in ('full','pattern'):
        result=m.run_market_scan(market='kospi',api_key='fixture',client=Fake(),analyze=lambda s:{},
            analyze_asof=analyze,now=when(3,19),current_guard=True,pattern_only=profile=='pattern')
        assert result['freshness_hold'] and result['deep_succeeded']==1
        assert result['recommendations']==[] and result['signal_pattern_research'] is None
        ref=result['historical_reference']
        assert ref['pattern']['rows'][0]['symbol']=='005930.KS'
        assert len(ref['strict_rows'])==int(profile=='full')
    assert seen==[('005930.KS',day)]*2


def test_archive_status_poll_never_waits_for_database(monkeypatch):
    import threading
    started=threading.Event();release=threading.Event();finished=threading.Event()
    calls=[]
    def blocked():
        calls.append(1);started.set()
        try:
            assert release.wait(3)
            return {'state':'CURRENT','latest_day':'20261203','expected_day':'20261203','missing_days':0,'affects_recommendation':False}
        finally:finished.set()
    monkeypatch.setattr(f,'_archive_snapshot',None)
    monkeypatch.setattr(f,'_archive_inflight',False)
    monkeypatch.setattr(f,'_archive_checked',0.)
    monkeypatch.setattr(f,'archive_status',blocked)
    try:
        first=f.cached_archive_status()
        assert first['state']=='CHECKING' and first['refresh_pending']
        assert started.wait(1)
        for _ in range(5):assert f.cached_archive_status()['refresh_pending']
        assert calls==[1]
    finally:
        release.set()
        assert finished.wait(2)
        # Join the exact short-lived worker before monkeypatch teardown.
        for worker in threading.enumerate():
            if worker.name=='nova-archive-status-read':worker.join(2)
    assert f.cached_archive_status()['latest_day']=='20261203'
    assert not f.cached_archive_status()['refresh_pending']
