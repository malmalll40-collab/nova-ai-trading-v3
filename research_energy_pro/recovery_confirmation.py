"""One fixed exploratory confirmation per V1 rule, no refill or live selection.
Both hypotheses follow reviewed V1 results; neither is an independent holdout.
"""
import numpy as np
import pandas as pd
from research_energy_pro.regime_recovery import RULES,SPLIT,select
from nova_aae_paired_block import interval,BLOCKS

def index_confirmation(idx,days):
    out=[]
    for market in ('KOSPI','KOSDAQ'):
        x=idx[idx.market.eq(market)].set_index('day').sort_index().close
        if list(x.index)!=days or not np.isfinite(x).all() or not x.gt(0).all():raise ValueError('index coverage')
        prior=x.shift(1)
        # Only completed prior index session; not even decision-day index close.
        ready=prior.rolling(5).mean().notna() & prior.shift(3).notna()
        flag=ready & prior.gt(prior.rolling(5).mean()) & prior.gt(prior.shift(3))
        out.append(pd.DataFrame(dict(day=days,market=market,index_recovering=flag.to_numpy())))
    return pd.concat(out,ignore_index=True)

def confirmed(selected,rule):
    if rule==RULES[0]:
        return selected[selected.index_recovering.eq(True)]
    if rule==RULES[1]:
        # Close in upper 35% of range and positive 20-session money flow.
        return selected[selected.close_position.ge(.65) & selected.cmf_value.gt(0)]
    raise ValueError('rule')

def assess(features,panel,regimes,idx,days,v1):
    from research_energy_pro.regime_gate_diagnostic import aggregate
    mature=days[:-5];split=next((i for i,d in enumerate(days) if d>=SPLIT),len(days))
    early=[d for i,d in enumerate(mature) if i+5<split];late=[d for d in mature if d>=SPLIT]
    q=features[features.day.isin(mature)].merge(regimes,on=['day','market'],validate='many_to_one').merge(index_confirmation(idx,days),on=['day','market'],validate='many_to_one')
    pool=q.sort_values(['day','market','turnover_log','code'],ascending=[True,True,False,True]).groupby(['day','market'],sort=False).head(300)
    result={}
    for rule,g in zip(RULES,('DOWN','SIDEWAYS')):
        a=select(pool,rule);b=confirmed(a,rule)
        def outcomes(t):
            t=t[['day','code','market']].merge(panel,on=['day','code','market'],how='left',validate='one_to_one')
            ready=np.isfinite(t[['net_pct','stress_pct','mae_pct']]).all(axis=1)
            t.loc[~ready,['net_pct','stress_pct','mae_pct']]=np.nan
            return t
        a,b=map(outcomes,(a,b));parts={}
        for label,scope in [('full',mature),('earlier',early),('later_reviewed',late)]:
            n=int((regimes.day.isin(scope)&regimes.regime.eq(g)).sum())
            aa=a[a.day.isin(scope)];bb=b[b.day.isin(scope)]
            old,new=aggregate(aa,n),aggregate(bb,n)
            ref=v1['results'][rule]['periods'][label]['candidate']
            for k in ('selected','known','unknown','mean_net_pct','stress_per_slot_pct'):
                x,y=old[k],ref[k]
                if x is None or y is None:
                    if x is not y:raise ValueError('V1 reference parity')
                elif not np.isclose(x,y,rtol=1e-10,atol=1e-12):raise ValueError('V1 reference parity')
            def daily(t):
                return t.assign(stress=t.stress_pct.fillna(-100.)).groupby('day').stress.sum().reindex(scope,fill_value=0.).to_numpy()/4
            delta=daily(bb)-daily(aa)
            parts[label]=dict(v1=old,confirmed=new,removed=old['selected']-new['selected'],
                paired_calendar_slot_delta_pp=float(delta.mean()) if len(delta) else None,
                nominal_block_intervals_pp={str(k):interval(delta.tolist(),k) for k in BLOCKS})
        checks={}
        for label in ('earlier','later_reviewed'):
            z=parts[label];m=z['confirmed'];o=z['v1'];bounds=z['nominal_block_intervals_pp']
            checks[label]=bool(m['known']>=30 and m['known']/m['selected']>=.95 and m['stress_mean_known_pct']>0
                and m['stress_per_slot_pct']>max(0,o['stress_per_slot_pct'] or 0)
                and all(isinstance(v,(list,tuple)) and len(v)==2 and v[0]>0 for v in bounds.values()))
        result[rule]=dict(periods=parts,checks=checks,state='RESEARCH_REVIEW_ONLY' if all(checks.values()) else 'HOLD')
    return dict(version='NOVA-RECOVERY-CONFIRMATION-AUDIT-V1',rules={'down':'prior index close above 5-session average and 3-session prior close','sideways':'close position >= .65 and CMF20 > 0'},results=result,
        v1_aggregate_parity=True,selection_subset_no_refill=True,retrospective_only=True,
        hypotheses_after_review=True,independent_future_verified=False,multiple_testing_adjusted=False,live_promotion_authorized=False,orders_enabled=False)
