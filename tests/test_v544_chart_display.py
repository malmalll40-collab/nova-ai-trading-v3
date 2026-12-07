from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import pytest
from fastapi.testclient import TestClient
import server
import chart_display as display
import daily_settlement_guard as guard
from tests.test_v534_regular_reconstruction import frame, RAW, REG
from tests.test_v532_daily_settlement import FakeBroker
KST=ZoneInfo('Asia/Seoul')
SCHEDULE={'calendar_verified':True,'is_open':True,'open_kst':'09:00','close_kst':'15:30'}

def moment(h=10,m=0):return datetime(2026,11,25,h,m,tzinfo=KST)

def frames():
    prior=frame(RAW);today=prior.iloc[-1:].copy();today.index=pd.DatetimeIndex(['2026-11-25']);today['Close']=190000.
    return prior,pd.concat([prior,today])

@pytest.mark.parametrize('hour,minute',[(9,0),(10,0),(15,29),(15,30),(17,59)])
def test_restore_today_chart_only(hour,minute):
    prior,raw=frames();before=raw.copy();completed=prior.copy();completed.iloc[-1]=pd.Series(REG)
    out,meta=display.display_daily(raw,completed,moment(hour,minute),schedule=SCHEDULE)
    assert meta['status']=='PROVISIONAL' and meta['analysis_excluded']
    assert out.index[-1].date().isoformat()=='2026-11-25' and out.iloc[-1].Close==190000
    assert out.iloc[-2].Close==REG['Close']
    pd.testing.assert_frame_equal(raw,before);pd.testing.assert_frame_equal(out.iloc[:-1],completed,check_freq=False)

@pytest.mark.parametrize('h,m',[(8,59),(18,0),(22,0)])
def test_outside_provisional_window(h,m):
    prior,raw=frames();out,meta=display.display_daily(raw,prior,moment(h,m),schedule=SCHEDULE)
    assert meta['status']=='NOT_AVAILABLE';pd.testing.assert_frame_equal(out,prior)

@pytest.mark.parametrize('field,value',[('Volume',0),('Volume',float('nan')),('Low',-1),('High',1),('Close',float('inf'))])
def test_invalid_native_bar_not_restored(field,value):
    prior,raw=frames();raw.loc[raw.index[-1],field]=value
    out,meta=display.display_daily(raw,prior,moment(),schedule=SCHEDULE)
    assert meta['status']=='NOT_AVAILABLE';pd.testing.assert_frame_equal(out,prior)

@pytest.mark.parametrize('schedule',[{'calendar_verified':True,'is_open':False,'open_kst':None,'close_kst':None}, {**SCHEDULE,'open_kst':'11:00'}])
def test_calendar_unknown_holiday_or_before_special_open(schedule):
    prior,raw=frames();out,meta=display.display_daily(raw,prior,moment(),schedule=schedule)
    assert meta['status']=='NOT_AVAILABLE';pd.testing.assert_frame_equal(out,prior)


def test_never_restore_previous_quarantine_or_duplicate_today():
    prior,raw=frames();safe=prior.iloc[:-1];out,_=display.display_daily(raw,safe,moment(),schedule=SCHEDULE)
    assert prior.index[-1] not in out.index
    out,meta=display.display_daily(raw,raw,moment(),schedule=SCHEDULE)
    assert meta['status']=='NOT_AVAILABLE';pd.testing.assert_frame_equal(out,raw)
    out,meta=display.display_daily(prior,safe,moment(),schedule=SCHEDULE)
    assert meta['status']=='NOT_AVAILABLE';pd.testing.assert_frame_equal(out,safe)

@pytest.mark.parametrize('hour,expected',[(8,False),(10,True),(16,True),(18,False)])
def test_history_api_provisional_separate_from_verified_guard(monkeypatch,hour,expected):
    prior,raw=frames();completed=prior.copy();completed.iloc[-1]=pd.Series(REG)
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return moment(hour)
    monkeypatch.setattr(server,'datetime',Clock)
    monkeypatch.setattr(server,'krx_session',lambda *_:SCHEDULE)
    monkeypatch.setattr(server,'fetch_kis_native_period',lambda *_:raw)
    monkeypatch.setattr(guard,'verify_latest_kis_daily',lambda *a,**kw:(completed,{'verified':True,'signal_hold':False,'latest_date':'2026-11-24'}))
    monkeypatch.setenv('KIS_APP_KEY','test');monkeypatch.setenv('KIS_APP_SECRET','test');monkeypatch.delenv('NOVA_ACCESS_TOKEN',raising=False)
    monkeypatch.setattr('data_sources.KIS',lambda *a:object())
    monkeypatch.setattr(server,'_payload',lambda *a,**kw:pytest.fail('analysis engine touched'))
    server.CACHE.clear();server.RATE.clear()
    r=TestClient(server.app).get('/api/chart/history?symbol=005930.KS&timeframe=1d');assert r.status_code==200,r.text
    j=r.json();assert j['last_completed_daily']=='2026-11-24';assert j['chart']['dates'][-1]==('2026-11-25' if expected else '2026-11-24');assert j['partial_last']==expected
    assert j['daily_integrity']['latest_date']=='2026-11-24'
    assert j['chart']['close'][-1]==(190000 if expected else REG['Close'])
    server.CACHE.clear();server.RATE.clear()


def unavailable_report(day='2026-11-25'):
    return dict(state='UNVERIFIED',verified=False,signal_hold=True,latest_date=day,rejected_date=day,independent_reference_ohlc=None,errors=['KIS_REGULAR_COVERAGE_INCOMPLETE'],minute_coverage={'reason':'COVERAGE_MISSING'})


def test_completed_unverified_native_bar_is_display_only_on_following_day():
    prior,raw=frames();before=raw.copy()
    out,meta=display.display_daily(raw,prior,datetime(2026,11,26,2,tzinfo=KST),integrity=unavailable_report())
    assert meta['status']=='UNVERIFIED_COMPLETED' and meta['analysis_excluded'] and not meta['regular_volume_verified']
    assert out.index[-1]==raw.index[-1] and out.iloc[-1].Close==190000
    pd.testing.assert_frame_equal(raw,before);pd.testing.assert_frame_equal(out.iloc[:-1],prior,check_freq=False)


def test_completed_preview_refuses_conflicts_invalid_bars_wrong_date_and_gap():
    prior,raw=frames();now=datetime(2026,11,26,2,tzinfo=KST)
    for bad in [dict(unavailable_report(),state='PRICE_CONFLICT'),dict(unavailable_report(),minute_coverage={'reason':'CONFLICTING_DUPLICATE'}),unavailable_report('2026-11-24'),dict(unavailable_report(),errors=[])]:
        out,meta=display.display_daily(raw,prior,now,integrity=bad)
        assert meta['status']=='NOT_AVAILABLE'
        pd.testing.assert_frame_equal(out,prior)
    bad_raw=raw.copy();bad_raw.loc[bad_raw.index[-1],'Volume']=0
    assert display.display_daily(bad_raw,prior,now,integrity=unavailable_report())[1]['status']=='NOT_AVAILABLE'
    assert display.display_daily(raw,prior,datetime(2026,11,27,2,tzinfo=KST),integrity=unavailable_report())[1]['status']=='NOT_AVAILABLE'


def test_history_api_exposes_unverified_bar_without_releasing_analysis_guard(monkeypatch):
    prior,raw=frames()
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return datetime(2026,11,26,2,tzinfo=KST)
    monkeypatch.setattr(server,'datetime',Clock)
    monkeypatch.setattr(server,'fetch_kis_native_period',lambda *_:raw)
    monkeypatch.setattr(guard,'verify_latest_kis_daily',lambda *a,**kw:(prior,unavailable_report()))
    monkeypatch.setenv('KIS_APP_KEY','test');monkeypatch.setenv('KIS_APP_SECRET','test');monkeypatch.delenv('NOVA_ACCESS_TOKEN',raising=False)
    monkeypatch.setattr('data_sources.KIS',lambda *a:object())
    monkeypatch.setattr(server,'_payload',lambda *a,**kw:pytest.fail('analysis engine touched'))
    server.CACHE.clear();server.RATE.clear()
    try:
        r=TestClient(server.app).get('/api/chart/history?symbol=000660.KS&timeframe=1d')
        assert r.status_code==200,r.text
        j=r.json()
        assert j['display_current_daily']['status']=='UNVERIFIED_COMPLETED'
        assert j['last_completed_daily']=='2026-11-24' and j['chart']['dates'][-1]=='2026-11-25'
        assert j['chart']['partial'][-1] is True and j['chart']['display_only'][-1] is True
        assert j['daily_integrity']['signal_hold'] is True and j['kis_chart_preview']['state']=='BLOCKED'
    finally:
        server.CACHE.clear();server.RATE.clear()

def test_independent_daily_chart_restores_both_days_without_minute_queries():
    prior,raw=frames()
    result,report,meta,last,flags=display.independent_daily_chart(raw,moment(),'005930.KS',schedule=SCHEDULE,reference=lambda *_:dict(prior.iloc[-1]))
    assert list(result.index)==list(raw.index) and flags[-2:]==[True,True]
    assert report['official_ohlc_comparison']=='MATCH' and report['minute_queries']==0
    assert report['signal_hold'] and not report['verified']
    assert meta['status']=='PROVISIONAL' and meta['analysis_excluded']

def test_independent_daily_chart_conflict_quarantines_prior_but_displays_today():
    prior,raw=frames()
    out,report,meta,last,flags=display.independent_daily_chart(raw,moment(),'005930.KS',schedule=SCHEDULE,reference=lambda *_:dict(prior.iloc[-1],Close=1))
    assert prior.index[-1] not in out.index and out.index[-1]==raw.index[-1]
    assert report['official_ohlc_comparison']=='CONFLICT' and flags[-1]

def test_independent_history_route_never_invokes_minute_guard(monkeypatch):
    prior,raw=frames()
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return moment()
    monkeypatch.setattr(server,'datetime',Clock)
    monkeypatch.setattr(server,'krx_session',lambda *_:SCHEDULE)
    monkeypatch.setattr(server,'fetch_kis_native_period',lambda *_:raw)
    monkeypatch.setattr(guard,'verify_latest_kis_daily',lambda *a,**k:pytest.fail('minute guard invoked'))
    monkeypatch.setattr('nova_official_chart_reference.reference',lambda *_:dict(prior.iloc[-1]))
    monkeypatch.setenv('NOVA_DAILY_CHART_NO_MINUTES','1')
    monkeypatch.setenv('KIS_APP_KEY','test');monkeypatch.setenv('KIS_APP_SECRET','test')
    monkeypatch.delenv('NOVA_ACCESS_TOKEN',raising=False)
    server.CACHE.clear();server.RATE.clear()
    try:
        r=TestClient(server.app).get('/api/chart/history?symbol=005930.KS&timeframe=1d')
        assert r.status_code==200,r.text
        j=r.json()
        assert j['chart']['dates'][-2:]==['2026-11-24','2026-11-25']
        assert j['chart']['display_only'][-2:]==[True,True] and j['daily_integrity']['signal_hold']
        assert j['daily_integrity']['minute_queries']==0
    finally:server.CACHE.clear();server.RATE.clear()
