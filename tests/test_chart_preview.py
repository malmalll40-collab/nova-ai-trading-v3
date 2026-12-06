from datetime import datetime
import pandas as pd
from market_sessions import KST
from krx_calendar_verified import get_krx_calendar
from nova_chart_preview import evaluate,diagnostic_fields
NOW=datetime(2026,12,6,16,56,tzinfo=KST)

def fixture():
    cal=get_krx_calendar(NOW.date())
    days=cal.sessions_in_range('2026-10-26','2026-12-04')[-21:]
    frame=pd.DataFrame(dict(Open=100,High=110,Low=90,Close=100,Volume=1000),index=pd.DatetimeIndex(days))
    frame.iloc[-1]=[100,120,90,110,2000]
    integrity=dict(verified=True,signal_hold=False,latest_date='2026-12-04',regular_volume_verified=True,
                   independent_reference_ohlc=dict(Open=100,High=120,Low=90,Close=110,Volume=1900))
    return frame,integrity

def test_weekend_preview_native_series_no_trade_authority():
    frame,integrity=fixture()
    q=evaluate(frame,integrity,NOW)
    assert q['state']=='PREVIEW_ONLY' and q['day']=='2026-12-04'
    assert q['metrics']==dict(return_1d_pct=10.,return_5d_pct=10.,return_20d_pct=10.,prior_20d_high_distance_pct=0.,native_volume_ratio_20d=2.)
    assert q['latest_native_volume_matches_regular'] is False and q['volume_scope_verified'] is False
    assert diagnostic_fields(q)==('PREVIEW_ONLY','2026-12-04','NONE')
    assert diagnostic_fields(dict(state='raw\nsecret',day='raw\nsecret',reason='raw\nsecret'))==('BLOCKED','UNKNOWN','UNKNOWN')
    assert not q['model_executed'] and not q['activation_authorized'] and q['extra_provider_calls']==0

def test_preview_blocks_stale_missing_or_disputed_inputs():
    frame,integrity=fixture()
    for bars,meta in [(frame.iloc[:-1],integrity),(frame.drop(frame.index[4]),integrity),
                      (frame,dict(integrity,signal_hold=True)),(frame,dict(integrity,verified=False)),
                      (frame,dict(integrity,independent_reference_ohlc=dict(integrity['independent_reference_ohlc'],Close=109))),
                      (pd.concat([frame,frame.iloc[-1:]]),integrity)]:
        q=evaluate(bars,meta,NOW);assert q['state']=='BLOCKED' and q['metrics'] is None
    today=datetime(2026,12,4,16,tzinfo=KST)
    assert evaluate(frame,integrity,today)['reason']=='SETTLEMENT_PENDING'
    assert diagnostic_fields(evaluate(frame,integrity,today))==('BLOCKED','2026-12-04','SETTLEMENT_PENDING')

def test_mismatch_diagnostics_do_not_authorize_model(caplog):
    import logging
    frame,integrity=fixture()
    integrity=dict(integrity,session_reconstructed=True,
                   independent_reference_ohlc=dict(integrity['independent_reference_ohlc'],High=121,Close=109))
    with caplog.at_level(logging.INFO,logger='uvicorn.error'):
        q=evaluate(frame,integrity,NOW)
    assert q['state']=='BLOCKED' and q['metrics'] is None
    assert q['reason']=='NATIVE_REGULAR_PRICE_MISMATCH'
    assert q['price_mismatch_fields']==['High','Close']
    assert q['regular_session_reconstructed'] is True
    assert 'fields=High,Close regular_reconstructed=True' in caplog.text
    assert not q['model_executed'] and not q['activation_authorized'] and not q['orders_enabled']
    assert q['extra_provider_calls']==0
    assert diagnostic_fields(q)==('BLOCKED','2026-12-04','NATIVE_REGULAR_PRICE_MISMATCH')


def test_volume_basis_diagnostics_without_extra_calls_or_authority(caplog):
    import logging
    from nova_chart_preview import volume_comparison
    frame,integrity=fixture()
    integrity['minute_coverage']=dict(reason='VERIFIED',closing_cumulative_volume=2000)
    with caplog.at_level(logging.INFO,logger='uvicorn.error'):
        q=evaluate(frame,integrity,NOW)
    assert q['volume_comparison']==dict(minute_vs_native='LOWER',minute_vs_close_cumulative='LOWER',native_vs_close_cumulative='MATCH',krx_comparison='UNAVAILABLE',volume_scope_verified=False,extra_provider_calls=0)
    assert 'minute_vs_native=LOWER minute_vs_close_cumulative=LOWER native_vs_close_cumulative=MATCH' in caplog.text
    assert q['state']=='PREVIEW_ONLY' and q['metrics']['native_volume_ratio_20d']==2.
    assert not q['model_executed'] and not q['orders_enabled'] and not q['volume_scope_verified']
    assert volume_comparison(2000,dict(integrity,archive_reused=True))['minute_vs_close_cumulative']=='UNAVAILABLE'
    for bad in (None,0,-1,'bad',2000.5):
        assert volume_comparison(2000,dict(integrity,minute_coverage=dict(reason='VERIFIED',closing_cumulative_volume=bad)))['native_vs_close_cumulative']=='UNAVAILABLE'
    assert volume_comparison(1900,integrity)['minute_vs_native']=='MATCH'
    assert volume_comparison(1800,integrity)['minute_vs_native']=='HIGHER'
