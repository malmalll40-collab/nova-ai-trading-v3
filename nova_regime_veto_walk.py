"""Offline annual walk-forward veto research. Never a production selector."""
import argparse,json,math
from pathlib import Path
import numpy as np
import pandas as pd
import nova_composite_discovery as cd
import nova_dual_signal_research as dual
RULES=('strength_compression','midrange_reclaim','highrange_volume','floor_reversal','quiet_accumulation','relative_turn','union')
ARMS=('parent','veto1','veto2')
YEARS=tuple(range(2017,2027))
REVIEW=(2024,2025,2026)
POLICY=dict(version='REGIME_VETO_WALK_V1',recent_years=3,long_start=2017,min_known=50,min_coverage=.95,min_clean_retention=.70,min_signal_days=15,unknown_loss_pct=-100,stress_bps_per_side=50,hold_sessions=5)
def tally(f,mask):
    a=f[mask];k=a[a.known]
    return dict(known=len(k),unknown=int(a.unknown.sum()),excluded=int(a.excluded.sum()),clean=int(k.clean.sum()),adverse=int(k.mae.le(-5).sum()),stress_sum=float(k.stress.sum()),signal_days=int(k.day.nunique()))
def combine(rows):
    keys=('known','unknown','excluded','clean','adverse','stress_sum','signal_days')
    q={k:sum(r[k] for r in rows) for k in keys};n=q['known'];u=q['unknown']
    q.update(coverage=n/(n+u) if n+u else None,stress_mean=q['stress_sum']/n if n else None,conservative=(q['stress_sum']-100*u)/(n+u) if n+u else None,adverse_rate=q['adverse']/n if n else None)
    return q
def passes(a,b):
    for v in (a,b):
        if v['known']<POLICY['min_known'] or v['signal_days']<POLICY['min_signal_days'] or v['coverage'] is None or v['coverage']<POLICY['min_coverage']:return False
    return (b['clean']>0 and a['clean']/b['clean']>=POLICY['min_clean_retention'] and a['adverse_rate']<=b['adverse_rate'] and a['conservative']>0 and a['conservative']>b['conservative'])
def choose(rows,m,reg,rule,year):
    windows=(range(year-3,year),range(POLICY['long_start'],year));checks={}
    for arm in ARMS[1:]:
        checks[arm]=[]
        for years in windows:
            a=combine([rows[m,reg,rule,y,arm] for y in years]);b=combine([rows[m,reg,rule,y,'parent'] for y in years])
            checks[arm].append(dict(candidate=a,parent=b,passed=passes(a,b)))
    eligible=[a for a in ARMS[1:] if all(q['passed'] for q in checks[a])]
    selected=min(eligible,key=lambda a:(-checks[a][0]['candidate']['conservative'],a)) if eligible else 'parent'
    return selected,checks
def replay(rows):
    expected={(m,g,r,y,a) for m in cd.MARKETS for g in ('A','D','S') for r in RULES for y in YEARS for a in ARMS}
    if set(rows)!=expected:raise ValueError('GRID')
    for key,q in rows.items():
        for k in ('known','unknown','excluded','clean','adverse','signal_days'):
            if type(q[k]) is not int or q[k]<0:raise ValueError('COUNTS')
        if q['clean']>q['known'] or q['adverse']>q['known'] or q['signal_days']>q['known'] or not math.isfinite(q['stress_sum']) or (not q['known'] and q['stress_sum']!=0):raise ValueError('OUTCOME')
        base=rows[(*key[:-1],'parent')]
        if any(q[k]>base[k] for k in ('known','unknown','excluded','clean','adverse','signal_days')):raise ValueError('SUBSET')
    out=[]
    for m in cd.MARKETS:
        for g in ('A','D','S'):
            for r in RULES:
                for y in REVIEW:
                    arm,checks=choose(rows,m,g,r,y)
                    out.append(dict(market=m,regime=g,rule=r,year=y,arm=arm,checks=checks,selected=combine([rows[m,g,r,y,arm]]),parent=combine([rows[m,g,r,y,'parent']])))
    return out
def evaluate(cal,frames):
    rows={};coverage={}
    for m,raw in frames.items():
        f=pd.concat([dual.risk_features(g) for g in cd.segments(raw,cal)],ignore_index=True)
        peer=f.groupby('day').ret5;f['strength']=peer.rank(pct=True).ge(.8)&peer.transform('count').ge(30)
        med=f.groupby('day').ret20.agg(['median','count']).reindex(cal).shift();reg=pd.Series(np.select([med['count'].lt(30)|med['median'].isna(),med['median'].gt(.03),med['median'].lt(-.03)],['U','A','D'],default='S'),index=cal)
        f['regime']=f.day.map(reg);f=f[f.safe&f.regime.ne('U')].copy();end=f.seq.add(5).map(dict(enumerate(cal)));f['excluded']=end.isna()|end.str[:4].ne(f.day.str[:4])|((f.day<='20231124')&end.gt('20231124'))
        f['known']=~f.excluded&f.stress.notna()&f.mae.notna()&f.net.notna();f['unknown']=~f.excluded&~f.known;f['clean']=f.known&f.net.ge(3)&f.mae.gt(-5)
        coverage[m]=dict(eligible=len(f),known=int(f.known.sum()),unknown=int(f.unknown.sum()),excluded=int(f.excluded.sum()))
        for y in YEARS:
            for g in ('A','D','S'):
                x=f[f.day.str[:4].eq(str(y))&f.regime.eq(g)]
                masks=cd.masks(x);masks['union']=pd.DataFrame(masks).any(axis=1);votes=x[dual.RISK].sum(axis=1)
                for rule,parent in masks.items():
                    for arm,mask in [('parent',parent),('veto1',parent&x.risk_ready&votes.lt(1)),('veto2',parent&x.risk_ready&votes.lt(2))]:rows[m,g,rule,y,arm]=tally(x,mask)
    trace=replay(rows)
    return dict(state='REGIME_VETO_WALK_RESEARCH_ONLY',policy=POLICY,sessions=len(cal),first=cal[0],last=cal[-1],coverage=coverage,trace=trace,selected_cells=sum(x['arm']!='parent' for x in trace),parent_cells=sum(x['arm']=='parent' for x in trace),annual_rows=[dict(market=k[0],regime=k[1],rule=k[2],year=k[3],arm=k[4],**v) for k,v in sorted(rows.items())],regime='lagged fixed cohort median, not official index',overlapping_opportunities=True,independent_holdout=False,adjusted_prices_verified=False,signal_authorized=False,orders_enabled=False,db_write=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('annual');p.add_argument('recent');p.add_argument('output');a=p.parse_args();days,frames=cd.load(a.annual,a.recent);q=evaluate(days,frames);Path(a.output).write_text(json.dumps(q,allow_nan=False,indent=2));print('COMPLETE',q['selected_cells'],q['parent_cells'],flush=True)
