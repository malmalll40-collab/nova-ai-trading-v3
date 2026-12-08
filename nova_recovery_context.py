"""Descriptive cross-context audit of existing recovery candidates.
No fitting, new signals, provider calls, or independent holdout claim.
Same eligible full-history cohort, same outcome and fixed candidate rules.
"""
from collections import Counter,defaultdict
from math import isfinite
from nova_official_panel_breadth import breadth,bucket,periods,BUCKETS
from nova_official_market_nonoverlap import HORIZON
from nova_official_volume_robustness import RECOVERY_METHODS,attribution_bucket

def require(ok,code):
    if not ok:raise ValueError(code)

class ContextAudit:
    def __init__(self,history,days,symbols):
        require(days==sorted(set(days)) and len(symbols)==len(set(symbols)),'CONTEXT_SCOPE')
        self.days=days
        self.history=history
        self.context=breadth(history,days,symbols)
        self.lookup,self.bounds=periods(days)
        self.groups={m:defaultdict(Counter) for m in ('KOSPI','KOSDAQ')}
        self.seen=set()
        self.symbols=set(symbols)

    def observer(self,symbol):
        require(symbol in self.symbols,'SYMBOL_SCOPE')
        market='KOSPI' if symbol.endswith('.KS') else 'KOSDAQ'
        def record(i,v,d,q,masks,net,mae):
            day=self.days[i]
            require(len(v)==i+1 and day in self.lookup and (symbol,day) not in self.seen,'CONTEXT_DECISION')
            require(isfinite(net) and isfinite(mae),'OUTCOME')
            self.seen.add((symbol,day))
            n,r=self.context[symbol[-3:]][day]
            # Full-history-ready replay has 21 consecutive valid bars here.
            state=bucket(n-1,r-int(self.history[symbol][day][3]>self.history[symbol][self.days[i-20]][3]))
            block=self.lookup[day]
            # Outcomes crossing a temporal block boundary are identified,
            # never presented as a purged validation observation.
            within=self.days[i+HORIZON]<=self.bounds[block]['last_day']
            clean=net>=3 and mae>-5
            adverse=mae<=-5
            reason=attribution_bucket(d,q)
            require(set(masks)==set(RECOVERY_METHODS) and all(type(x) is bool for x in masks.values())
                    and masks['combined']==(masks['baseline'] or masks['quiet'] or masks['rebound'])
                    and sum(masks[k] for k in ('baseline','quiet','rebound'))<=1
                    and masks['baseline']==(reason=='CAPTURED')
                    and not ((masks['quiet'] or masks['rebound']) and d.risk_veto),'CONTEXT_MASKS')
            st=self.groups[market][(block,state)]
            st['evaluated']+=1;st['clean_winners']+=int(clean)
            st['boundary_crossing']+=int(not within)
            st['clean_reason_'+reason]+=int(clean)
            for method,selected in masks.items():
                st[method+'_buy']+=int(selected)
                st[method+'_clean']+=int(selected and clean)
                st[method+'_adverse']+=int(selected and adverse)
                st[method+'_within_block_buy']+=int(selected and within)
                st[method+'_within_block_clean']+=int(selected and clean and within)
        return record

    def report(self,recovery):
        out={}
        for market,groups in self.groups.items():
            total=Counter()
            for st in groups.values():total.update(st)
            expected=recovery['markets'][market]['opportunities']
            keys=('evaluated','clean_winners',*(m+s for m in RECOVERY_METHODS for s in ('_buy','_clean')))
            require(all(total[k]==expected.get(k,0) for k in keys),'CONTEXT_BASELINE_RECONCILIATION')
            require(sum(v for k,v in total.items() if k.startswith('clean_reason_'))==total['clean_winners'],'CONTEXT_REASON_RECONCILIATION')
            out[market]=[dict(block=i,breadth=state,counts=dict(groups.get((i,state),{})))
                         for i in range(len(self.bounds)) for state in BUCKETS]
        return dict(state='RECOVERY_CONTEXT_DESCRIPTIVE_ONLY',markets=out,blocks=self.bounds,
                    same_opportunities_reconciled=True,opportunity_overlap=True,
                    marketwide_regime_verified=False,independent_holdout=False,
                    boundary_crossing_explicit=True,thresholds_selected_after_review=True,
                    research_only=True,signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)
