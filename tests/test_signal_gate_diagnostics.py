import pytest
from nova_signal_gate_diagnostics import gate,diagnose

def test_market_gate_blocks_recovery_below_long_average():
    v=[200.]*30+[100.]*20+[110.]
    q=gate(v)
    assert not q['passed'] and 'MA20_BELOW_MA50' in q['reasons']

def test_gate_trend_and_invalid_history():
    assert gate(list(range(100,151)))['passed']
    with pytest.raises(ValueError,match='INDEX_HISTORY'):gate([1.]*50)
    with pytest.raises(ValueError,match='INDEX_HISTORY'):gate([1.]*50+[float('nan')])

def test_diagnostic_excludes_decision_day_and_missing_market():
    days=[str(i).zfill(8) for i in range(52)]
    v={(d,'KOSPI'):float(i+100) for i,d in enumerate(days[:-1])}
    v[(days[-1],'KOSPI')]=1.
    q=diagnose(days,[days[-1]],v)
    row=q['days'][0]
    assert row['prior_day']==days[-2] and row['markets']['KOSPI']['passed']
    assert 'KOSDAQ' not in row['markets'] and not q['raw_daily_payload_reverified']
    del v[(days[5],'KOSPI')]
    assert diagnose(days,[days[-1]],v)['days']==[]
