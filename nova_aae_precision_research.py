"""Precision Union V14 research-only gate and frozen ten-session path evaluator.
No network, DB, schedule, receipt creation, promotion or trading.
"""
import hashlib,json,math,re,sys
from datetime import date
DRAFT_SHA='cfcc0f77790ca2c72aa6c670bcad445f7047d403510aaf3381145fe44af2864b'
H=10; FEE=.0015; STRESS=.003; TARGET=1.05*(1+FEE)/(1-FEE); STOP=.97

def require(ok,why):
    if not ok:raise ValueError(why)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def preflight():
    return dict(version='NOVA-AAE-PRECISION-V14',draft_manifest_sha256=DRAFT_SHA,state='BLOCKED_RESEARCH_ONLY',blockers=['TEN_YEAR_PRIVATE_HISTORY_RUNTIME_SOURCE_NOT_CONNECTED','ETF_PROXY_LIVE_SOURCE_PARITY_UNVERIFIED','OFFICIAL_CALENDAR_AND_PUBLICATION_UNVERIFIED','EXTERNAL_ARTIFACT_TIMESTAMP_ADAPTER_UNVERIFIED','SEPARATE_APPEND_ONLY_STORAGE_UNVERIFIED','ACTIVE_MANIFEST_NOT_FROZEN'],capture_enabled=False,prospective_receipt=False,training_started=False,live_promotion_authorized=False,orders_enabled=False)
def checked_draft(doc):
    require(doc['sha256']==DRAFT_SHA and digest(doc['manifest'])==DRAFT_SHA,'unrecognized draft')
    require(doc['manifest']['activation_authorized'] is False,'draft activation')
    return preflight()
def valid_day(d):
    return isinstance(d,str) and re.fullmatch(r'\d{8}',d) and date.fromisoformat(d).strftime('%Y%m%d')==d

def evaluate_path(code,market,days,rows):
    """Pure hypothetical path from decision day plus ten exact later sessions.
    Caller must authenticate inventory, dates, and raw source separately.
    No early success if any observation in the full path is missing/discontinuous.
    """
    require(isinstance(code,str) and re.fullmatch('[0-9A-Z]{6}',code) and market in ('KOSPI','KOSDAQ'),'identity')
    require(len(days)==H+1 and days==sorted(set(days)) and all(valid_day(d) for d in days),'calendar')
    unknown=lambda reason:dict(status='UNKNOWN',reason=reason,kind=None,net=None,stress=None,upper=None,time=None,amb=None,gap=None)
    by={}
    for r in rows:
        require(r['code']==code and r['market']==market and r['day'] in days and r['day'] not in by,'row identity/duplicate')
        by[r['day']]=r
    if set(by)!=set(days):return unknown('MISSING_SESSION')
    q=[by[d] for d in days];prev=None
    for r in q:
        if any(type(r[k]) not in (int,float) or not math.isfinite(r[k]) for k in ('o','h','l','c','v','chg','shares','cap')):return unknown('INVALID_PRICE_OR_INVENTORY')
        o,h,l,c,v,s,cap=(r[k] for k in ('o','h','l','c','v','shares','cap'))
        if not(0<l<=min(o,c) and h>=max(o,c) and v>0 and s>0 and cap==c*s):return unknown('INVALID_PRICE_OR_INVENTORY')
        if prev and (c-r['chg']!=prev['c'] or s!=prev['shares']):return unknown('DISCONTINUOUS_PATH')
        prev=r
    buy=q[1]['o'];kind=0;when=H;amb=gap=False;price=upper=q[-1]['c']/buy
    for j,r in enumerate(q[1:],1):
        o,h,l=(r[k]/buy for k in ('o','h','l'))
        if o<=STOP:kind=-1;price=upper=o;gap=True
        elif o>=TARGET:kind=1;price=upper=TARGET
        elif l<=STOP:kind=-1;price=STOP;amb=h>=TARGET;upper=TARGET if amb else STOP
        elif h>=TARGET:kind=1;price=upper=TARGET
        else:continue
        when=j;break
    return dict(status='KNOWN',reason=None,kind=kind,time=when,amb=amb,gap=gap,net=(price*(1-FEE)/(1+FEE)-1)*100,stress=(price*(1-STRESS)/(1+STRESS)-1)*100,upper=(upper*(1-FEE)/(1+FEE)-1)*100)

def self_test():
    from datetime import timedelta
    from copy import deepcopy
    ds=[(date(2030,1,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(11)]
    q=[dict(day=d,code='000001',market='KOSPI',o=100,h=100,l=100,c=100,v=100,chg=0,shares=1000,cap=100000) for d in ds]
    def run(x):return evaluate_path('000001','KOSPI',ds,x)
    assert run(q)['kind']==0
    a=deepcopy(q);a[2]['h']=110;assert run(a)['kind']==1
    a[2]['l']=90;assert run(a)['kind']==-1 and run(a)['amb']
    a[2]['o']=90;assert run(a)['gap'] and run(a)['net']<-10
    a=deepcopy(q);a[2]['o']=110;a[2]['h']=110;a[2]['l']=90;assert run(a)['kind']==1 and not run(a)['amb']
    assert run(q[:-1])['status']=='UNKNOWN'
    a=deepcopy(q);a[-1]['chg']=1;assert run(a)['reason']=='DISCONTINUOUS_PATH'
    try:run(q+[q[0]])
    except ValueError:pass
    else:raise AssertionError('duplicate accepted')
    assert not preflight()['capture_enabled'] and not preflight()['orders_enabled']
    print('PRECISION_V14_RESEARCH_TEST_OK')
if __name__=='__main__':
    if '--test' in sys.argv:self_test()
    else:print(json.dumps(preflight(),indent=2))
