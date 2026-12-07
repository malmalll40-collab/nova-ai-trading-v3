"""Research-only share-count sensitivity, never corporate-action verification.
Only complete positive raw-price histories with exact price continuity and
share changes are compared. Keep actual prices untouched. Normalize volume
by contemporaneous listed shares, scaled by the first day's shares.
No live eligibility, provider call, database write or inferred split ratio.
"""
from collections import Counter
import math
import pandas as pd
from engine import Config,feature_frame,decide,WARMUP
from signal_quality import quality_gate
from signal_stats import signal_performance
from nova_official_market_coverage import classify
from nova_official_swing_input import FIELDS

def frames(rows,days):
    reason,_,issues=classify(rows,days)
    if issues!={'SHARE_CHANGE'}:return None
    raw=pd.DataFrame([rows[d][:5] for d in days],columns=FIELDS,index=pd.to_datetime(days,format='%Y%m%d'))
    shares=[rows[d][5] for d in days]
    scaled=raw.copy()
    scaled['Volume']=[float(rows[d][4])*shares[0]/s for d,s in zip(days,shares)]
    if not all(math.isfinite(x) and x>0 for x in scaled.Volume):raise ValueError('TURNOVER')
    return raw,scaled

def measure(frame):
    cfg=Config.for_mode('스윙')
    f=feature_frame(frame,'스윙')
    if len(f)!=len(frame):raise ValueError('CLEANING')
    d=decide(f,cfg);q=quality_gate(f,cfg,raw_signal=d.signal)
    stats=signal_performance(f,cfg)
    n=len(f);h=5;last_exit=-1;entries=0;wins=0;net_sum=0.;worst=None
    # Fixed recent 30% historical diagnostic. No tuning on these outcomes.
    for i in range(max(WARMUP-1,int(n*.7)),n-h):
        if i<=last_exit:continue
        decision=decide(f,cfg,i)
        quality=quality_gate(f,cfg,i,raw_signal=decision.signal)
        if quality['strict_signal']!='BUY':continue
        fee=cfg.cost_bps/10000
        net=100*(float(f.iloc[i+h].Close)*(1-fee)/(float(f.iloc[i+1].Open)*(1+fee))-1)
        entries+=1;wins+=int(net>0);net_sum+=net
        worst=net if worst is None else min(worst,net)
        last_exit=i+h
    return dict(raw=d.signal,strict=q['strict_signal'],validation_positive=stats['selected_validation_positive'],
                selected_active=stats['selected_active_now'],entries=entries,wins=wins,net_sum=net_sum,worst=worst)

def compare(history,days,symbols):
    out={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        eligible=0;changes=Counter()
        totals={k:dict(entries=0,wins=0,net_sum=0.,worst=None,validated=0,joint=0) for k in ('raw_volume','turnover_scaled')}
        for s in symbols:
            if not s.endswith(suffix):continue
            pair=frames(history[s],days)
            if pair is None:continue
            eligible+=1
            a,b=map(measure,pair)
            for k in ('raw','strict','validation_positive','selected_active'):changes[k]+=int(a[k]!=b[k])
            for key,r in zip(totals,(a,b)):
                q=totals[key]
                for k in ('entries','wins','net_sum'):q[k]+=r[k]
                if r['worst'] is not None:q['worst']=r['worst'] if q['worst'] is None else min(q['worst'],r['worst'])
                q['validated']+=int(r['validation_positive'])
                q['joint']+=int(r['strict']=='BUY' and r['validation_positive'] and r['selected_active'])
        for q in totals.values():
            n=q['entries'];net=q.pop('net_sum')
            q['mean_net_pct']=round(net/n,4) if n>=10 else None
            q['hit_pct']=round(100*q['wins']/n,2) if n>=10 else None
            q['worst']=round(q['worst'],4) if n>=10 else None
        out[market]=dict(share_change_only=eligible,latest_state_changes=dict(changes),variants=totals)
    return dict(state='SHARE_TURNOVER_SENSITIVITY_ONLY',sessions=len(days),markets=out,
                raw_prices_unchanged=True,corporate_events_verified=False,independent_holdout=False,
                financial_gate_applied=False,signal_authorized=False,research_only=True,orders_enabled=False)
