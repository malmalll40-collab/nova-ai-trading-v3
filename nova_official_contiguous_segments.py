"""Research only: retain valid contiguous raw-price segments instead of discarding
a whole symbol after a gap, inactive bar, share change or price chain break.
Never bridge boundaries, infer corporate actions, or change live gates.
Use fixed global last-30% decision dates and existing strict decision policy.
"""
from collections import Counter
from math import isfinite
import pandas as pd
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from nova_official_market_nonoverlap import outcome,HORIZON
from nova_official_market_coverage import classify
from nova_official_swing_input import FIELDS

MIN_EVENTS=10

def segments(history,days):
    if days!=sorted(set(days)):raise ValueError('CALENDAR')
    out=[];current=[];prev=None
    for d in days:
        r=history.get(d)
        if r is not None:
            if len(r)!=7 or any(type(x) is not int for x in r):r=None
            elif not (0<r[2]<=min(r[0],r[3])<=max(r[0],r[3])<=r[1] and r[4]>0 and r[5]>0):r=None
        if r is None or (prev is not None and (r[3]-r[6]!=prev[3] or r[5]!=prev[5])):
            if current:out.append(current)
            current=[]
        if r is not None:current.append(d)
        prev=r
    if current:out.append(current)
    return out

def empty():
    return dict(eligible=0,clean_opportunities=0,buys=0,clean_captured=0,entries=0,wins=0,clean_wins=0,adverse=0,net_sum=0.)

def replay(history,days):
    cfg=Config.for_mode('스윙')
    cutoff=days[int(len(days)*.7)]
    stats=empty();groups=segments(history,days)
    for group in groups:
        if len(group)<WARMUP+HORIZON:continue
        f=feature_frame(pd.DataFrame([history[d][:5] for d in group],columns=FIELDS,index=pd.to_datetime(group,format='%Y%m%d')),'스윙')
        if len(f)!=len(group) or not f.index.is_unique or not f.index.is_monotonic_increasing:raise ValueError('FRAME')
        last=-1
        for i in range(WARMUP-1,len(group)-HORIZON):
            if group[i]<cutoff:continue
            v=f.iloc[:i+1]
            decision=decide(v,cfg)
            buy=quality_gate(v,cfg,raw_signal=decision.signal)['strict_signal']=='BUY'
            net,mae=outcome(f,i,cfg)
            if not all(isfinite(x) for x in (net,mae)):raise ValueError('OUTCOME')
            clean=net>=3 and mae>-5
            stats['eligible']+=1;stats['clean_opportunities']+=int(clean)
            stats['buys']+=int(buy);stats['clean_captured']+=int(buy and clean)
            if not buy or i<=last:continue
            stats['entries']+=1;stats['wins']+=int(net>0);stats['clean_wins']+=int(clean)
            stats['adverse']+=int(mae<=-5);stats['net_sum']+=net
            last=i+HORIZON
    return dict(stats=stats,segments=len(groups),longest=max(map(len,groups),default=0))

def summarize(history,days,symbols,*,baseline_report):
    out={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        totals={k:empty() for k in ('full_history_ready','recovered_segments')}
        coverage=Counter();issues=Counter()
        for symbol in symbols:
            if not symbol.endswith(suffix):continue
            rows=history[symbol];state,_,_=classify(rows,days)
            q=replay(rows,days);st=q['stats']
            cohort='full_history_ready' if state=='READY' else 'recovered_segments'
            coverage['panel']+=1
            coverage[cohort]+=1
            if st['eligible']:
                coverage[cohort+'_eligible']+=1
                if state!='READY':issues[state]+=1
            for k in totals[cohort]:totals[cohort][k]+=st[k]
        b=baseline_report['markets'][market]
        q=totals['full_history_ready'];op=b['opportunities'];tr=b['trades']['baseline']
        if coverage['full_history_ready']!=b['ready'] or any(q[k]!=op.get(v,0) for k,v in [('eligible','evaluated'),('clean_opportunities','clean_winners'),('buys','baseline_buy'),('clean_captured','baseline_clean')]) or any(q[k]!=tr[k] for k in ('entries','wins','clean_wins','adverse')):
            raise ValueError('BASELINE_RECONCILIATION')
        for st in totals.values():
            n=st['entries'];net=st.pop('net_sum')
            st.update(mean_net_pct=round(net/n,4) if n>=MIN_EVENTS else None,
                      hit_pct=round(100*st['wins']/n,2) if n>=MIN_EVENTS else None,
                      clean_precision_pct=round(100*st['clean_wins']/n,2) if n>=MIN_EVENTS else None)
        out[market]=dict(coverage=dict(coverage),recovered_by_prior_exclusion=dict(issues),cohorts=totals)
    return dict(state='CONTIGUOUS_SEGMENT_RESEARCH_ONLY',markets=out,sessions=len(days),
                full_history_baseline_reconciled=True,bridged_boundaries=False,
                warmup_restarted=True,forward_boundary_exclusion=True,
                independent_holdout=False,latest_inventory_sampling=True,
                cross_symbol_dependence=True,financial_gate_applied=False,
                research_only=True,signal_authorized=False,orders_enabled=False)
