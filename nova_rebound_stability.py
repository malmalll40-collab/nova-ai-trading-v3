"""Descriptive stability of fixed rebound replay entries; no fitting or promotion.
Calendar blocks include zero-entry periods. Cluster deletion is sensitivity,
not a confidence interval or independent validation. Thresholds are proposed
research floors selected after examining the prior replay.
"""
from collections import defaultdict
from math import isfinite,isclose
MARKETS=('KOSPI','KOSDAQ')
METHODS=('baseline','rebound','combined')
BLOCK=20
MIN_ENTRIES=30
MIN_YEAR_ENTRIES=10
MIN_ACTIVE_BLOCKS=10

def require(ok,code):
    if not ok:raise ValueError(code)

def metrics(rows):
    n=len(rows);s=sum(r[2] for r in rows);t=sum(r[3] for r in rows)
    return dict(entries=n,net_sum=s,stress_sum=t,mean_net_pct=s/n if n else None,
                mean_stress_pct=t/n if n else None,adverse=sum(r[4]<=-5 for r in rows))

class StabilityAudit:
    def __init__(self,days):
        require(bool(days) and days==sorted(set(days)),'CALENDAR')
        self.days=days;self.lookup={d:i for i,d in enumerate(days)}
        self.rows=defaultdict(list);self.seen=set()

    def observer(self,market):
        require(market in MARKETS,'MARKET')
        def record(method,day,code,net,stress,mae):
            require(method in METHODS and day in self.lookup and all(isfinite(x) for x in (net,stress,mae)) and stress<=net,'ENTRY')
            key=(market,method,day,code)
            require(key not in self.seen,'DUPLICATE_ENTRY')
            self.seen.add(key);self.rows[(market,method)].append((day,code,net,stress,mae))
        return record

    def report(self,reports):
        out={}
        # 2023 is a warm-up-only partial year for the pinned 729-session archive.
        # Use each evaluation year represented by the existing decision denominator.
        for market in MARKETS:
            out[market]={}
            for method in METHODS:
                rows=self.rows[(market,method)]
                ref=reports[market]['results'];aggregate=ref.get(method+'_all',{'entries':0,'net_sum':0,'stress_sum':0,'adverse':0})
                m=metrics(rows)
                require(all(isclose(m[k],aggregate[k],rel_tol=1e-9,abs_tol=1e-7) for k in ('entries','net_sum','stress_sum','adverse')),'ENTRY_RECONCILIATION')
                years=sorted(y.split('_')[-1] for y,q in ref.items() if y.startswith(method+'_') and y!=method+'_all' and q['eligible']>0)
                annual={y:metrics([r for r in rows if r[0].startswith(y)]) for y in years}
                for y,q in annual.items():
                    require(q['entries']==ref[method+'_'+y]['entries'] and isclose(q['net_sum'],ref[method+'_'+y]['net_sum'],abs_tol=1e-7),'YEAR_RECONCILIATION')
                require(sum(q['entries'] for q in annual.values())==m['entries'],'YEAR_SCOPE')
                groups=defaultdict(list)
                for r in rows:groups[self.lookup[r[0]]//BLOCK].append(r)
                leave_year={y:metrics([r for r in rows if not r[0].startswith(y)])['mean_stress_pct'] for y in years}
                leave_block=[metrics([r for r in rows if self.lookup[r[0]]//BLOCK!=b])['mean_stress_pct'] for b in groups]
                known=[v for v in leave_block if v is not None]
                reasons=[]
                if m['entries']<MIN_ENTRIES:reasons.append('TOTAL_SAMPLE_SHORT')
                if len(years)<3 or any(q['entries']<MIN_YEAR_ENTRIES for q in annual.values()):reasons.append('YEAR_SAMPLE_SHORT')
                if len(groups)<MIN_ACTIVE_BLOCKS:reasons.append('BLOCK_SAMPLE_SHORT')
                if m['mean_stress_pct'] is None or m['mean_stress_pct']<=0:reasons.append('STRESS_NONPOSITIVE')
                if not annual or any(q['mean_stress_pct'] is None or q['mean_stress_pct']<=0 for q in annual.values()):reasons.append('YEAR_STRESS_NONPOSITIVE_OR_UNKNOWN')
                if not known or len(known)!=len(leave_block) or min(known)<=0:reasons.append('BLOCK_DELETION_NONPOSITIVE_OR_UNKNOWN')
                if not leave_year or any(v is None or v<=0 for v in leave_year.values()):reasons.append('YEAR_DELETION_NONPOSITIVE_OR_UNKNOWN')
                out[market][method]=dict(aggregate=m,annual=annual,active_blocks=len(groups),
                    total_calendar_blocks=(len(self.days)+BLOCK-1)//BLOCK,
                    leave_one_year_stress_pct=leave_year,
                    worst_leave_one_block_stress_pct=min(known) if known else None,
                    proposed_research_floor_met=not reasons,reasons=reasons)
        return dict(state='RETROSPECTIVE_STABILITY_ONLY',markets=out,
                    proposed_floors=dict(min_entries=MIN_ENTRIES,min_year_entries=MIN_YEAR_ENTRIES,min_active_blocks=MIN_ACTIVE_BLOCKS,block_sessions=BLOCK),
                    thresholds_selected_after_review=True,independent_holdout=False,confidence_interval=False,
                    signal_authorized=False,orders_enabled=False)
