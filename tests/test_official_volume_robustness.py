import pandas as pd
import nova_official_volume_robustness as m

def test_mask_checks_all_stress_cases_and_uses_completed_prefix(monkeypatch):
    f=pd.DataFrame({'vol_ratio':[1.]*80,'Close':[100.]*80})
    seen=[]
    def decide(v,cfg):
        seen.append((len(v),float(v.iloc[-1].vol_ratio)))
        return type('D',(),{'signal':'BUY'})()
    monkeypatch.setattr(m,'decide',decide)
    monkeypatch.setattr(m,'quality_gate',lambda v,cfg,raw_signal:dict(strict_signal='BUY' if v.iloc[-1].vol_ratio>=1 else 'HOLD'))
    assert m.candidate_masks(f,69,None)==(True,False)
    assert [n for n,_ in seen]==[70]*3
    assert [v for _,v in seen]==list(m.FACTORS)
    assert f.vol_ratio.eq(1).all()

def test_replay_counts_withheld_winners_and_no_overlapping_trades(monkeypatch):
    f=pd.DataFrame({'Close':[100.]*110})
    monkeypatch.setattr(m,'feature_frame',lambda f,mode:f)
    monkeypatch.setattr(m,'candidate_masks',lambda f,i,cfg:(True,i%2==0))
    monkeypatch.setattr(m,'outcome',lambda f,i,cfg:(4.,-1.) if i%2 else (-1.,-6.))
    q=m.replay(f)
    o=q['opportunities'];b=q['trades']['baseline'];r=q['trades']['robust']
    assert o['withheld_clean']>0 and o['robust_clean']==0
    assert o['robust_buy']<=o['baseline_buy']
    assert b['entries']<o['baseline_buy'] and r['entries']<o['robust_buy']
    assert r['clean_wins']==0 and r['adverse']==r['entries']

def test_summary_keeps_strict_exclusions_and_no_promotion(monkeypatch):
    days=['20261124','20261125']
    row=(100,110,90,100,1000,1000,0)
    history={'005930.KS':dict(zip(days,(row,row))),'000660.KS':{days[0]:row}}
    monkeypatch.setattr(m,'replay',lambda f:dict(opportunities={'evaluated':1},trades={k:m.empty() for k in m.METHODS}))
    q=m.summarize(history,days,list(history))
    a=q['markets']['KOSPI']
    assert a['ready']==1 and a['excluded']=={'HISTORY_GAP':1}
    assert a['trades']['robust']['mean_net_pct'] is None
    assert not q['signal_authorized'] and not q['orders_enabled']


def test_observed_gap_scenarios_preserve_baseline_and_disclaim_correction(monkeypatch):
    import pytest
    assert m.OBSERVED_FACTORS[0]==1.
    assert m.OBSERVED_FACTORS[1]==.78
    assert m.OBSERVED_FACTORS[-1]==pytest.approx(1/.78)
    assert .78<1-.2119
    seen=[]
    def summarize(history,days,symbols,*,factors):
        seen.append(factors)
        return dict(signal_authorized=False,orders_enabled=False,actual_broker_replay=False)
    monkeypatch.setattr(m,'summarize',summarize)
    q=m.observed_envelope({},[],[])
    assert seen==[m.OBSERVED_FACTORS]
    assert q['evidence']['stock_session_pairs']==56
    assert not q['sample_representative'] and not q['scope_cause_verified']
    assert not q['automatic_volume_correction'] and not q['signal_authorized']
    assert q['uniform_scale_cancels_in_ratio']


def test_attribution_exclusive_primary_reasons():
    from types import SimpleNamespace
    import pytest
    for raw,veto,strict,expected in [
        ('BUY',False,'BUY','CAPTURED'),('HOLD',True,'HOLD','RISK_VETO'),
        ('SELL',False,'SELL','RAW_SELL'),('HOLD',False,'HOLD','RAW_HOLD'),
        ('BUY',False,'HOLD','STRICT_GATE_REJECTED')]:
        assert m.attribution_bucket(SimpleNamespace(signal=raw,risk_veto=veto),dict(strict_signal=strict))==expected
    with pytest.raises(ValueError,match='INCONSISTENT_BUY'):
        m.attribution_bucket(SimpleNamespace(signal='HOLD',risk_veto=False),dict(strict_signal='BUY'))

def test_missed_upside_counts_reconcile_and_reject_mismatch(monkeypatch):
    import pytest
    days=['20261124','20261125']
    row=(100,110,90,100,1000,1000,0)
    history={'005930.KS':dict(zip(days,(row,row)))}
    monkeypatch.setattr(m,'missed_upside',lambda f:dict(counts=dict(evaluated=5,strict_buy=2,clean_winners=3),
        primary_reasons=dict(CAPTURED=1,RAW_HOLD=2),failed_gate_flags={},price_context={'QUIET_clean':3,'QUIET_captured':1}))
    base={'markets':{'KOSPI':dict(ready=1,opportunities=dict(evaluated=5,baseline_buy=2,clean_winners=3,baseline_clean=1)),
                     'KOSDAQ':dict(ready=0,opportunities={})}}
    q=m.summarize_missed(history,days,list(history),baseline_report=base)
    assert q['same_baseline_reconciled'] and not q['signal_authorized']
    assert q['markets']['KOSPI']['primary_reasons']['RAW_HOLD']==2
    base['markets']['KOSPI']['opportunities']['baseline_clean']=2
    with pytest.raises(ValueError,match='ATTRIBUTION_RECONCILIATION'):
        m.summarize_missed(history,days,list(history),baseline_report=base)


def test_recovery_candidates_keep_risk_veto_and_prior_high_boundary():
    from types import SimpleNamespace
    f=pd.DataFrame(dict(Close=[100.]*65,High=[102.]*59+[100.5]*5+[104.],
                        Low=[98.]*59+[99.5]*5+[101.],atr=[3.]*65,
                        ret5=[0.]*65,ret20=[0.]*65,rsi=[50.]*65,
                        ema20=[100.]*65,macd=[0.]*64+[1.],macd_s=[0.]*65))
    f.loc[64,'Close']=103.
    d=SimpleNamespace(signal='HOLD',risk_veto=False)
    assert m.recovery_candidate(f,d,'HOLD')=='quiet'
    f.loc[64,'ret5']=-.04
    assert m.recovery_candidate(f,d,'HOLD')=='rebound'
    d.risk_veto=True
    assert m.recovery_candidate(f,d,'HOLD') is None
    d.risk_veto=False
    assert m.recovery_candidate(f,d,'BUY') is None
    f.loc[63,'High']=103.
    assert m.recovery_candidate(f,d,'HOLD') is None

def test_recovery_summary_reconciles_disjoint_opportunities(monkeypatch):
    import pytest
    days=['20261124','20261125'];row=(100,110,90,100,1000,1000,0)
    history={'005930.KS':dict(zip(days,(row,row)))}
    op=dict(evaluated=8,clean_winners=3,baseline_buy=2,baseline_clean=1,
            quiet_buy=1,quiet_clean=1,rebound_buy=1,rebound_clean=0,combined_buy=4,combined_clean=2)
    monkeypatch.setattr(m,'recovery_replay',lambda f:dict(opportunities=op,trades={k:m.empty() for k in m.RECOVERY_METHODS}))
    b={'markets':{'KOSPI':dict(ready=1,opportunities=dict(evaluated=8,clean_winners=3,baseline_buy=2,baseline_clean=1)),
                  'KOSDAQ':dict(ready=0,opportunities={})}}
    q=m.summarize_recovery(history,days,list(history),baseline_report=b)
    assert q['markets']['KOSPI']['opportunities']['combined_clean']==2
    assert not q['signal_authorized'] and not q['independent_holdout']
    op['combined_clean']=3
    with pytest.raises(ValueError,match='RECOVERY_OVERLAP'):
        m.summarize_recovery(history,days,list(history),baseline_report=b)
