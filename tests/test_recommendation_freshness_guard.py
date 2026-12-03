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
