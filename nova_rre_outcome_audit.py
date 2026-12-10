"""Aggregate-only audit of frozen V3 entries; no new rules, ranking or adoption."""
from collections import defaultdict,Counter
import math
import numpy as np
from nova_regime_gap_recovery_audit import phase
from nova_paper_cloud_ledger import require

def leave_one_group(rows,field):
    counts=Counter();sums=defaultdict(float)
    for r in rows:
        k=r[field];counts[k]+=1;sums[k]+=float(r['net'])
    n=len(rows);total=sum(float(r['net']) for r in rows)
    return dict(groups=len(counts),largest_share_pct=100*max(counts.values())/n if n else None,
        worst_exclusion_mean_pct=min((total-sums[k])/(n-counts[k]) for k in counts if counts[k]<n)
        if len(counts)>1 else None)

def describe(rows):
    counts=Counter(r['status'] for r in rows)
    known=[r for r in rows if r['status']=='resolved'];n=len(known)
    v=np.array([r['net'] for r in known],dtype=float)
    monthly=defaultdict(list);contexts=defaultdict(list);overlap=defaultdict(list)
    for r in known:
        monthly[r['day'][:6]].append(float(r['net']))
        contexts[r['context']].append(float(r['net']))
        overlap[r['overlap']].append(float(r['net']))
    def group_summary(g):
        return {k:dict(n=len(x),mean_pct=float(np.mean(x)),win_pct=100*sum(y>0 for y in x)/len(x)) for k,x in sorted(g.items())}
    tail=max(1,math.ceil(.05*n)) if n else 0
    return dict(entries=len(rows),resolved=n,statuses=dict(counts),
        median_pct=float(np.median(v)) if n else None,
        p10_pct=float(np.quantile(v,.1)) if n else None,
        p90_pct=float(np.quantile(v,.9)) if n else None,
        top5pct_removed_mean_pct=float(np.mean(np.sort(v)[:-tail])) if n>tail else None,
        adverse5_pct=100*sum(int(r['mae']<=-5) for r in known)/n if n else None,
        unknown_minus100_sensitivity_pct=(float(v.sum())-100*counts['unknown'])/(n+counts['unknown']) if n+counts['unknown'] else None,
        stock_concentration=leave_one_group(known,'code'),session_concentration=leave_one_group(known,'day'),
        month_count=len(monthly),positive_month_count=sum(int(np.mean(x)>0) for x in monthly.values()),
        monthly=group_summary(monthly),signal_context=group_summary(contexts),union_component_overlap=group_summary(overlap),
        sensitivity_not_confidence_interval=True)

class OutcomeAudit:
    def __init__(self):self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net,mae,g,i,m):
        require(status in ('resolved','pending','unknown','split_boundary'),'AUDIT_STATUS')
        require((status=='resolved')==(net is not None and mae is not None),'AUDIT_OUTCOME')
        if status=='resolved':require(math.isfinite(net) and math.isfinite(mae),'AUDIT_NUMBER')
        # Fixed signal-day price change bins. No new selection/filter.
        move=100*(float(g.close.iloc[i])/float(g.close.iloc[i-1])-1)
        context='nonpositive' if move<=0 else 'up_to_3pct' if move<=3 else 'above_3pct'
        if rule.endswith('_union'):
            names=('down_reclaim_control','down_failed_break','down_confirmed_break') if rule.startswith('down') else ('side_release_control','side_retest','side_support_reclaim')
            overlap='+'.join(k for k in names if bool(m[k].iloc[i]))
            require(bool(overlap),'UNION_COMPONENT')
        else:overlap='not_union'
        row=dict(code=code,day=day,status=status,net=net,mae=mae,context=context,overlap=overlap)
        for period in (phase(day),day[:4]):self.rows[(market,period,rule)].append(row)
    def report(self,results):
        out=[]
        for r in results:
            key=tuple(r[k] for k in ('market','period','rule'))
            q=describe(self.rows.get(key,[]))
            require(q['entries']==r['entries'] and q['resolved']==r['resolved'],'AUDIT_RECONCILIATION')
            for state in ('pending','unknown','split_boundary'):
                require(q['statuses'].get(state,0)==r[state],'AUDIT_STATUS_RECONCILIATION')
            out.append(dict(market=key[0],period=key[1],rule=key[2],**q))
        return dict(state='DESCRIPTIVE_ONLY',signal_authorized=False,orders_enabled=False,
            independent_holdout=False,raw_symbol_identifiers_exported=False,results=out)
