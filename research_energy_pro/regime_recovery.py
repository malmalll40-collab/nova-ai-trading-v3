"""Fixed exploratory reversal and compression breakout; no live activation."""
import numpy as np
import pandas as pd
from nova_aae_paired_block import interval,BLOCKS

RULES=('down_confirmed_reversal','sideways_compression_breakout')
SPLIT='20260101'
PARAMS=dict(atr_max=.04,volume_min=1.1,reversal_rsi_min=35,reversal_rsi_max=60,close_position_min=.65,compression_max=1.)

def select(pool,rule):
    # This function sees only decision-time features, never outcome labels.
    p=PARAMS
    if rule not in RULES:raise ValueError('rule')
    common=pool.risk_gate & pool.atr_pct.le(p['atr_max']) & pool.vol_ratio.ge(p['volume_min']) & pool.relative20.gt(0)
    if rule==RULES[0]:
        ok=common & pool.regime.eq('DOWN') & pool.ret5.lt(0) & pool.ret1.gt(0) & pool.rsi.between(p['reversal_rsi_min'],p['reversal_rsi_max']) & pool.close_position.ge(p['close_position_min'])
    else:
        ok=common & pool.regime.eq('SIDEWAYS') & pool.compression.lt(p['compression_max']) & pool.ret5.gt(0) & pool.breakout20
    return pool.loc[ok].sort_values(['day','market','turnover_log','code'],ascending=[True,True,False,True]).groupby(['day','market'],sort=False).head(2)

def assess(features,panel,regimes,days):
    from research_energy_pro.regime_gate_diagnostic import aggregate
    if days!=sorted(set(days)) or len(days)<6:raise ValueError('calendar')
    if features.duplicated(['day','code']).any() or panel.duplicated(['day','code']).any() or regimes.duplicated(['day','market']).any():raise ValueError('duplicate')
    if len(regimes)!=2*len(days) or set(regimes.day)!=set(days) or not regimes.groupby('day').market.nunique().eq(2).all():raise ValueError('regime coverage')
    mature=days[:-5]
    # Exclude the five earlier decision sessions whose outcomes could cross the split.
    split=next((i for i,d in enumerate(days) if d>=SPLIT),len(days))
    early=[d for d in mature if days.index(d)+5<split]
    late=[d for d in mature if d>=SPLIT]
    q=features[features.day.isin(mature)].merge(regimes,on=['day','market'],how='inner',validate='many_to_one')
    pool=q.sort_values(['day','market','turnover_log','code'],ascending=[True,True,False,True]).groupby(['day','market'],sort=False).head(300)
    result={}
    for rule,g in zip(RULES,('DOWN','SIDEWAYS')):
        selected=select(pool,rule)
        same=pool[pool.regime.eq(g)]
        base=same[same.core & same.atr_pct.le(.04)].groupby(['day','market'],sort=False).head(2)
        no_gate=same[same.stock_gate & same.atr_pct.le(.04)].groupby(['day','market'],sort=False).head(2)
        def outcomes(x):
            a=x[['day','code','market']].merge(panel,on=['day','code','market'],how='left',validate='one_to_one')
            valid=np.isfinite(a[['net_pct','stress_pct','mae_pct']]).all(axis=1)
            a.loc[~valid,['net_pct','stress_pct','mae_pct']]=np.nan
            return a
        a,b,c=map(outcomes,(selected,base,no_gate))
        parts={}
        for label,scope in [('full',mature),('earlier',early),('later_reviewed',late)]:
            opp=regimes[regimes.day.isin(scope)&regimes.regime.eq(g)]
            n=len(opp)
            z=[t[t.day.isin(scope)] for t in (a,b,c)]
            metrics={k:aggregate(t,n) for k,t in zip(('candidate','market_gate','no_market_gate'),z)}
            def daily(t):
                return t.assign(stress=t.stress_pct.fillna(-100.)).groupby('day').stress.sum().reindex(scope,fill_value=0.).to_numpy()/4
            delta=daily(z[0])-daily(z[1])
            metrics['paired_calendar_slot_delta_vs_gate_pp']=float(delta.mean()) if len(delta) else None
            metrics['exploratory_block_intervals_pp']={str(k):interval(delta.tolist(),k) for k in BLOCKS}
            metrics['calendar_sessions']=len(scope)
            parts[label]=metrics
        checks={}
        for label in ('earlier','later_reviewed'):
            p=parts[label];m=p['candidate'];b0=p['market_gate']
            checks[label]=bool(m['known']>=30 and m['known']/m['selected']>=.95 and m['stress_mean_known_pct']>0 and m['stress_per_slot_pct']>max(0,b0['stress_per_slot_pct'] or 0))
        result[rule]=dict(regime=g,periods=parts,checks=checks,state='RESEARCH_REVIEW_ONLY' if all(checks.values()) else 'HOLD')
    return dict(version='NOVA-REGIME-RECOVERY-V1',parameters=PARAMS,split=SPLIT,results=result,
        scope='two slots per market-day; no global live selector parity',retrospective_only=True,
        independent_future_verified=False,multiple_testing_adjusted=False,live_promotion_authorized=False,orders_enabled=False)
