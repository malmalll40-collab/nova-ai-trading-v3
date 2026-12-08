from types import SimpleNamespace
import pandas as pd
import pytest
import nova_recovery_context as m
import nova_official_volume_robustness as recovery

def fixture(monkeypatch):
    days=pd.bdate_range('2024-01-01',periods=100).strftime('%Y%m%d').tolist()
    symbol='005930.KS'
    rows={d:(100,106,99,105,1000,10000,0) for d in days}
    monkeypatch.setattr(m,'breadth',lambda *a:{'.KS':{d:(20,10) for d in days}})
    audit=m.ContextAudit({symbol:rows},days,[symbol])
    return audit,symbol

def test_context_matched_recovery_and_boundary(monkeypatch):
    audit,s=fixture(monkeypatch)
    i=audit.days.index(audit.bounds[0]['last_day'])
    cb=audit.observer(s)
    d=SimpleNamespace(signal='HOLD',risk_veto=False)
    masks=dict(baseline=False,quiet=True,rebound=False,combined=True)
    cb(i,list(range(i+1)),d,dict(strict_signal='HOLD'),masks,4.,-1.)
    q=audit.report({'markets':{'KOSPI':{'opportunities':dict(evaluated=1,clean_winners=1,quiet_buy=1,quiet_clean=1,combined_buy=1,combined_clean=1)},'KOSDAQ':{'opportunities':{}}}})
    st=next(x['counts'] for x in q['markets']['KOSPI'] if x['counts'])
    assert st['clean_reason_RAW_HOLD']==1 and st['quiet_clean']==1
    assert st['boundary_crossing']==1 and st['quiet_within_block_clean']==0
    assert not q['independent_holdout'] and not q['signal_authorized']
    with pytest.raises(ValueError,match='CONTEXT_DECISION'):
        cb(i,list(range(i+1)),d,dict(strict_signal='HOLD'),masks,4.,-1.)

def test_context_blocks_veto_and_inconsistent_counts(monkeypatch):
    audit,s=fixture(monkeypatch);i=min(audit.days.index(x) for x in audit.lookup)
    d=SimpleNamespace(signal='SELL',risk_veto=True)
    with pytest.raises(ValueError,match='CONTEXT_MASKS'):
        audit.observer(s)(i,list(range(i+1)),d,dict(strict_signal='SELL'),dict(baseline=False,quiet=True,rebound=False,combined=True),4.,-1.)
    with pytest.raises(ValueError,match='CONTEXT_BASELINE_RECONCILIATION'):
        audit.report({'markets':{'KOSPI':{'opportunities':{'evaluated':1}},'KOSDAQ':{'opportunities':{}}}})

def test_recovery_replay_observer_receives_same_completed_prefix(monkeypatch):
    f=pd.DataFrame({'Close':[100.]*110})
    monkeypatch.setattr(recovery,'feature_frame',lambda f,mode:f)
    monkeypatch.setattr(recovery,'decide',lambda *a:SimpleNamespace(signal='HOLD',risk_veto=False))
    monkeypatch.setattr(recovery,'quality_gate',lambda *a,**k:dict(strict_signal='HOLD'))
    monkeypatch.setattr(recovery,'recovery_candidate',lambda *a:'quiet')
    monkeypatch.setattr(recovery,'outcome',lambda *a:(4.,-1.))
    seen=[]
    q=recovery.recovery_replay(f,observe=lambda i,v,d,q,masks,net,mae:seen.append((i,len(v),masks['quiet'],net,mae)))
    assert len(seen)==q['opportunities']['evaluated']>0
    assert all(n==i+1 and flag and net==4 and mae==-1 for i,n,flag,net,mae in seen)
