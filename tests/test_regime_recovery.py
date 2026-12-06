import pandas as pd
from research_energy_pro.regime_recovery import select,assess

def test_recovery_selection_uses_confirmation_not_future_outcomes():
    q=pd.DataFrame([dict(day='20251201',market='KOSPI',code=str(i),regime='DOWN',risk_gate=True,atr_pct=.03,vol_ratio=1.2,relative20=.05,ret5=-.05,ret1=ret,rsi=45,close_position=.8,compression=.8,breakout20=True,turnover_log=10-i,net_pct=out) for i,(ret,out) in enumerate([(-.02,100),(.01,-5),(.02,2),(.03,99)])])
    assert select(q,'down_confirmed_reversal').code.tolist()==['1','2']
    q.net_pct=-q.net_pct
    assert select(q,'down_confirmed_reversal').code.tolist()==['1','2']
    q.regime='SIDEWAYS';q.ret5=.02
    assert select(q,'sideways_compression_breakout').code.tolist()==['0','1']

def test_recovery_scope_unknown_and_purged_boundary():
    days=['20251222','20251223','20251224','20251226','20251229','20251230','20260102','20260105','20260106','20260107','20260108','20260109']
    f=pd.DataFrame([dict(day=d,market='KOSPI',code='000001',risk_gate=True,atr_pct=.03,vol_ratio=1.2,relative20=.05,ret5=-.05,ret1=.02,rsi=45,close_position=.8,compression=.8,breakout20=False,turnover_log=10.,core=False,stock_gate=False) for d in days])
    r=pd.DataFrame([dict(day=d,market=m,regime='DOWN') for d in days for m in ('KOSPI','KOSDAQ')])
    p=pd.DataFrame([dict(day=days[0],market='KOSPI',code='000001',net_pct=1.,stress_pct=.7,mae_pct=-1.)])
    x=assess(f,p,r,days)['results']['down_confirmed_reversal']
    assert x['periods']['earlier']['calendar_sessions']==1
    assert x['periods']['later_reviewed']['calendar_sessions']==1
    assert x['periods']['full']['candidate']['known']==1 and x['periods']['full']['candidate']['unknown']==6
    assert x['state']=='HOLD'
