"""Offline retrospective transfer experiment on complete selected-lane traces."""
import argparse, json, math, hashlib
from collections import defaultdict
from datetime import datetime,date,timedelta
from pathlib import Path
from nova_aae_selected_walk import LANES,BASE,H,score,choose,picks
MARKETS=('KOSPI','KOSDAQ')
REGIMES=('UP','DOWN','SIDEWAYS','UNKNOWN')
BOUNDARY='20231127'
END='20261118'
MIN_TRAIN=1500
MIN_TEST=650
SHORT=252

def require(ok, reason):
    if not ok: raise ValueError(reason)

def day_valid(d):
    return isinstance(d,str) and len(d)==8 and datetime.strptime(d,'%Y%m%d').strftime('%Y%m%d')==d

def validate(rows,days):
    require(days==sorted(set(days)) and all(day_valid(d) for d in days),'calendar')
    seq={d:i for i,d in enumerate(days)}
    by=defaultdict(list);seen=set()
    for r in rows:
        d,m,g=r['day'],r['market'],r['regime']
        require(d in seq and seq[d]+H<len(days) and m in MARKETS and g in REGIMES and (d,m) not in seen,'row scope')
        seen.add((d,m));by[d].extend(r['rows'])
        for x in r['rows']:
            l,p=x['lanes'],x['pps_lanes'];o=x['outcome'];code=x['code']
            require(isinstance(code,str) and len(code)==6 and code.isascii() and code.isalnum(),'code')
            require(len(l)==len(set(l)) and len(p)==len(set(p)) and BASE in l and set(l)<=set(LANES[:3]) and set(p)<=set(l) and ('pro' not in l or 'energy' in l),'lanes')
            if o is not None:
                require(all(type(o[k]) in (int,float) and math.isfinite(o[k]) for k in ('net','stress')) and o['stress']<=o['net'] and type(o['bad']) is bool,'outcome')
    ds=sorted(by)
    require(bool(ds) and ds==days[seq[ds[0]]:seq[ds[-1]]+1],'missing session')
    require(all((d,m) in seen for d in ds for m in MARKETS),'missing market day')
    require(all(len(xs)<=2 and len({x['code'] for x in xs})==len(xs) for xs in by.values()),'global capacity')
    return seq,ds

def fit(rows,seq,boundary,short=False):
    i=seq[boundary]
    hist=[r for r in rows if seq[r['day']]+H<i and (not short or seq[r['day']]>=i-SHORT)]
    groups=defaultdict(list)
    for r in hist:groups[(r['market'],r['regime'])].append(r)
    policy={}
    for m in MARKETS:
        for g in REGIMES:
            h=groups[(m,g)]
            lane,reason=choose(h,h) if g!='UNKNOWN' else (BASE,'unknown_context')
            policy[m+'/'+g]=dict(lane=lane,reason=reason,training_market_days=len(h))
    return policy

def evaluate(rows,days,boundary=BOUNDARY,end=END,min_train=MIN_TRAIN,min_test=MIN_TEST):
    seq,ds=validate(rows,days)
    require(boundary in ds and end in ds and boundary<=end,'fixed test bounds')
    train=[d for d in ds if seq[d]+H<seq[boundary]]
    test=[d for d in ds if boundary<=d<=end]
    require(len(train)>=min_train and len(test)>=min_test,'insufficient complete train/test sessions')
    # Extra early dates alone cannot compensate for missing sessions; validate checked continuity.
    training_rows=[r for r in rows if seq[r['day']]+H<seq[boundary]]
    test_rows=sorted((r for r in rows if boundary<=r['day']<=end),key=lambda r:(r['day'],r['market']))
    long=fit(training_rows,seq,boundary)
    short=fit(training_rows,seq,boundary,True)
    def chosen(p):
        return [dict(r,rows=[dict(x,lanes=[BASE],pps_lanes=[]) for x in picks(r,p[r['market']+'/'+r['regime']]['lane'])]) for r in test_rows]
    a,b=chosen(long),chosen(short)
    results={k:score(v,BASE) for k,v in [('atr',test_rows),('long_history',a),('short_history',b)]}
    # Identical opportunity denominator includes genuine zero-signal rows.
    gain={k:results[k]['slot_stress']-results['atr']['slot_stress'] for k in ('long_history','short_history')}
    return dict(version='NOVA-AAE-FROZEN-TRANSFER-V1',train_start=train[0],train_last=train[-1],train_last_exit=days[seq[train[-1]]+H],train_sessions=len(train),test_start=boundary,test_end=end,test_sessions=len(test),purged_sessions=seq[boundary]-seq[train[-1]]-1,policies=dict(long_history=long,short_history=short),results=results,slot_gain_vs_atr=gain,long_minus_short_pp=gain['long_history']-gain['short_history'],static={k:score(test_rows,k) for k in LANES},by_regime={g:{k:score([r for r in v if r['regime']==g],BASE) for k,v in [('atr',test_rows),('long_history',a),('short_history',b)]} for g in REGIMES},retrospective_only=True,source_verified_by_module=False,independent_future_verified=False,training_objective_provisional=True,live_promotion_authorized=False,orders_enabled=False,denominator='two opportunity slots per market-day, unknown stress sensitivity -100%, not portfolio return')

def self_test():
    days=[(date(2020,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(400)]
    rows=[]
    for d in days[:-H]:
        rows.extend([dict(day=d,market='KOSPI',regime='UP',rows=[dict(code='000001',lanes=['atr','energy'],pps_lanes=[],outcome=dict(net=3.,stress=2.7,bad=False)),dict(code='000002',lanes=['atr'],pps_lanes=[],outcome=dict(net=-3.,stress=-3.3,bad=True))]),dict(day=d,market='KOSDAQ',regime='UP',rows=[])])
    start,end=days[300],days[390]
    q=evaluate(rows,days,start,end,200,80)
    assert q['train_last_exit']<start and q['purged_sessions']==5
    assert q['policies']['long_history']['KOSPI/UP']['lane']=='energy'
    assert q['slot_gain_vs_atr']['long_history']>0
    changed=[dict(r,rows=[dict(x,outcome=dict(net=-50.,stress=-51.,bad=True)) for x in r['rows']]) if r['day']>=start else r for r in rows]
    assert evaluate(changed,days,start,end,200,80)['policies']==q['policies']
    for bad in (rows[1:],rows[:100]+rows[102:]):
        try:evaluate(bad,days,start,end,200,80)
        except ValueError:pass
        else:raise AssertionError('incomplete trace accepted')
    try:evaluate(rows,days,start,end,350,80)
    except ValueError:pass
    else:raise AssertionError('insufficient training accepted')
    assert not q['live_promotion_authorized'] and not q['independent_future_verified']
    print('AAE_FROZEN_TRANSFER_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--input');p.add_argument('--out');a=p.parse_args()
    if a.test:self_test()
    else:
        require(a.input and a.out,'input/output required')
        raw=Path(a.input).read_bytes();data=json.loads(raw)
        q=evaluate(data['rows'],data['days'])
        q['input_sha256']=hashlib.sha256(raw).hexdigest()
        with Path(a.out).open('x',encoding='utf-8') as f:json.dump(q,f,indent=2,allow_nan=False)
        print('AAE_FROZEN_TRANSFER_RETROSPECTIVE_ONLY')
