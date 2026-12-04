"""Research-only long-term PPS screen. Never authorizes live promotion."""
import argparse,json,math
from pathlib import Path
PROTOCOL='NOVA-PPS-20261205-V1'
LANES=('atr','energy','pro','core_eligible_scope')
# Proposed conservative research review thresholds, not empirically optimized.
MIN_KNOWN=50
MIN_MATCHED=30
MIN_COVERAGE=.95

def finite(x):return type(x) in (int,float) and math.isfinite(x)
def assess(report):
    if report.get('protocol')!=PROTOCOL or report.get('kind')!='OLDER_PERIOD_RETROSPECTIVE_REPLICA' or report.get('orders_enabled') is not False or report.get('production_changed') is not False:
        raise ValueError('unexpected research report')
    if set(report['lanes'])!=set(LANES):raise ValueError('lane scope')
    results={}
    for lane in LANES:
        row=report['lanes'][lane];p=row['summary']['pps'];n=row['summary']['not_pps'];r=row['robustness'];ci=r['ci'];why=[]
        for q in (p,n):
            if type(q['n']) is not int or type(q['known']) is not int or not 0<=q['known']<=q['n'] or q['unknown']!=q['n']-q['known']:raise ValueError('invalid outcome counts')
        if min(p['known'],n['known'])<MIN_KNOWN:why.append('INSUFFICIENT_KNOWN_OUTCOMES')
        if any(q['n']==0 or q['known']/q['n']<MIN_COVERAGE for q in (p,n)):why.append('INSUFFICIENT_OUTCOME_COVERAGE')
        if not finite(p['mean']) or p['mean']<=0:why.append('NONPOSITIVE_LONGTERM_NET_MEAN')
        if not finite(p['stress']) or p['stress']<=0:why.append('NONPOSITIVE_STRESS_MEAN')
        if not finite(p['mean']) or not finite(n['mean']) or p['mean']<=n['mean']:why.append('NO_INCREMENTAL_RETURN')
        if not finite(p['mae3']) or not finite(n['mae3']) or p['mae3']>n['mae3']:why.append('WORSE_DOWNSIDE_RISK')
        if type(r['matched_days']) is not int or r['matched_days']<MIN_MATCHED or not finite(r['matched_delta']) or r['matched_delta']<=0:why.append('INSUFFICIENT_MATCHED_MARKET_DAY_EVIDENCE')
        if not isinstance(ci,list) or len(ci)!=2 or not all(finite(x) for x in ci) or ci[0]<=0 or ci[0]>ci[1]:why.append('UNCERTAIN_BLOCK_BOOTSTRAP_EFFECT')
        observed={reg:q['pps']['known'] for reg,q in row['by_regime'].items()}
        results[lane]=dict(status='LONGTERM_REVIEW_CANDIDATE' if not why else 'HOLD_RESEARCH_ONLY',reasons=why,known_pps=p['known'],known_not_pps=n['known'],observed_regime_counts=observed,down_regime_supported=False,live_promotion_authorized=False)
    return dict(version='NOVA-AAE-LONGTERM-SCREEN-V1',thresholds=dict(min_known_per_group=MIN_KNOWN,min_matched_market_days=MIN_MATCHED,min_outcome_coverage=MIN_COVERAGE,bootstrap_lower_bound_strictly_positive=True),thresholds_provisional=True,requires_independent_prospective_evidence=True,requires_source_and_parity_verification=True,live_promotion_authorized=False,orders_enabled=False,lanes=results)

def self_test():
    p=dict(n=100,known=100,unknown=0,mean=2.,stress=1.7,mae3=30.)
    n=dict(n=200,known=200,unknown=0,mean=.5,stress=.2,mae3=40.)
    row=dict(summary=dict(pps=p,not_pps=n),robustness=dict(ci=[.2,2.],matched_days=60,matched_delta=1.),by_regime={'UP':{'pps':{'known':100}},'DOWN':{'pps':{'known':0}}})
    import copy
    a=dict(protocol=PROTOCOL,kind='OLDER_PERIOD_RETROSPECTIVE_REPLICA',orders_enabled=False,production_changed=False,lanes={k:copy.deepcopy(row) for k in LANES})
    q=assess(a);assert all(x['status']=='LONGTERM_REVIEW_CANDIDATE' and not x['live_promotion_authorized'] for x in q['lanes'].values()) and not q['live_promotion_authorized']
    a['lanes']['atr']['robustness']['ci']=[-.1,2.];assert assess(a)['lanes']['atr']['status']=='HOLD_RESEARCH_ONLY'
    a['lanes']['pro']['summary']['pps']['mean']=-1.;assert 'NONPOSITIVE_LONGTERM_NET_MEAN' in assess(a)['lanes']['pro']['reasons']
    a['lanes']['energy']['summary']['pps']['known']=40
    try:assess(a)
    except ValueError:pass
    else:raise AssertionError('inconsistent count accepted')
    print('AAE_LONGTERM_SCREEN_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--report');p.add_argument('--out');a=p.parse_args()
    if a.test:self_test()
    else:
        if not a.report or not a.out:raise ValueError('report and output required')
        q=assess(json.loads(Path(a.report).read_text(encoding='utf-8')))
        with Path(a.out).open('x',encoding='utf-8') as f:json.dump(q,f,indent=2,allow_nan=False)
        print(json.dumps(q,indent=2))
