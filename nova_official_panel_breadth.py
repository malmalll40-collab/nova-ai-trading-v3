"""Exploratory panel breadth attribution of the existing strict swing policy.
Fixed 60-stock panel, not a market index or an independent holdout. Each
decision-date breadth uses only 21 consecutive valid raw bars ending that date,
never future data or future segment eligibility. Same baseline entries, no tuning.
"""
from collections import Counter
import pandas as pd
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from nova_official_market_nonoverlap import outcome,HORIZON
from nova_official_contiguous_segments import segments,empty
from nova_official_swing_input import FIELDS

MIN_PEERS=15
BUCKETS=('LOW_BREADTH','MIXED_BREADTH','HIGH_BREADTH','UNAVAILABLE')
POLICIES=('baseline','exclude_weak','mixed_only')

def policy_step(stats,last,i,state,buy,net,mae,*,period=None):
    clean=net>=3 and mae>-5
    allowed=(True,state in ('MIXED_BREADTH','HIGH_BREADTH'),state=='MIXED_BREADTH')
    for name,permit in zip(POLICIES,allowed):
        selected=buy and permit
        destinations=[stats[name]] if period is None else [stats[name],period[name]]
        for q in destinations:
            q['eligible']+=1;q['clean_opportunities']+=int(clean)
            q['buys']+=int(selected);q['clean_captured']+=int(selected and clean)
        if not selected or i<=last[name]:continue
        for q in destinations:
            q['entries']+=1;q['wins']+=int(net>0);q['clean_wins']+=int(clean)
            q['adverse']+=int(mae<=-5);q['net_sum']+=net
        last[name]=i+HORIZON


def breadth(history,days,symbols):
    out={}
    for suffix in ('.KS','.KQ'):
        counts={d:[0,0] for d in days}
        for s in symbols:
            if not s.endswith(suffix):continue
            for g in segments(history[s],days):
                for i in range(20,len(g)):
                    d=g[i];counts[d][0]+=1
                    counts[d][1]+=int(history[s][d][3]>history[s][g[i-20]][3])
        out[suffix]=counts
    return out

def bucket(count,rising):
    if count<MIN_PEERS:return 'UNAVAILABLE'
    if rising*3<count:return 'LOW_BREADTH'
    if rising*3>count*2:return 'HIGH_BREADTH'
    return 'MIXED_BREADTH'

def historical_cutoff(days):
    # Preserve the exact already-replayed baseline expression. For 650 days,
    # binary floating point yields int(650*.7)==454, not 455. Do not silently
    # change the historical population while attributing existing trades.
    return int(len(days)*.7)

def periods(days):
    # Fixed near-equal session blocks of the existing mature evaluation window.
    eligible=days[historical_cutoff(days):-HORIZON]
    if len(eligible)<3:raise ValueError('PERIOD_WINDOW')
    n=len(eligible)
    chunks=[eligible[n*i//3:n*(i+1)//3] for i in range(3)]
    return {d:i for i,g in enumerate(chunks) for d in g},[dict(first_day=g[0],last_day=g[-1]) for g in chunks]

def replay(rows,days,contexts,*,policies=None,period_totals=None,period_lookup=None):
    cfg=Config.for_mode('스윙');cutoff=days[historical_cutoff(days)]
    stats={k:empty() for k in BUCKETS}
    for g in segments(rows,days):
        if len(g)<WARMUP+HORIZON:continue
        f=feature_frame(pd.DataFrame([rows[d][:5] for d in g],columns=FIELDS,index=pd.to_datetime(g,format='%Y%m%d')),'스윙')
        if len(f)!=len(g):raise ValueError('FRAME')
        last=-1;policy_last={k:-1 for k in POLICIES}
        for i in range(WARMUP-1,len(g)-HORIZON):
            d=g[i]
            if d<cutoff:continue
            # Exclude the evaluated stock from its own peer breadth.
            n,r=contexts[d]
            state=bucket(n-1,r-int(rows[d][3]>rows[g[i-20]][3]))
            st=stats[state];v=f.iloc[:i+1]
            raw=decide(v,cfg);buy=quality_gate(v,cfg,raw_signal=raw.signal)['strict_signal']=='BUY'
            net,mae=outcome(f,i,cfg);clean=net>=3 and mae>-5
            if policies is not None:
                period=period_totals[period_lookup[d]] if period_totals is not None else None
                policy_step(policies,policy_last,i,state,buy,net,mae,period=period)
            st['eligible']+=1;st['clean_opportunities']+=int(clean)
            st['buys']+=int(buy);st['clean_captured']+=int(buy and clean)
            if not buy or i<=last:continue
            st['entries']+=1;st['wins']+=int(net>0);st['clean_wins']+=int(clean)
            st['adverse']+=int(mae<=-5);st['net_sum']+=net
            last=i+HORIZON
    return stats

def summarize(history,days,symbols,*,segment_report):
    contexts=breadth(history,days,symbols);markets={};policy_markets={};stability={}
    lookup,bounds=periods(days)
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        totals={k:empty() for k in BUCKETS};policies={k:empty() for k in POLICIES}
        blocks=[{k:empty() for k in POLICIES} for _ in bounds]
        for s in symbols:
            if not s.endswith(suffix):continue
            q=replay(history[s],days,contexts[suffix],policies=policies,period_totals=blocks,period_lookup=lookup)
            for k in BUCKETS:
                for name in totals[k]:totals[k][name]+=q[k][name]
        cohorts=segment_report['markets'][market]['cohorts']
        for name in empty():
            if name=='net_sum':continue
            if sum(q[name] for q in totals.values())!=sum(q[name] for q in cohorts.values()):
                raise ValueError('BREADTH_BASELINE_RECONCILIATION')
        for name in empty():
            expected=sum(q[name] for q in totals.values())
            if abs(policies['baseline'][name]-expected)>1e-7:raise ValueError('POLICY_BASELINE_RECONCILIATION')
        for q in policies.values():
            if q['eligible']!=policies['baseline']['eligible'] or q['clean_opportunities']!=policies['baseline']['clean_opportunities'] or q['buys']>policies['baseline']['buys'] or q['clean_captured']>policies['baseline']['clean_captured']:raise ValueError('POLICY_OPPORTUNITY_RECONCILIATION')
        for name,q in policies.items():
            for metric in empty():
                if abs(q[metric]-sum(b[name][metric] for b in blocks))>1e-7:raise ValueError('PERIOD_RECONCILIATION')
        for block in blocks:
            for q in block.values():
                n=q['entries'];net=q.pop('net_sum')
                q.update(mean_net_pct=round(net/n,4) if n>=10 else None,
                         hit_pct=round(100*q['wins']/n,2) if n>=10 else None,
                         capture_pct=round(100*q['clean_captured']/q['clean_opportunities'],2) if q['clean_opportunities'] else None)
        stability[market]=[dict(b,policies=p) for b,p in zip(bounds,blocks)]
        for name,q in policies.items():
            q['withheld_buys']=policies['baseline']['buys']-q['buys']
            q['withheld_clean']=policies['baseline']['clean_captured']-q['clean_captured']
            n=q['entries'];net=q.pop('net_sum')
            q.update(mean_net_pct=round(net/n,4) if n>=10 else None,
                     hit_pct=round(100*q['wins']/n,2) if n>=10 else None,
                     clean_precision_pct=round(100*q['clean_wins']/n,2) if n>=10 else None,
                     capture_pct=round(100*q['clean_captured']/q['clean_opportunities'],2) if q['clean_opportunities'] else None)
        policy_markets[market]=policies
        for q in totals.values():
            n=q['entries'];net=q.pop('net_sum')
            q.update(mean_net_pct=round(net/n,4) if n>=10 else None,
                     hit_pct=round(100*q['wins']/n,2) if n>=10 else None,
                     clean_precision_pct=round(100*q['clean_wins']/n,2) if n>=10 else None)
        markets[market]=totals
    return dict(state='PANEL_BREADTH_ATTRIBUTION_ONLY',markets=markets,
                filter_replay=dict(state='EXPLORATORY_BREADTH_FILTER_REPLAY_ONLY',markets=policy_markets,
                    temporal_stability=dict(markets=stability,block_count=3,entry_paths_not_reset=True,
                        outcome_can_cross_block=True,independent_holdout=False,minimum_entries_for_rates=10),
                    separate_entry_paths=True,thresholds_selected_after_review=True,
                    same_baseline_reconciled=True,unavailable_excluded_by_filters=True,
                    independent_holdout=False,signal_authorized=False,orders_enabled=False),
                min_other_stocks=MIN_PEERS,lookback_sessions=20,
                thresholds='below one third / above two thirds',
                same_baseline_entries_reconciled=True,own_stock_excluded=True,
                marketwide=False,market_regime_verified=False,latest_inventory_sampling=True,
                independent_holdout=False,cross_symbol_dependence=True,
                research_only=True,signal_authorized=False,orders_enabled=False)
