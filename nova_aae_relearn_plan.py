"""Automatic research review planning, never live training or strategy replacement."""
import json,math,os,sys,random
from pathlib import Path
from nova_aae_champion_review import digest
from nova_aae_forward_monitor import monitor,read_chain,metrics,require
VERSION='NOVA-AAE-RELEARN-PLAN-V1'
TABLE='nova_ai_pro_v3.aae_relearn_plan_v1'
LANES=('atr','energy','pro','atr_pps','energy_pps','pro_pps')
MIN_KNOWN=50
MIN_DAYS=30
MIN_COVERAGE=.95
MIN_GAIN=.05
MAX_RECORDS=10000
MAX_BODY=32768
MAX_BYTES=16*1024*1024
GUARD=256*1024*1024
HEADROOM=16*1024*1024
LOCK=601576110
# Research-only diagnostics; frozen pilot parameters are never extended here.
BOOTSTRAP_MIN_DAYS=60
BOOTSTRAP_BLOCKS=(5,10)
BOOTSTRAP_REPS=4000
BOOTSTRAP_ALPHA=.01  # one-sided, five challenger comparisons at nominal family alpha .05
BOOTSTRAP_SEED=601576110

def members(rows,lane):
    base=lane.removesuffix('_pps')
    return [r for r in rows if base in r['lanes'] and (not lane.endswith('_pps') or r['selected_pps'] is True)]

def slots(rows):
    # Unknown selected outcome is penalized in this sensitivity measure only.
    return sum(r['stress_pct'] if r['status']=='KNOWN' else -100. for r in rows)/2.

def protocol_capacity():
    from research_energy_pro.pps import FIRST_DECISION,LAST_DECISION
    from research_energy_pro.cloud_runner import EXPECTED
    scope=[d for d in EXPECTED if FIRST_DECISION<=d<=LAST_DECISION]
    # Match the evaluator's five-session maturity and separate calendar guard.
    mature=[d for d in scope if EXPECTED.index(d)+5<len(EXPECTED)]
    clear=[d for d in scope if EXPECTED.index(d)+6<len(EXPECTED)]
    return dict(first_decision=FIRST_DECISION,last_decision=LAST_DECISION,
                configured_decision_days=len(scope),configured_maturity_capacity=len(mature),
                calendar_guard_clear_days=len(clear),
                minimum_review_days=MIN_DAYS,minimum_uncertainty_days=BOOTSTRAP_MIN_DAYS,
                sample_gate_reachable=len(mature)>=MIN_DAYS)

def paired_uncertainty(deltas):
    """Exploratory circular moving-block bootstrap, not a validated confidence guarantee."""
    n=len(deltas)
    out=dict(method='circular_moving_block_bootstrap',n=n,minimum_days=BOOTSTRAP_MIN_DAYS,
             nominal_one_sided_alpha=BOOTSTRAP_ALPHA,repetitions=BOOTSTRAP_REPS,
             block_lengths=list(BOOTSTRAP_BLOCKS),lower_bounds_pp=None,
             robust_lower_bound_pp=None,status='INSUFFICIENT_DAYS',exploratory_only=True)
    if n<BOOTSTRAP_MIN_DAYS:return out
    require(all(math.isfinite(x) for x in deltas),'nonfinite paired deltas')
    bounds=[]
    for block in BOOTSTRAP_BLOCKS:
        rng=random.Random(BOOTSTRAP_SEED+block)
        samples=[]
        for _ in range(BOOTSTRAP_REPS):
            indices=[rng.randrange(n) for _ in range((n+block-1)//block)]
            samples.append(sum(deltas[(start+j)%n] for i,start in enumerate(indices)
                               for j in range(min(block,n-i*block)))/n)
        samples.sort()
        bounds.append(samples[max(0,math.floor(BOOTSTRAP_ALPHA*BOOTSTRAP_REPS)-1)])
    out.update(lower_bounds_pp=bounds,robust_lower_bound_pp=min(bounds),
               status='EXPLORATORY_ESTIMATE')
    return out

def plan(report,chain,reference_row):
    m=monitor(report,chain,reference_row)
    mature=m['coverage']['mature']
    byday={r['decision_day']:r['outcomes'] for r in report['reports']}
    base=m['results']['atr']['observed']
    capacity=protocol_capacity()
    candidates={}
    for k in LANES:
        o=m['results'][k]['observed']
        alert=m['results'][k]['state']=='REVIEW_REQUIRED'
        deltas=[slots(members(byday[d],k))-slots(members(byday[d],'atr')) for d in mature]
        gain=sum(deltas)/len(deltas) if deltas else None
        uncertainty=paired_uncertainty(deltas) if k!='atr' else None
        unknown_flags=sum(r['selected_pps'] is None for d in mature for r in byday[d] if k.removesuffix('_pps') in r['lanes']) if k.endswith('_pps') else 0
        blockers=[]
        if not capacity['sample_gate_reachable']:blockers.append('FROZEN_PROTOCOL_SAMPLE_GATE_UNREACHABLE')
        if not m['atr_reference_available']:blockers.append('ATR_REFERENCE_UNAVAILABLE')
        if m['coverage']['missing']:blockers.append('MISSING_PREOPEN_RECEIPTS')
        if m['coverage']['calendar_extension_required']:blockers.append('CALENDAR_EXTENSION_REQUIRED')
        if len(mature)<MIN_DAYS or o['known_days']<MIN_DAYS or base['known_days']<MIN_DAYS or min(o['known'],base['known'])<MIN_KNOWN: blockers.append('INSUFFICIENT_PAIRED_SAMPLE')
        if (o['coverage'] or 0)<MIN_COVERAGE or (base['coverage'] or 0)<MIN_COVERAGE: blockers.append('OUTCOME_COVERAGE')
        if unknown_flags: blockers.append('UNKNOWN_PPS_FEATURES')
        if k!='atr' and (gain is None or gain<MIN_GAIN):blockers.append('OPPORTUNITY_GAIN_NOT_ESTABLISHED')
        if k!='atr' and o['known'] and base['known'] and (o['win_pct']<base['win_pct'] or o['conservative_bad_pct']>base['conservative_bad_pct']):blockers.append('PRECISION_OR_DOWNSIDE_NOT_IMPROVED')
        if o['stress_pct'] is None or o['stress_pct']<=0: blockers.append('STRESS_RETURN_NOT_POSITIVE')
        # Alerts request a review, not an automatic rerun or promotion. An
        # unalerted, supported challenger can only enter offline review.
        state='REVIEW_REQUIRED' if alert else 'WAIT_FOR_EVIDENCE' if blockers else 'OFFLINE_REVIEW_CANDIDATE' if k!='atr' else 'BASELINE_MONITOR'
        candidates[k]=dict(state=state,alert_reasons=m['results'][k]['reasons'],blockers=blockers,known=o['known'],known_days=o['known_days'],coverage=o['coverage'],opportunity_gain_pp=gain,unknown_pps_features=unknown_flags,paired_uncertainty=uncertainty)
    return dict(version=VERSION,protocol=m['protocol'],reference_head_sha256=m['reference_head_sha256'],evaluation_sha256=m['evaluation_sha256'],monitor_sha256=digest(m),mature_days=len(mature),coverage=m['coverage'],protocol_capacity=capacity,candidates=candidates,paired_opportunity_basis='two global slots per decision day; no-signal zero; unknown selected outcome minus 100% sensitivity only; not portfolio return',thresholds=dict(min_known=MIN_KNOWN,min_days=MIN_DAYS,min_coverage=MIN_COVERAGE,min_gain_pp=MIN_GAIN),provisional_thresholds=True,paired_uncertainty_verified=False,independent_performance_validated=False,training_started=False,live_promotion_authorized=False,live_rollback_authorized=False,orders_enabled=False)

def permissions(c):
    q=c.execute("SELECT has_table_privilege(current_user,%s,'SELECT'),has_column_privilege(current_user,%s,'body','INSERT'),has_column_privilege(current_user,%s,'created_at','INSERT'),has_any_column_privilege(current_user,%s,'UPDATE'),has_table_privilege(current_user,%s,'DELETE'),has_table_privilege(current_user,%s,'TRUNCATE')",(TABLE,)*6).fetchone()
    require(q==(True,True,False,False,False,False),'plan permissions')
def persist(dsn,p):
    from research_energy_pro.cloud_runner import conn,identity
    require(p['version']==VERSION and all(p[k] is False for k in ('training_started','live_promotion_authorized','live_rollback_authorized','orders_enabled')),'plan scope')
    raw=json.dumps(p,sort_keys=True,separators=(',',':'),allow_nan=False);h=digest(p)
    n=len(raw.encode());require(0<n<=MAX_BODY,'plan size')
    record=(h,p['reference_head_sha256'],p['evaluation_sha256'],raw)
    select=f'SELECT sha256,review_sha256,evaluation_sha256,body FROM {TABLE} WHERE sha256=%s'
    with conn(dsn,'neondb') as c:
        identity(c,'neondb',False);permissions(c)
        c.execute("SET LOCAL lock_timeout='3s'")
        require(c.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()==(True,),'storage busy')
        found=c.execute(select,(h,)).fetchone()
        if found is None:
            count,total=c.execute(f'SELECT count(*),COALESCE(sum(octet_length(body)),0) FROM {TABLE}').fetchone()
            require(count<MAX_RECORDS and total+n<=MAX_BYTES,'plan budget')
            require(c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+n+HEADROOM<=GUARD,'local storage guard')
            c.execute(f'INSERT INTO {TABLE}(sha256,review_sha256,evaluation_sha256,body) VALUES(%s,%s,%s,%s)',record)
        else:require(found==record,'immutable mismatch')
    with conn(dsn,'neondb') as c:
        identity(c,'neondb');permissions(c)
        require(c.execute(select,(h,)).fetchone()==record,'postcommit readback')
    return h

def self_test():
    from nova_aae_champion_review import append_review
    from nova_aae_forward_monitor import PROTOCOL,REFERENCE_VERSION
    p=dict(version='NOVA-AAE-CHAMPION-REVIEW-V1',comparison_baseline='atr',input_sha256='a'*64,scope={'last_day':'20261118','slots':200},results={k:dict(win_pct=80.,conservative_bad_pct=10.) for k in LANES if k!='atr'},live_promotion_authorized=False,orders_enabled=False)
    chain=append_review([],p)
    ref=dict(version=REFERENCE_VERSION,review_sha256=chain[-1]['sha256'],input_sha256=p['input_sha256'],scope=p['scope'],baseline=dict(n=100,known=100,unknown=0,signal_days=50,net=1.,stress=.7,win_pct=55.,mae3_pct=40.,conservative_bad_pct=40.,slot_stress=.35),retrospective_only=True,live_promotion_authorized=False,orders_enabled=False)
    row=(ref['review_sha256'],json.dumps(ref,sort_keys=True,separators=(',',':')),digest(ref))
    ds=['20261207','20261208','20261209','20261210','20261211']
    cov=dict(expected=ds,recorded=[],missing=ds,pending=[],mature=[],calendar_extension_required=[])
    r=dict(protocol=PROTOCOL,orders_enabled=False,decisions=[],coverage=cov,reports=[],independent_future_observations=False)
    q=plan(r,chain,row);assert all(x['state']=='WAIT_FOR_EVIDENCE' for x in q['candidates'].values()) and q['mature_days']==0
    from research_energy_pro.cloud_runner import EXPECTED
    r.update(decisions=ds,coverage=dict(cov,recorded=ds,missing=[],mature=ds),independent_future_observations=True)
    r['reports']=[dict(decision_day=d,entry_day=EXPECTED[EXPECTED.index(d)+1],exit_day=EXPECTED[EXPECTED.index(d)+5],status='EVALUATED',research_only=True,orders_enabled=False,outcomes=[dict(code='000001',lanes=['atr','energy','pro'],selected_pps=True,status='KNOWN',net_pct=-1.,stress_pct=-1.3,mae_pct=-4.),dict(code='000002',lanes=['atr','energy'],selected_pps=None,status='KNOWN',net_pct=-2.,stress_pct=-2.3,mae_pct=-5.)]) for d in ds]
    q=plan(r,chain,row)
    assert q['candidates']['atr']['state']=='REVIEW_REQUIRED' and 'INSUFFICIENT_PAIRED_SAMPLE' in q['candidates']['atr']['blockers']
    assert q['candidates']['atr_pps']['unknown_pps_features']==5 and 'UNKNOWN_PPS_FEATURES' in q['candidates']['atr_pps']['blockers']
    assert math.isclose(q['candidates']['pro']['opportunity_gain_pp'],1.15)
    assert not q['training_started'] and not q['live_promotion_authorized']
    assert digest(q)==digest(plan(r,chain,row))
    assert slots([dict(status='UNKNOWN')])==-50.
    cap=protocol_capacity()
    assert cap['configured_decision_days']==16 and cap['configured_maturity_capacity']==12 and cap['calendar_guard_clear_days']==11
    assert not cap['sample_gate_reachable']
    assert all('FROZEN_PROTOCOL_SAMPLE_GATE_UNREACHABLE' in x['blockers'] for x in q['candidates'].values())
    assert q['candidates']['pro']['paired_uncertainty']['status']=='INSUFFICIENT_DAYS'
    assert paired_uncertainty([1.]*59)['lower_bounds_pp'] is None
    pos=paired_uncertainty([1.]*60)
    assert pos['robust_lower_bound_pp']==1. and pos==paired_uncertainty([1.]*60)
    assert paired_uncertainty([-1.]*60)['robust_lower_bound_pp']==-1.
    mixed=paired_uncertainty(([2.]*10+[-2.]*10)*3)
    assert mixed['robust_lower_bound_pp']<0 and mixed['exploratory_only']
    print('AAE_RELEARN_PLAN_OK')

if __name__=='__main__':
    if sys.argv[1:]==['--test']:self_test()
    else:
        try:
            dsn=os.environ['NOVA_VOLUME_RESEARCH_DSN'];chain,ref=read_chain(dsn)
            p=plan(json.loads(Path('pps-evaluation.json').read_text()),chain,ref)
            h=persist(dsn,p)
            print(json.dumps(dict(status='AAE_PLAN_READBACK_OK',sha256=h,mature_days=p['mature_days'],states={k:v['state'] for k,v in p['candidates'].items()},training_started=False,live_promotion_authorized=False,orders_enabled=False),allow_nan=False))
        except Exception as e:
            print('AAE_PLAN_BLOCKED',type(e).__name__);raise SystemExit(1) from None
