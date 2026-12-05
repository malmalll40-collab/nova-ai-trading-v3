"""Offline AAE strategy review. Never changes the live champion or submits orders."""
import argparse, hashlib, json, math
from pathlib import Path
from datetime import date,timedelta
VERSION='NOVA-AAE-CHAMPION-REVIEW-V1'
BASE='atr'
LANES=('energy','pro','atr_pps','energy_pps','pro_pps','adaptive')
MIN_KNOWN=50; MIN_DAYS=30; MIN_COVERAGE=.95; MIN_SLOT_GAIN=.05

def require(ok, reason):
    if not ok: raise ValueError(reason)
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def finite(x): return type(x) in (float,int) and math.isfinite(x)
def validate(s,slots):
    n,k,u,d=(s[x] for x in ('n','known','unknown','signal_days'))
    require(all(type(x) is int for x in (n,k,u,d)) and 0<=k<=n<=slots and u==n-k and 0<=d<=n and (d>0)==(n>0),'counts')
    for f in ('net','stress','win_pct','mae3_pct'):
        require(finite(s[f]) if k else s[f] is None,'metric coverage')
    require(finite(s['slot_stress']),'slot metric')
    if k:
        require(0<=s['win_pct']<=100 and 0<=s['mae3_pct']<=100 and s['stress']<=s['net'],'metric bounds')
    require((finite(s['conservative_bad_pct']) and 0<=s['conservative_bad_pct']<=100) if n else s['conservative_bad_pct'] is None,'risk bounds')
    expected=((s['stress'] or 0)*k-100*u)/slots
    require(math.isclose(s['slot_stress'],expected,rel_tol=1e-10,abs_tol=1e-10),'common slot denominator')
    if n:
        expected_risk=((s['mae3_pct'] or 0)*k+100*u)/n
        require(math.isclose(s['conservative_bad_pct'],expected_risk,rel_tol=1e-10,abs_tol=1e-10),'conservative risk')

def review(report):
    require(report['version']=='NOVA-AAE-SELECTED-WALK-V1' and report['retrospective_only'] is True and report['independent_future_verified'] is False and report['live_promotion_authorized'] is False and report['orders_enabled'] is False,'research provenance')
    m=report['market_days'];require(type(m) is int and m>0 and len(report['trace'])==m,'market day scope')
    keys=[(x['day'],x['market']) for x in report['trace']];require(len(set(keys))==m,'duplicate market day')
    require(all(x['market'] in ('KOSPI','KOSDAQ') and date.fromisoformat(x['day']).strftime('%Y%m%d')==x['day'] and (x['latest_train_exit'] is None or (date.fromisoformat(x['latest_train_exit']).strftime('%Y%m%d')==x['latest_train_exit'] and x['latest_train_exit']<x['day'])) for x in report['trace']),'trace scope')
    require(set(report['static'])=={BASE,*LANES[:-1]} and report['baseline']==report['static'][BASE],'baseline parity')
    require(report['first_day']==min(x[0] for x in keys) and report['last_day']==max(x[0] for x in keys),'date scope')
    b=report['baseline'];validate(b,2*m);require(b['known']>=MIN_KNOWN and b['signal_days']>=MIN_DAYS and b['known']/b['n']>=MIN_COVERAGE,'baseline support')
    out={}
    for lane in LANES:
        a=report['adaptive'] if lane=='adaptive' else report['static'][lane];validate(a,2*m);why=[];gain=a['slot_stress']-b['slot_stress']
        if a['known']<MIN_KNOWN or a['signal_days']<MIN_DAYS:why.append('SAMPLE')
        if not a['n'] or a['known']/a['n']<MIN_COVERAGE:why.append('COVERAGE')
        if a['net'] is None or a['net']<=0 or a['stress']<=0:why.append('NONPOSITIVE_RETURN')
        if gain<MIN_SLOT_GAIN:why.append('OPPORTUNITY_GAIN')
        if a['win_pct'] is None or a['win_pct']<b['win_pct']:why.append('PRECISION')
        if a['conservative_bad_pct'] is None or a['conservative_bad_pct']>b['conservative_bad_pct']:why.append('DOWNSIDE')
        out[lane]=dict(status='RESEARCH_REVIEW_ONLY' if not why else 'HOLD',failures=why,slot_gain_pp=gain,known=a['known'],mean_net_pct=a['net'],win_pct=a['win_pct'],conservative_bad_pct=a['conservative_bad_pct'],promotion_blockers=['PAIRED_UNCERTAINTY_NOT_AVAILABLE','OLDER_PERIOD_SELECTED_TRACE_NOT_VERIFIED','INDEPENDENT_FUTURE_EVIDENCE_NOT_AVAILABLE'],live_promotion_authorized=False)
    return dict(version=VERSION,input_sha256=digest(report),comparison_baseline=BASE,scope={'first_day':report['first_day'],'last_day':report['last_day'],'market_days':m,'slots':2*m},thresholds=dict(min_known=MIN_KNOWN,min_days=MIN_DAYS,min_coverage=MIN_COVERAGE,min_slot_gain_pp=MIN_SLOT_GAIN),provisional=True,source_authenticated_by_module=False,results=out,live_promotion_authorized=False,orders_enabled=False)

def append_review(chain, payload):
    verify_chain(chain)
    require(payload.get('live_promotion_authorized') is False and payload.get('orders_enabled') is False,'research only')
    event=dict(sequence=len(chain)+1,previous_sha256=chain[-1]['sha256'] if chain else None,payload=json.loads(json.dumps(payload,allow_nan=False)))
    return [*chain,dict(event,sha256=digest(event))]
def verify_chain(chain):
    previous=None
    for i,event in enumerate(chain,1):
        require(set(event)=={'sequence','previous_sha256','payload','sha256'} and event['sequence']==i and event['previous_sha256']==previous,'chain order')
        require(event['payload'].get('live_promotion_authorized') is False and event['payload'].get('orders_enabled') is False,'research only')
        require(digest({k:v for k,v in event.items() if k!='sha256'})==event['sha256'],'chain digest');previous=event['sha256']
    return previous

def restore_preview(chain, target_sha):
    """Preview immutable review record restoration, not a live strategy rollback."""
    verify_chain(chain);matches=[e for e in chain if e['sha256']==target_sha]
    require(len(matches)==1,'unknown restore target')
    return dict(status='REVIEW_RECORD_RESTORE_PREVIEW',target_sha256=target_sha,payload=matches[0]['payload'],live_rollback_authorized=False,live_promotion_authorized=False,orders_enabled=False)

def self_test():
    from copy import deepcopy
    s=dict(n=100,known=100,unknown=0,signal_days=50,net=1.,stress=.7,win_pct=55.,mae3_pct=40.,conservative_bad_pct=40.,slot_stress=.35)
    a=dict(s,net=2.,stress=1.7,win_pct=60.,mae3_pct=35.,conservative_bad_pct=35.,slot_stress=.85)
    days=[(date(2020,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(50)]
    r=dict(version='NOVA-AAE-SELECTED-WALK-V1',retrospective_only=True,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False,market_days=100,first_day=days[0],last_day=days[-1],trace=[dict(day=d,market=m,latest_train_exit=None) for d in days for m in ('KOSPI','KOSDAQ')],baseline=s,static={k:a for k in LANES[:-1]}|{BASE:s},adaptive=s)
    q=review(r);assert q['results']['energy']['status']=='RESEARCH_REVIEW_ONLY' and q['results']['adaptive']['status']=='HOLD' and not q['live_promotion_authorized']
    chain=append_review([],q);chain=append_review(chain,q);assert restore_preview(chain,chain[0]['sha256'])['live_rollback_authorized'] is False
    bad=deepcopy(chain);bad[0]['payload']['version']='changed'
    try:verify_chain(bad)
    except ValueError:pass
    else:raise AssertionError('tampered chain')
    r['adaptive']=dict(s,slot_stress=9.)
    try:review(r)
    except ValueError:pass
    else:raise AssertionError('denominator tampering')
    print('AAE_CHAMPION_REVIEW_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--report');p.add_argument('--out');a=p.parse_args()
    if a.test:self_test()
    else:
        require(a.report and a.out,'report/output required');r=review(json.loads(Path(a.report).read_text()));chain=append_review([],r)
        with Path(a.out).open('x',encoding='utf-8') as f:json.dump(dict(review=r,ledger=chain,restore_preview=restore_preview(chain,chain[0]['sha256'])),f,indent=2,ensure_ascii=False,allow_nan=False)
