"""Evaluate existing recovery hypotheses on valid, separated raw-price segments.
No threshold changes, no synthetic gap filling, no independent holdout claim.
"""
from collections import Counter
from bisect import bisect_left
import pandas as pd
from engine import WARMUP
from nova_official_market_nonoverlap import HORIZON
from nova_official_contiguous_segments import segments
from nova_official_market_coverage import classify
from nova_official_volume_robustness import recovery_replay,RECOVERY_METHODS,empty,MIN_EVENTS
from nova_official_swing_input import FIELDS

def require(ok,code):
    if not ok:raise ValueError(code)

def compare(history,days,symbols,*,segment_report,recovery_report):
    require(days==sorted(set(days)) and bool(days) and len(symbols)==len(set(symbols)),'SCOPE')
    cutoff=days[int(len(days)*.7)]
    markets={}
    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
        cohorts={}
        for cohort in ('full_history_ready','recovered_segments'):
            op=Counter();stats={m:empty() for m in RECOVERY_METHODS};coverage=Counter()
            for s in symbols:
                if not s.endswith(suffix):continue
                rows=history[s]
                ready=classify(rows,days)[0]=='READY'
                if ready!=(cohort=='full_history_ready'):continue
                coverage['symbols']+=1
                used=False
                for g in segments(rows,days):
                    start=max(WARMUP-1,bisect_left(g,cutoff))
                    if start>=len(g)-HORIZON:continue
                    f=pd.DataFrame([rows[d][:5] for d in g],columns=FIELDS,index=pd.to_datetime(g,format='%Y%m%d'))
                    q=recovery_replay(f,decision_start=start)
                    require(q['opportunities'].get('evaluated',0)==len(g)-HORIZON-start,'SEGMENT_DECISION_COUNT')
                    used=True;coverage['eligible_segments']+=1;op.update(q['opportunities'])
                    for m in RECOVERY_METHODS:
                        for k in stats[m]:stats[m][k]+=q['trades'][m][k]
                coverage['eligible_symbols']+=int(used)
            ref=segment_report['markets'][market]['cohorts'][cohort]
            require(all(op[k]==ref[v] for k,v in [('evaluated','eligible'),('clean_winners','clean_opportunities'),
                         ('baseline_buy','buys'),('baseline_clean','clean_captured')]),'SEGMENT_OPPORTUNITY_RECONCILIATION')
            require(all(stats['baseline'][k]==ref[k] for k in ('entries','wins','clean_wins','adverse')),'SEGMENT_TRADE_RECONCILIATION')
            require(op['combined_buy']==op['baseline_buy']+op['quiet_buy']+op['rebound_buy']
                    and op['combined_clean']==op['baseline_clean']+op['quiet_clean']+op['rebound_clean'],'RECOVERY_OVERLAP')
            if cohort=='full_history_ready':
                old=recovery_report['markets'][market]
                require(coverage['symbols']==old['ready'] and dict(op)==old['opportunities'],'FULL_COHORT_RECONCILIATION')
            for m,t in stats.items():
                n=t['entries'];net=t.pop('net_sum')
                t.update(mean_net_pct=round(net/n,4) if n>=MIN_EVENTS else None,
                         hit_pct=round(100*t['wins']/n,2) if n>=MIN_EVENTS else None,
                         clean_precision_pct=round(100*t['clean_wins']/n,2) if n>=MIN_EVENTS else None,
                         adverse_pct=round(100*t['adverse']/n,2) if n>=MIN_EVENTS else None)
                if cohort=='full_history_ready':
                    require(all(t[k]==v for k,v in old['trades'][m].items()),'FULL_TRADE_RECONCILIATION')
            cohorts[cohort]=dict(coverage=dict(coverage),opportunities=dict(op),trades=stats)
        markets[market]=cohorts
    return dict(state='RECOVERY_SEGMENTS_DESCRIPTIVE_ONLY',markets=markets,cutoff=cutoff,
                no_gap_bridging=True,warmup_restarted=True,forward_boundary_exclusion=True,
                same_baseline_reconciled=True,independent_holdout=False,latest_inventory_sampling=True,
                cross_symbol_dependence=True,research_only=True,signal_authorized=False,orders_enabled=False,
                provider_calls=0,db_write=False)
