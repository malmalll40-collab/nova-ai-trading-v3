"""Research-only swing strict-signal robustness under hypothetical volume-basis differences.
No provider access, changes to price history, selection on evaluation outcomes,
or authorization. Scenarios are stress tests, not estimates of broker volume.
"""
from collections import Counter
import pandas as pd
from math import isfinite
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from nova_official_market_coverage import classify
from nova_official_swing_input import FIELDS
from nova_official_market_nonoverlap import outcome,HORIZON

# Predeclared symmetric stresses on current and previous mean volume.
# Only vol_ratio affects the swing role and gate; both remain positive.
FACTORS=(1.,.9/1.1,1.1/.9)
# Frozen descriptive envelope from 56 matched stock/session pairs over
# Nov26-Dec4, 2026. KIS volume lower in all pairs; median gap ~3.80%,
# max ~21.19%. Round outward to 22%; not a statistical confidence bound.
OBSERVED_RETENTION_FLOOR=.78
OBSERVED_FACTORS=(1.,.78,.962,1/.962,1/.78)
MIN_EVENTS=10
METHODS=('baseline','robust')
def candidate_masks(f,i,cfg,*,factors=FACTORS):
    states=[]
    if not factors or factors[0]!=1. or any(not isfinite(x) or x<=0 for x in factors):raise ValueError('STRESS_FACTORS')
    for factor in factors:
        # The swing engine uses volume ratio and positive absolute volume only.
        # Preserve prices, positive volume, all other features and source frame.
        v=f.iloc[:i+1].copy()
        v.at[v.index[-1],'vol_ratio']=float(f.iloc[i]['vol_ratio'])*factor
        d=decide(v,cfg)
        states.append(quality_gate(v,cfg,raw_signal=d.signal)['strict_signal']=='BUY')
    return states[0],all(states)

def empty():
    return dict(entries=0,wins=0,clean_wins=0,adverse=0,net_sum=0.)
def replay(frame,*,factors=FACTORS):
    cfg=Config.for_mode('스윙')
    f=feature_frame(frame,'스윙')
    if len(f)!=len(frame) or not f.index.is_unique or not f.index.is_monotonic_increasing:raise ValueError('FRAME')
    stats={m:empty() for m in METHODS};last={m:-1 for m in METHODS}
    opportunities=Counter()
    # Fixed recent 30% descriptive segment; do not tune on these outcomes.
    # Daily opportunity counts may overlap; trade metrics do not within a symbol.
    for i in range(max(WARMUP-1,int(len(f)*.7)),len(f)-HORIZON):
        baseline,robust=(candidate_masks(f,i,cfg) if factors==FACTORS else candidate_masks(f,i,cfg,factors=factors))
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

def summarize(history,days,symbols,*,factors=FACTORS):
    result={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        totals={m:empty() for m in METHODS};op=Counter();excluded=Counter();ready=0
        for s in symbols:
            if not s.endswith(suffix):continue
            rows=history[s];reason,_,_=classify(rows,days)
            if reason!='READY':excluded[reason]+=1;continue
            frame=pd.DataFrame([rows[d][:5] for d in days],columns=FIELDS,index=pd.to_datetime(days,format='%Y%m%d'))
            q=(replay(frame) if factors==FACTORS else replay(frame,factors=factors));ready+=1;op.update(q['opportunities'])
            for m in METHODS:
                for k in totals[m]:totals[m][k]+=q['trades'][m][k]
        for st in totals.values():
            n=st['entries'];net=st.pop('net_sum')
            st['mean_net_pct']=round(net/n,4) if n>=MIN_EVENTS else None
            st['hit_pct']=round(100*st['wins']/n,2) if n>=MIN_EVENTS else None
            st['clean_precision_pct']=round(100*st['clean_wins']/n,2) if n>=MIN_EVENTS else None
        result[market]=dict(ready=ready,excluded=dict(excluded),opportunities=dict(op),trades=totals)
    return dict(state='HYPOTHETICAL_VOLUME_ROBUSTNESS_ONLY',sessions=len(days),factors=list(factors),
                markets=result,opportunity_overlap=True,cross_symbol_dependence=True,
                independent_holdout=False,actual_broker_replay=False,financial_gate_applied=False,
                research_only=True,signal_authorized=False,orders_enabled=False)

def observed_envelope(history,days,symbols):
    """Sample-informed stress scenarios, not a calibrated bound or correction."""
    q=summarize(history,days,symbols,factors=OBSERVED_FACTORS)
    return dict(q,state='OBSERVED_GAP_STRESS_RESEARCH_ONLY',
                evidence=dict(first_day='20261126',last_day='20261204',
                              stock_session_pairs=56,unique_stocks=28,
                              price_match_pairs=56,kis_volume_lower_pairs=56,
                              median_gap_pct=3.80,max_gap_pct=21.19,
                              excluded_unmatched=1,retention_floor=OBSERVED_RETENTION_FLOOR),
                sample_representative=False,scope_cause_verified=False,
                uniform_scale_cancels_in_ratio=True,
                mixed_basis_stress_only=True,automatic_volume_correction=False)


def attribution_bucket(decision,quality):
    """Exclusive primary reason; failed gate flags may overlap."""
    if quality['strict_signal']=='BUY':
        if decision.signal!='BUY' or decision.risk_veto:raise ValueError('INCONSISTENT_BUY')
        return 'CAPTURED'
    if decision.risk_veto:return 'RISK_VETO'
    if decision.signal=='SELL':return 'RAW_SELL'
    if decision.signal=='HOLD':return 'RAW_HOLD'
    if decision.signal=='BUY':return 'STRICT_GATE_REJECTED'
    raise ValueError('SIGNAL')

def missed_upside(frame):
    """Describe historical clean outcomes, not a rule for choosing new buys.
    Price context is a stock-level descriptive bucket, not a market regime.
    Outcomes overlap across dates; never treat these counts as independent trades.
    """
    cfg=Config.for_mode('스윙')
    f=feature_frame(frame,'스윙')
    if len(f)!=len(frame) or not f.index.is_unique or not f.index.is_monotonic_increasing:raise ValueError('FRAME')
    counts=Counter();reasons=Counter();failed=Counter();contexts=Counter()
    for i in range(max(WARMUP-1,int(len(f)*.7)),len(f)-HORIZON):
        v=f.iloc[:i+1]
        d=decide(v,cfg)
        q=quality_gate(v,cfg,raw_signal=d.signal)
        bucket=attribution_bucket(d,q)
        net,mae=outcome(f,i,cfg)
        counts['evaluated']+=1
        if bucket=='CAPTURED':counts['strict_buy']+=1
        if not (net>=3 and mae>-5):continue
        counts['clean_winners']+=1
        reasons[bucket]+=1
        if bucket=='STRICT_GATE_REJECTED':
            for check in q['checks']:
                if not check['passed']:failed[check['key']]+=1
        # Predeclared price-context bins use only current and earlier closes.
        ret=float(v.iloc[-1]['ret5'])
        if not isfinite(ret):raise ValueError('RETURN_CONTEXT')
        context='QUIET' if -.03<=ret<=.03 else 'ALREADY_RISING' if ret>.03 else 'RECENT_DECLINE'
        contexts[context+'_clean']+=1
        if bucket=='CAPTURED':contexts[context+'_captured']+=1
    return dict(counts=dict(counts),primary_reasons=dict(reasons),
                failed_gate_flags=dict(failed),price_context=dict(contexts))

def summarize_missed(history,days,symbols,*,baseline_report):
    result={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        totals={k:Counter() for k in ('counts','primary_reasons','failed_gate_flags','price_context')}
        ready=0
        for s in symbols:
            if not s.endswith(suffix):continue
            rows=history[s]
            if classify(rows,days)[0]!='READY':continue
            frame=pd.DataFrame([rows[d][:5] for d in days],columns=FIELDS,index=pd.to_datetime(days,format='%Y%m%d'))
            q=missed_upside(frame);ready+=1
            for k,t in totals.items():t.update(q[k])
        baseline=baseline_report['markets'][market]
        counts=totals['counts'];reasons=totals['primary_reasons'];op=baseline['opportunities']
        if (ready!=baseline['ready'] or counts['evaluated']!=op.get('evaluated',0)
                or counts['strict_buy']!=op.get('baseline_buy',0)
                or counts['clean_winners']!=op.get('clean_winners',0)
                or reasons['CAPTURED']!=op.get('baseline_clean',0)
                or sum(reasons.values())!=counts['clean_winners']):
            raise ValueError('ATTRIBUTION_RECONCILIATION')
        result[market]=dict(ready=ready,**{k:dict(t) for k,t in totals.items()})
    return dict(state='MISSED_UPSIDE_ATTRIBUTION_ONLY',markets=result,
                same_baseline_reconciled=True,opportunity_overlap=True,
                price_context_is_market_regime=False,failed_gate_flags_overlap=True,
                independent_holdout=False,research_only=True,signal_authorized=False,orders_enabled=False)


# Fixed exploratory price-only hypotheses after observing missed-upside counts.
# Not independent holdout; never override the production HOLD/SELL or risk veto.
RECOVERY_METHODS=('baseline','quiet','rebound','combined')
def recovery_candidate(v,d,strict):
    if strict=='BUY' or d.risk_veto or d.signal not in ('HOLD','SELL'):return None
    if len(v)<25:return None
    r=v.iloc[-1];p=float(r.Close);atr=float(r.atr)
    ret5=float(r.ret5);ret20=float(r.ret20)
    hist=float(r.macd-r.macd_s);prev=v.iloc[-2];prev_hist=float(prev.macd-prev.macd_s)
    if not all(isfinite(x) for x in (p,atr,ret5,ret20,hist,prev_hist,float(r.rsi),float(r.ema20))) or p<=0:return None
    if not (.003<=atr/p<=.06 and 40<=r.rsi<=65 and p<=r.ema20+2*atr and hist>prev_hist):return None
    # Break above the last three COMPLETED prior highs, excluding current day.
    if p<=float(v.High.iloc[-4:-1].max()):return None
    if -.03<=ret5<=.03 and -.05<=ret20<=.15:
        # Compression compares previous five ranges against earlier twenty.
        ranges=(v.High-v.Low)/v.Close
        if ranges.iloc[-6:-1].mean()<ranges.iloc[-26:-6].mean()*.8:return 'quiet'
    if ret5<-.03 and ret20>=-.20:return 'rebound'
    return None

def recovery_replay(frame,*,observe=None,decision_start=None):
    cfg=Config.for_mode('스윙');f=feature_frame(frame,'스윙')
    if len(f)!=len(frame) or not f.index.is_unique or not f.index.is_monotonic_increasing:raise ValueError('FRAME')
    stats={m:empty() for m in RECOVERY_METHODS};last={m:-1 for m in RECOVERY_METHODS};op=Counter()
    start=int(len(f)*.7) if decision_start is None else decision_start
    if type(start) is not int or not 0<=start<=len(f):raise ValueError('DECISION_START')
    for i in range(max(WARMUP-1,start),len(f)-HORIZON):
        v=f.iloc[:i+1];d=decide(v,cfg);q=quality_gate(v,cfg,raw_signal=d.signal)
        b=q['strict_signal']=='BUY';c=recovery_candidate(v,d,q['strict_signal'])
        net,mae=outcome(f,i,cfg);clean=net>=3 and mae>-5
        op['evaluated']+=1;op['clean_winners']+=int(clean)
        masks=dict(baseline=b,quiet=c=='quiet',rebound=c=='rebound',combined=b or c is not None)
        if observe is not None:observe(i,v,d,q,masks,net,mae)
        if c is not None:
            op['new_from_'+d.signal.lower()]+=1
            op['new_clean_from_'+d.signal.lower()]+=int(clean)
        for m,buy in masks.items():
            op[m+'_buy']+=int(buy);op[m+'_clean']+=int(buy and clean)
            if not buy or i<=last[m]:continue
            st=stats[m];st['entries']+=1;st['wins']+=int(net>0)
            st['clean_wins']+=int(clean);st['adverse']+=int(mae<=-5);st['net_sum']+=net
            last[m]=i+HORIZON
    return dict(opportunities=dict(op),trades=stats)

def summarize_recovery(history,days,symbols,*,baseline_report,context_audit=None):
    result={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        totals={m:empty() for m in RECOVERY_METHODS};op=Counter();ready=0
        for s in symbols:
            if not s.endswith(suffix):continue
            rows=history[s]
            if classify(rows,days)[0]!='READY':continue
            frame=pd.DataFrame([rows[d][:5] for d in days],columns=FIELDS,index=pd.to_datetime(days,format='%Y%m%d'))
            q=(recovery_replay(frame) if context_audit is None else recovery_replay(frame,observe=context_audit.observer(s)));ready+=1;op.update(q['opportunities'])
            for m in RECOVERY_METHODS:
                for k in totals[m]:totals[m][k]+=q['trades'][m][k]
        b=baseline_report['markets'][market];ref=b['opportunities']
        if ready!=b['ready'] or any(op[k]!=ref.get(k,0) for k in ('evaluated','clean_winners','baseline_buy','baseline_clean')):raise ValueError('RECOVERY_RECONCILIATION')
        if op['combined_buy']!=op['baseline_buy']+op['quiet_buy']+op['rebound_buy'] or op['combined_clean']!=op['baseline_clean']+op['quiet_clean']+op['rebound_clean']:raise ValueError('RECOVERY_OVERLAP')
        for st in totals.values():
            n=st['entries'];net=st.pop('net_sum')
            st['mean_net_pct']=round(net/n,4) if n>=MIN_EVENTS else None
            st['hit_pct']=round(100*st['wins']/n,2) if n>=MIN_EVENTS else None
            st['clean_precision_pct']=round(100*st['clean_wins']/n,2) if n>=MIN_EVENTS else None
        result[market]=dict(ready=ready,opportunities=dict(op),trades=totals)
    return dict(state='EARLY_RECOVERY_EXPLORATORY_ONLY',markets=result,
                thresholds_chosen_after_review=True,independent_holdout=False,
                opportunity_overlap=True,cross_symbol_dependence=True,
                price_only_proxy=True,market_regime_applied=False,financial_gate_applied=False,
                research_only=True,signal_authorized=False,orders_enabled=False)
