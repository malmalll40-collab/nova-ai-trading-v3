import pytest
import nova_kiwoom_symbol_chart as m

SYMBOL='247540.KQ'
BASE=dict(symbol=SYMBOL,provider='KIWOOM',research_only=True,signal_authorized=False,orders_enabled=False,provider_calls=0)

def test_no_evidence_all_symbols_no_provider():
    q=m.projection(dict(BASE,state='NO_EVIDENCE'),SYMBOL)
    assert q['symbol']==SYMBOL and q['series']==[] and q['provider_calls']==0
    with pytest.raises(ValueError,match='SCOPE'):m.projection(dict(BASE,state='NO_EVIDENCE'),'000660.KS')

def test_supplement_missing_strength_keeps_real_other_reports():
    reports=dict(strength=dict(state='QUERY_OR_VALIDATION_FAILED'),investor=dict(state='NATIVE_INVESTOR_RESEARCH_ONLY',asof='2026-12-07',net5_native=dict(foreign=1,institution=-2,individual=1)),program=dict(state='QUERY_OR_VALIDATION_FAILED'),daily=dict(state='DAILY_NUMERICAL_RESEARCH_ONLY',asof='2026-12-07',krx_mismatch=['volume'],kis_available=False,kis_mismatch=None))
    q=m.projection(dict(BASE,state='STORED_RESEARCH_ONLY',integrity_verified=True,reports=reports),SYMBOL)
    assert q['state']=='NO_EVIDENCE' and len(q['supplement'])==3
    assert '저장 자료 없음' in q['supplement'][-1]['text']
    assert not q['signal_authorized']

def test_ready_strength_projection_does_not_expose_raw():
    r=dict(state='NATIVE_STRENGTH_RESEARCH_ONLY',symbol=SYMBOL,asof='2026-12-07',sessions=5,series=[dict(day='2026-12-07',native_strength='101',raw='not public')]*5,observed_at='2026-12-08T19:00:00+09:00',latest_native_strength='101',mean5_native_strength='101',change5_native_points='0')
    q=m.projection(dict(BASE,state='STORED_RESEARCH_ONLY',integrity_verified=True,archive_day='2026-12-07',stored_at='2026-12-08T19:00:01+09:00',reports={'strength':r}),SYMBOL)
    assert q['state']=='STORED_RESEARCH_ONLY' and q['series'][0]==dict(day='2026-12-07',native_strength='101')
    assert 'raw' not in str(q) and q['provider_calls']==0
