"""Research-only swing strict-signal robustness under hypothetical volume-basis differences.
No provider access, changes to price history, selection on evaluation outcomes,
or authorization. Scenarios are stress tests, not estimates of broker volume.
"""
from collections import Counter
import pandas as pd
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from nova_official_market_coverage import classify
from nova_official_swing_input import FIELDS
from nova_official_market_nonoverlap import outcome,HORIZON

# Predeclared symmetric stresses on current and previous mean volume.
# Only vol_ratio affects the swing role and gate; both remain positive.
FACTORS=(1.,.9/1.1,1.1/.9)
MIN_EVENTS=10
METHODS=('baseline','robust')
def candidate_masks(f,i,cfg):
    states=[]
    for factor in FACTORS:
        # The swing engine uses volume ratio and positive absolute volume only.
        # Preserve prices, positive volume, all other features and source frame.
        v=f.iloc[:i+1].copy()
        v.at[v.index[-1],'vol_ratio']=float(f.iloc[i]['vol_ratio'])*factor
        d=decide(v,cfg)
        states.append(quality_gate(v,cfg,raw_signal=d.signal)['strict_signal']=='BUY')
    return states[0],all(states)

def empty():
    return dict(entries=0,wins=0,clean_wins=0,adverse=0,net_sum=0.)
def replay(frame):
    cfg=Config.for_mode('스윙')
    f=feature_frame(frame,'스윙')
    if len(f)!=len(frame) or not f.index.is_unique or not f.index.is_monotonic_increasing:raise ValueError('FRAME')
    stats={m:empty() for m in METHODS};last={m:-1 for m in METHODS}
    opportunities=Counter()
    # Fixed recent 30% descriptive segment; do not tune on these outcomes.
    # Daily opportunity counts may overlap; trade metrics do not within a symbol.
    for i in range(max(WARMUP-1,int(len(f)*.7)),len(f)-HORIZON):
        baseline,robust=candidate_masks(f,i,cfg)
        net,mae=outcome(f,i,cfg)
        clean=net>=3 and mae>-5
        opportunities['evaluated']+=1
        opportunities['clean_winners']+=int(clean)
        opportunities['baseline_buy']+=int(baseline)
        opportunities['robust_buy']+=int(robust)
        opportunities['baseline_clean']+=int(baseline and clean)
        opportunities['robust_clean']+=int(robust and clean)
        opportunities['withheld_clean']+=int(baseline and not robust and clean)
        opportunities['withheld_other']+=int(baseline and not robust and not clean)
        for m,buy in zip(METHODS,(baseline,robust)):
            if not buy or i<=last[m]:continue
            st=stats[m];st['entries']+=1;st['wins']+=int(net>0)
            st['clean_wins']+=int(clean);st['adverse']+=int(mae<=-5);st['net_sum']+=net
            last[m]=i+HORIZON
    return dict(opportunities=dict(opportunities),trades=stats)

def summarize(history,days,symbols):
    result={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        totals={m:empty() for m in METHODS};op=Counter();excluded=Counter();ready=0
        for s in symbols:
            if not s.endswith(suffix):continue
            rows=history[s];reason,_,_=classify(rows,days)
            if reason!='READY':excluded[reason]+=1;continue
            frame=pd.DataFrame([rows[d][:5] for d in days],columns=FIELDS,index=pd.to_datetime(days,format='%Y%m%d'))
            q=replay(frame);ready+=1;op.update(q['opportunities'])
            for m in METHODS:
                for k in totals[m]:totals[m][k]+=q['trades'][m][k]
        for st in totals.values():
            n=st['entries'];net=st.pop('net_sum')
            st['mean_net_pct']=round(net/n,4) if n>=MIN_EVENTS else None
            st['hit_pct']=round(100*st['wins']/n,2) if n>=MIN_EVENTS else None
            st['clean_precision_pct']=round(100*st['clean_wins']/n,2) if n>=MIN_EVENTS else None
        result[market]=dict(ready=ready,excluded=dict(excluded),opportunities=dict(op),trades=totals)
    return dict(state='HYPOTHETICAL_VOLUME_ROBUSTNESS_ONLY',sessions=len(days),factors=list(FACTORS),
                markets=result,opportunity_overlap=True,cross_symbol_dependence=True,
                independent_holdout=False,actual_broker_replay=False,financial_gate_applied=False,
                research_only=True,signal_authorized=False,orders_enabled=False)
