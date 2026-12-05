"""Research-only selected-lane walk-forward policy; no operational promotion."""
import json, math, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path
VERSION='NOVA-AAE-SELECTED-WALK-V1'
LANES=('atr','energy','pro','atr_pps','energy_pps','pro_pps')
BASE='atr'; H=5; RECENT=252; MIN_RECENT=20; MIN_LONG=40

def picks(row,lane):
    name=lane.removesuffix('_pps'); key='pps_lanes' if lane.endswith('_pps') else 'lanes'
    return [x for x in row['rows'] if name in x[key]]

def score(history,lane):
    rows=[x for r in history for x in picks(r,lane)];known=[x['outcome'] for x in rows if x['outcome'] is not None];n=len(rows);k=len(known);slots=2*len(history)
    return dict(n=n,known=k,unknown=n-k,signal_days=sum(bool(picks(r,lane)) for r in history),net=statistics.fmean(x['net'] for x in known) if k else None,stress=statistics.fmean(x['stress'] for x in known) if k else None,win_pct=100*sum(x['net']>0 for x in known)/k if k else None,mae3_pct=100*sum(x['bad'] for x in known)/k if k else None,slot_stress=(sum(x['stress'] for x in known)-100*(n-k))/slots if slots else None,conservative_bad_pct=100*(sum(x['bad'] for x in known)+n-k)/n if n else None)

def supported(s,n):
    return s['known']>=n and s['signal_days']>=12 and s['known']/s['n']>=.95

def choose(recent,long):
    a={k:score(recent,k) for k in LANES};b={k:score(long,k) for k in LANES}
    if not supported(a[BASE],MIN_RECENT) or not supported(b[BASE],MIN_LONG):return BASE,'insufficient_baseline'
    q=[]
    for lane in LANES[1:]:
        if not supported(a[lane],MIN_RECENT) or not supported(b[lane],MIN_LONG):continue
        if any(t[lane]['slot_stress']<=0 or t[lane]['conservative_bad_pct']>t[BASE]['conservative_bad_pct'] for t in (a,b)):continue
        gain=.6*(a[lane]['slot_stress']-a[BASE]['slot_stress'])+.4*(b[lane]['slot_stress']-b[BASE]['slot_stress'])
        if gain>=.05:q.append((gain,-LANES.index(lane),lane))
    return (max(q)[-1],'weighted_alternative') if q else (BASE,'no_qualified_alternative')

def replay(rows,days):
    if not days or days!=sorted(set(days)):raise ValueError('calendar')
    seq={d:i for i,d in enumerate(days)};seen=set();by=defaultdict(list);daily=defaultdict(list)
    for r in rows:
        d,m,g=r['day'],r['market'],r['regime'];k=(d,m)
        if k in seen or d not in seq or seq[d]+H>=len(days) or m not in ('KOSPI','KOSDAQ') or g not in ('UP','DOWN','SIDEWAYS','UNKNOWN'):raise ValueError('scope')
        seen.add(k);daily[d].extend(r['rows']);codes=set()
        for x in r['rows']:
            l,p=set(x['lanes']),set(x['pps_lanes']);o=x['outcome']
            if x['code'] in codes or 'atr' not in l or not l<=set(LANES[:3]) or not p<=l or ('pro' in l and 'energy' not in l):raise ValueError('lane identity')
            codes.add(x['code'])
            if o is not None and (not all(math.isfinite(o[k]) for k in ('net','stress')) or type(o['bad']) is not bool):raise ValueError('outcome')
        by[m,g].append(r)
    ds=sorted(daily)
    if not ds or ds!=days[seq[ds[0]]:seq[ds[-1]]+1] or any((d,m) not in seen for d in ds for m in ('KOSPI','KOSDAQ')):raise ValueError('missing market day')
    if any(len(v)>2 or len({x['code'] for x in v})!=len(v) for v in daily.values()):raise ValueError('two-slot cap')
    for h in by.values():h.sort(key=lambda x:x['day'])
    trace=[]
    for r in sorted(rows,key=lambda x:(x['day'],x['market'])):
        i=seq[r['day']];hist=[x for x in by[r['market'],r['regime']] if seq[x['day']]+H<i]
        recent=[x for x in hist if seq[x['day']]>=i-RECENT]
        lane,reason=choose(recent,hist) if r['regime']!='UNKNOWN' else (BASE,'unknown_context')
        trace.append(dict(day=r['day'],market=r['market'],regime=r['regime'],lane=lane,reason=reason,latest_train_exit=days[seq[hist[-1]['day']]+H] if hist else None))
    return trace

def report(rows,days):
    trace=replay(rows,days);lookup={(r['day'],r['market']):r for r in rows};chosen=[]
    for t in trace:
        r=lookup[t['day'],t['market']];chosen.append(dict(r,rows=[dict(x,lanes=['atr'],pps_lanes=[]) for x in picks(r,t['lane'])]))
    a,b=score(chosen,BASE),score(rows,BASE)
    return dict(version=VERSION,first_day=trace[0]['day'],last_day=trace[-1]['day'],market_days=len(trace),policy_counts=dict(Counter(x['lane'] for x in trace)),reasons=dict(Counter(x['reason'] for x in trace)),baseline=b,adaptive=a,static={k:score(rows,k) for k in LANES},slot_stress_gain=a['slot_stress']-b['slot_stress'],by_regime={g:dict(baseline=score([r for r in rows if r['regime']==g],BASE),adaptive=score([r for r in chosen if r['regime']==g],BASE)) for g in ('UP','DOWN','SIDEWAYS','UNKNOWN')},trace=trace,weights={'recent':.6,'expanding':.4},recent_sessions=RECENT,thresholds_provisional=True,retrospective_only=True,independent_future_verified=False,source_verified_by_module=False,live_promotion_authorized=False,orders_enabled=False,denominator='two opportunity slots per market-day; not a portfolio return; unknown stress penalized -100%')

def self_test():
    from datetime import date,timedelta
    days=[(date(2020,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(100)];rows=[]
    for d in days[:-5]:
        rows.extend([dict(day=d,market='KOSPI',regime='UP',rows=[dict(code='000001',lanes=['atr','energy'],pps_lanes=[],outcome=dict(net=3.,stress=2.7,bad=False)),dict(code='000002',lanes=['atr'],pps_lanes=[],outcome=dict(net=-3.,stress=-3.3,bad=True))]),dict(day=d,market='KOSDAQ',regime='UP',rows=[])])
    a=replay(rows,days);t=next(x for x in a if x['day']==days[60] and x['market']=='KOSPI');assert t['lane']=='energy' and t['latest_train_exit']<t['day']
    changed=[dict(r,rows=[dict(x,outcome=dict(net=-50.,stress=-51.,bad=True)) for x in r['rows']]) if r['day']>=t['day'] else r for r in rows];assert next(x for x in replay(changed,days) if x['day']==t['day'] and x['market']=='KOSPI')==t
    assert not report(rows,days)['live_promotion_authorized'];print('AAE_SELECTED_WALK_OK')

if __name__=='__main__':
    if '--test' in sys.argv:self_test()
    else:
        p=json.loads(Path(sys.argv[1]).read_text());r=report(p['rows'],p['days']);r['input_provenance']={k:v for k,v in p.items() if k not in ('rows','days')};Path(sys.argv[2]).write_text(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
