"""Research-only causal regime gate for aggregated PPS shape cohorts."""
import csv,json,math,statistics,sys
from collections import defaultdict
from pathlib import Path
VERSION='NOVA-AAE-REGIME-WALK-V1'
WINDOWS=(252,756,2450)
MIN_DAYS=30
MIN_KNOWN=100

def mean(xs):return statistics.fmean(xs) if xs else None

def eligible(history):
    n=sum(x['n'] for x in history);known=sum(x['known'] for x in history)
    if len(history)<MIN_DAYS or known<MIN_KNOWN or not n or known/n<.95:return False
    if any(not x['known'] or not math.isfinite(x['other_net']) or not math.isfinite(x['other_bad']) for x in history):return False
    return mean([x['stress'] for x in history])>0 and mean([x['net']-x['other_net'] for x in history])>0 and mean([x['bad']-x['other_bad'] for x in history])<=0

def replay(rows,days):
    if days!=sorted(set(days)):raise ValueError('calendar')
    seq={d:i for i,d in enumerate(days)};seen=set();by=defaultdict(list)
    for x in rows:
        k=(x['day'],x['market']);i=seq[x['day']]
        if k in seen or i==0 or x['source_day']!=days[i-1] or x['market'] not in ('KOSPI','KOSDAQ') or x['regime'] not in ('UP','DOWN','SIDEWAYS'):raise ValueError('context identity')
        seen.add(k)
        if not 0<=x['known']<=x['n'] or x['n']<=0:raise ValueError('counts')
        if x['known'] and not all(math.isfinite(x[k]) for k in ('net','stress','bad','win')):raise ValueError('outcomes')
        if i+5>=len(days) and x['known']:raise ValueError('unmatured')
        by[x['market'],x['regime']].append(x)
    for h in by.values():h.sort(key=lambda x:x['day'])
    trace=[]
    for x in sorted(rows,key=lambda x:(x['day'],x['market'])):
        i=seq[x['day']]
        if i+5>=len(days):continue
        hist=[z for z in by[x['market'],x['regime']] if seq[z['day']]+5<i]
        scopes=[[z for z in hist if seq[z['day']]>=i-w] for w in WINDOWS]
        checks=[eligible(h) for h in scopes]
        trace.append(dict(day=x['day'],market=x['market'],regime=x['regime'],latest_train_exit=days[seq[hist[-1]['day']]+5] if hist else None,passes=checks,choose=all(checks),n=x['n'],known=x['known'],net=x['net'],stress=x['stress'],win=x['win'],bad=x['bad']))
    return trace

def summary(trace):
    def stats(a):
        k=[x for x in a if x['known']];n=sum(x['n'] for x in a);known=sum(x['known'] for x in a)
        return dict(market_days=len(a),known_days=len(k),candidate_rows=n,known_rows=known,mean_net=mean([x['net'] for x in k]),mean_stress=mean([x['stress'] for x in k]),mean_win_pct=mean([100*x['win'] for x in k]),mean_mae3_pct=mean([100*x['bad'] for x in k]))
    a=[x for x in trace if x['choose']];return dict(baseline=stats(trace),adaptive=stats(a),individual_window_passes={str(w):sum(x['passes'][i] for x in trace) for i,w in enumerate(WINDOWS)},abstained_market_days=len(trace)-len(a),common_known_market_days=sum(bool(x['known']) for x in trace),adaptive_opportunity_mean=mean([x['net'] if x['choose'] else 0. for x in trace if x['known']]),note='Equal market-day cohort averages, not portfolio or individual ranking; zero for deliberate abstention on common known days only.')

def self_test():
    from datetime import date,timedelta
    days=[(date(2020,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
    a=[dict(day=d,market='KOSPI',regime='UP',source_day=days[i-1],n=10,known=10,net=2.,stress=1.,win=.6,bad=.2,other_net=0.,other_bad=.3) for i,d in enumerate(days) if 0<i<len(days)-5]
    t=replay(a,days);assert not t[33]['choose'] and t[35]['choose'];assert t[35]['latest_train_exit']<t[35]['day']
    b=[dict(x,net=-20.) if x['day']>=t[35]['day'] else x for x in a];assert replay(b,days)[35]['passes']==t[35]['passes']
    try:replay([dict(a[0],source_day=a[0]['day'])],days)
    except ValueError:pass
    else:raise AssertionError('future context')
    assert summary(t)['adaptive']['market_days']>0
    print('AAE_REGIME_WALK_OK')

def run(root):
    root=Path(root);days=json.loads((root/'aae_etf_work/days.json').read_text());work=root/'aae_cross_work';stocks={};ctx=[]
    for m in ('KOSPI','KOSDAQ'):
        for x in csv.DictReader((work/f'{m}.csv').open()):
            k=(x['day'],m,x['pps']=='True')
            if k in stocks:raise ValueError('duplicate stock')
            stocks[k]={**{k:int(x[k]) for k in ('n','known')},**{k:float(x[k]) if x[k] else math.nan for k in ('net','stress','win','bad')}}
    for x in csv.DictReader((work/'context.csv').open()):
        k=(x['day'],x['market']);p=stocks.get((*k,True));n=stocks.get((*k,False))
        if p is not None and n is not None:ctx.append(dict(day=k[0],market=k[1],source_day=x['source_day'],regime=x['regime'],**p,other_net=n['net'],other_bad=n['bad']))
    t=replay(ctx,days);out=dict(version=VERSION,windows=list(WINDOWS),min_days=MIN_DAYS,min_known=MIN_KNOWN,retrospective_only=True,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False,source_verified_by_module=False,summary=summary(t),by_period={str(y):summary([x for x in t if lo<=x['day']<=hi]) for y,lo,hi in [(2019,'20161128','20191231'),(2023,'20200101','20231231'),(2026,'20240101','20261125')]},by_regime={r:summary([x for x in t if x['regime']==r]) for r in ('UP','DOWN','SIDEWAYS')})
    return out
if __name__=='__main__':
    if '--test' in sys.argv:self_test()
    else:print(json.dumps(run(sys.argv[1]),indent=2,allow_nan=False))
