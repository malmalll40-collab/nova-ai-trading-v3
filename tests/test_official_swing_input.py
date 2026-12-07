import pandas as pd
import pytest
from nova_official_swing_input import validate,old_rows,WINDOW
SYMBOL='000660.KS'
DAYS=[x.date().isoformat() for x in pd.bdate_range(end='2026-12-04',periods=WINDOW)]
def rows():
    return [dict(symbol=SYMBOL,day=d,Open=100,High=110,Low=90,Close=100,Volume=1000,shares=1000,delta=0) for d in DAYS]
def test_official_input_contiguous_only():
    frame=validate(rows(),DAYS,SYMBOL)
    assert len(frame)==WINDOW and frame.iloc[-1].Close==100 and list(frame.columns)==['Open','High','Low','Close','Volume']
@pytest.mark.parametrize('field,value',[('shares',2000),('delta',1),('Volume',0),('symbol','005930.KS'),('High',1)])
def test_official_input_rejects_basis_break(field,value):
    r=rows();r[-1][field]=value
    with pytest.raises(ValueError):validate(r,DAYS,SYMBOL)
def test_official_input_rejects_gap():
    with pytest.raises(ValueError):validate(rows()[:-1],DAYS,SYMBOL)

def test_reviewed_krx_closures_are_not_missing_trading_sessions():
    from nova_official_swing_input import session_window
    class Calendar:
        def is_session(self,d):return True
        def previous_session(self,d):return pd.Timestamp(d)-pd.offsets.BDay(1)
    c=Calendar()
    assert session_window(c,'20260720',3)==['20260715','20260716','20260720']
    assert session_window(c,'20260604',3)==['20260601','20260602','20260604']
    with pytest.raises(ValueError,match='TARGET_NOT_SESSION'):session_window(c,'20260717',3)

def test_unreviewed_missing_date_is_still_rejected():
    from nova_official_swing_input import session_window
    class Calendar:
        def is_session(self,d):return True
        def previous_session(self,d):return pd.Timestamp(d)-pd.offsets.BDay(1)
    days=session_window(Calendar(),'20261204')
    labels=[pd.Timestamp(d).date().isoformat() for d in days]
    r=[dict(symbol=SYMBOL,day=d,Open=100,High=110,Low=90,Close=100,Volume=1000,shares=1000,delta=0) for d in labels]
    with pytest.raises(ValueError,match='HISTORY_GAP'):validate(r[:20]+r[21:],labels,SYMBOL)

def test_sensitivity_uses_fixed_history_and_never_authorizes_signals():
    from nova_official_volume_sensitivity import evaluate
    f=validate(rows(),DAYS,SYMBOL)
    before=f.copy(deep=True)
    q=evaluate(f)
    assert q['evaluated_bars']==46 and q['mature_decision_bars']==41
    assert set(q['variants'])=={'1.0','0.95','0.9','0.8'}
    assert q['variants']['1.0']['raw_changes']==q['variants']['1.0']['strict_changes']==0
    assert not q['signal_authorized'] and not q['actual_kis_comparison']
    pd.testing.assert_frame_equal(f,before)

def test_share_change_diagnostic_does_not_waive_gate():
    from nova_official_volume_sensitivity import diagnostics
    r=rows();r[-1]['shares']=2000
    q=diagnostics(r)
    assert q==[dict(day=DAYS[-1],prior_shares=1000,shares=2000,price_chain_matches=True)]
    with pytest.raises(ValueError,match='SHARE_CHANGE'):validate(r,DAYS,SYMBOL)

def test_sensitivity_panel_has_fixed_two_market_scope():
    from nova_official_swing_readback import PANEL
    assert len(PANEL)==len(set(PANEL))==10
    assert sum(x.endswith('.KS') for x in PANEL)==5
    assert sum(x.endswith('.KQ') for x in PANEL)==5
    assert {'000660.KS','005930.KS'}.issubset(PANEL)

def test_pattern_sensitivity_is_prefix_only_and_has_no_financial_authority(monkeypatch):
    import nova_official_volume_sensitivity as m
    from nova_v582_signal_pattern import pattern as actual
    observed=[]
    def checked(history,family):
        observed.append(len(history))
        assert all('next_open' not in row and 'exit_close_t5' not in row for row in history)
        assert [r['date'] for r in history]==sorted({r['date'] for r in history})
        return actual(history,family)
    monkeypatch.setattr(m,'pattern',checked)
    f=validate(rows(),DAYS,SYMBOL)
    q=m.evaluate(f)
    assert len(observed)==27*4 and min(observed)==20 and max(observed)==46
    assert all(v['evaluated']==27 for v in q['pattern_variants'].values())
    assert q['pattern_variants']['1.0']['status_changes']==q['pattern_variants']['1.0']['candidate_changes']==q['pattern_variants']['1.0']['score_changes']==0
    assert not q['pattern_financial_gate_applied'] and not q['signal_authorized']

def test_market_coverage_counts_strict_and_clean_suffix_separately():
    from nova_official_market_coverage import classify,summarize
    days=[x.replace('-','') for x in DAYS]
    bar=(100,110,90,100,1000,1000,0)
    full=dict.fromkeys(days,bar)
    changed=dict(full)
    for d in days[20:]:changed[d]=(100,110,90,100,1000,2000,0)
    assert classify(changed,days)==('SHARE_CHANGE',90,{'SHARE_CHANGE'})
    missing=dict(full);del missing[days[80]]
    assert classify(missing,days)==('HISTORY_GAP',29,{'HISTORY_GAP'})
    q=summarize({('KOSPI','005930'):full,('KOSPI','000660'):changed,('KOSDAQ','123456'):missing},days)
    assert q['KOSPI']['strict_ready']==1 and q['KOSPI']['recent_clean_suffix_at_least']['84']==2
    assert q['KOSDAQ']['strict_ready']==0 and q['KOSDAQ']['recent_clean_suffix_at_least']['65']==0

def test_market_coverage_never_accepts_duplicate_or_invalid_rows():
    from collections import defaultdict
    from nova_official_market_coverage import add,values,FIELDS
    rows=defaultdict(dict)
    add(rows,'KOSPI','005930','20261204',None)
    with pytest.raises(ValueError,match='DUPLICATE_ROW'):add(rows,'KOSPI','005930','20261204',None)
    assert values(dict(zip(FIELDS,[100,110,90,100,0,1000,0]))) is None

def test_nonoverlap_comparison_uses_common_mature_dates_and_fixed_sample():
    from nova_official_market_nonoverlap import replay,sample_keys
    f=validate(rows(),DAYS,SYMBOL)
    q=replay(f)
    assert all(st['eligible_dates']==22 and st['entries']<=4 for m in q.values() for st in m.values())
    h={('KOSPI','005930'):{DAYS[0]:None},('KOSPI','000660'):{DAYS[0]:None},('KOSPI','123456'):{DAYS[-1]:None}}
    assert set(sample_keys(h,DAYS,'KOSPI'))=={('KOSPI','005930'),('KOSPI','000660')}
    assert sample_keys(h,DAYS,'KOSPI')==sample_keys(dict(reversed(list(h.items()))),DAYS,'KOSPI')
