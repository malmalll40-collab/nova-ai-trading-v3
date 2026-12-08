from types import SimpleNamespace
import pandas as pd
import pytest
import nova_recovery_segments as m
import nova_official_volume_robustness as r

def test_recovery_explicit_start_never_changes_default(monkeypatch):
    f=pd.DataFrame({'Close':[100.]*200})
    monkeypatch.setattr(r,'feature_frame',lambda f,mode:f)
    monkeypatch.setattr(r,'decide',lambda *a:SimpleNamespace(signal='HOLD',risk_veto=False))
    monkeypatch.setattr(r,'quality_gate',lambda *a,**k:dict(strict_signal='HOLD'))
    monkeypatch.setattr(r,'recovery_candidate',lambda *a:None)
    monkeypatch.setattr(r,'outcome',lambda *a:(4.,-1.))
    q=r.recovery_replay(f)
    assert q==r.recovery_replay(f,decision_start=140)
    assert r.recovery_replay(f,decision_start=180)['opportunities']['evaluated']==15
    with pytest.raises(ValueError,match='DECISION_START'):
        r.recovery_replay(f,decision_start=-1)

def setup(monkeypatch):
    days=pd.bdate_range('2024-01-01',periods=100).strftime('%Y%m%d').tolist()
    symbol='005930.KS'
    row=(100,106,99,105,1000,10000,0)
    history={symbol:{d:row for d in days if d!=days[50]}}
    monkeypatch.setattr(m,'WARMUP',3)
    monkeypatch.setattr(m,'classify',lambda *a:('HISTORY_GAP',0,[]))
    seen=[]
    def replay(f,*,decision_start):
        seen.append((f.index[0].strftime('%Y%m%d'),len(f),decision_start))
        n=len(f)-5-decision_start
        return dict(opportunities=dict(evaluated=n,clean_winners=n),trades={k:r.empty() for k in r.RECOVERY_METHODS})
    monkeypatch.setattr(m,'recovery_replay',replay)
    def ref(n):
        return dict(eligible=n,clean_opportunities=n,buys=0,clean_captured=0,entries=0,wins=0,clean_wins=0,adverse=0)
    seg={'markets':{market:{'cohorts':{'full_history_ready':ref(0),'recovered_segments':ref(25 if market=='KOSPI' else 0)}} for market in ('KOSPI','KOSDAQ')}}
    empty_trades={k:dict(entries=0,wins=0,clean_wins=0,adverse=0,mean_net_pct=None,hit_pct=None,clean_precision_pct=None) for k in r.RECOVERY_METHODS}
    prior={'markets':{market:dict(ready=0,opportunities={},trades=empty_trades) for market in ('KOSPI','KOSDAQ')}}
    return history,days,[symbol],seg,prior,seen

def test_segments_keep_global_cutoff_and_do_not_bridge_gap(monkeypatch):
    history,days,symbols,seg,prior,seen=setup(monkeypatch)
    q=m.compare(history,days,symbols,segment_report=seg,recovery_report=prior)
    assert seen==[(days[51],49,19)]
    assert q['markets']['KOSPI']['recovered_segments']['coverage']['eligible_symbols']==1
    assert not q['signal_authorized'] and not q['independent_holdout']

def test_segments_reject_baseline_mismatch(monkeypatch):
    history,days,symbols,seg,prior,seen=setup(monkeypatch)
    seg['markets']['KOSPI']['cohorts']['recovered_segments']['eligible']=26
    with pytest.raises(ValueError,match='SEGMENT_OPPORTUNITY_RECONCILIATION'):
        m.compare(history,days,symbols,segment_report=seg,recovery_report=prior)
