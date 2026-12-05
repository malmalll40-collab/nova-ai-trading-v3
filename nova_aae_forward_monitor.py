"""Read-only early warning for frozen PPS prospective research. No live strategy changes."""
import math,json,sys
from pathlib import Path
from datetime import date
from nova_aae_champion_review import verify_chain,digest
VERSION='NOVA-AAE-FORWARD-MONITOR-V1'
PROTOCOL='NOVA-PPS-20261205-V1'
LANES=('atr','energy','pro')
MIN_KNOWN=10
MIN_DAYS=5
MIN_COVERAGE=.95
WIN_DROP_PP=10.
RISK_RISE_PP=10.
def require(ok,msg):
    if not ok:raise ValueError(msg)
def valid_day(d):
    return isinstance(d,str) and len(d)==8 and d.isascii() and d.isdigit() and date.fromisoformat(d).strftime('%Y%m%d')==d
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def metrics(rows):
    known=[(d,r) for d,r in rows if r['status']=='KNOWN'];n=len(rows);k=len(known)
    return dict(n=n,known=k,unknown=n-k,known_days=len({d for d,r in known}),coverage=k/n if n else None,mean_net_pct=sum(r['net_pct'] for d,r in known)/k if k else None,stress_pct=sum(r['stress_pct'] for d,r in known)/k if k else None,win_pct=100*sum(r['net_pct']>0 for d,r in known)/k if k else None,conservative_bad_pct=100*(sum(r['mae_pct']<=-3 for d,r in known)+n-k)/n if n else None)
REFERENCE_TABLE='nova_ai_pro_v3.aae_atr_reference_v1'
REFERENCE_VERSION='NOVA-AAE-ATR-REFERENCE-V1'
def checked_reference(row,chain):
    from nova_aae_champion_review import validate
    import hashlib
    head=verify_chain(chain)
    if row is None:return None
    require(bool(chain),'missing review')
    key,raw,h=row
    require(key==head and isinstance(raw,str) and 0<len(raw.encode())<=8192 and hashlib.sha256(raw.encode()).hexdigest()==h,'reference hash')
    r=json.loads(raw);p=chain[-1]['payload']
    require(set(r)=={'version','review_sha256','input_sha256','scope','baseline','retrospective_only','live_promotion_authorized','orders_enabled'},'reference schema')
    require(r['version']==REFERENCE_VERSION and r['review_sha256']==head and r['input_sha256']==p['input_sha256'] and r['scope']==p['scope'] and r['retrospective_only'] is True and r['live_promotion_authorized'] is False and r['orders_enabled'] is False,'reference binding')
    validate(r['baseline'],p['scope']['slots'])
    require(r['baseline']['known']>=50 and r['baseline']['known']/r['baseline']['n']>=.95,'reference coverage')
    return dict(win_pct=r['baseline']['win_pct'],conservative_bad_pct=r['baseline']['conservative_bad_pct'],known=r['baseline']['known'],mean_net_pct=r['baseline']['net'],reference_sha256=h)
def monitor(report,chain,reference_row=None):
    head=verify_chain(chain)
    require(bool(chain),'no prior review')
    prior=chain[-1]['payload']
    require(prior['version']=='NOVA-AAE-CHAMPION-REVIEW-V1' and prior['comparison_baseline']=='atr','prior review identity')
    require(report['protocol']==PROTOCOL and report['orders_enabled'] is False,'protocol')
    c=report['coverage']
    for key in ('expected','recorded','missing','pending','mature','calendar_extension_required'):
        v=c[key];require(isinstance(v,list) and v==sorted(set(v)) and all(valid_day(d) and '20261207'<=d<='20261229' for d in v),'coverage')
    ex,rec,mis,pend,mat=(set(c[k]) for k in ('expected','recorded','missing','pending','mature'))
    require(ex==rec|mis and not rec&mis and rec==pend|mat and not pend&mat and set(c['calendar_extension_required'])<=ex,'coverage partition')
    require(report['decisions']==c['mature'] and report['independent_future_observations'] is bool(mat),'maturity')
    require(prior['scope']['last_day']<'20261207','overlapping reference')
    atr_reference=checked_reference(reference_row,chain)
    from research_energy_pro.cloud_runner import EXPECTED
    rows=[];seen=set()
    for r in report['reports']:
        d=r['decision_day'];require(d in mat and d not in seen and r['status']=='EVALUATED' and r['research_only'] is True and r['orders_enabled'] is False,'evaluation identity');seen.add(d)
        require(d in EXPECTED and EXPECTED.index(d)+5<len(EXPECTED),'horizon calendar')
        i=EXPECTED.index(d)
        require(r['entry_day']==EXPECTED[i+1] and r['exit_day']==EXPECTED[i+5],'horizon')
        codes=set();counts={k:0 for k in LANES}
        for x in r['outcomes']:
            code=x['code'];ls=x['lanes'];require(isinstance(code,str) and len(code)==6 and code.isascii() and code.isalnum() and code not in codes,'code')
            codes.add(code);require(isinstance(ls,list) and bool(ls) and len(ls)==len(set(ls)) and set(ls)<=set(LANES)|{'core_eligible_scope'},'lanes')
            require(('pro' not in ls or 'energy' in ls) and ('energy' not in ls or 'atr' in ls),'nested lanes')
            for k in LANES:counts[k]+=k in ls
            require(x['selected_pps'] is None or type(x['selected_pps']) is bool,'flag')
            require(x['status'] in ('KNOWN','UNKNOWN'),'outcome status')
            if x['status']=='KNOWN':
                require(all(finite(x[k]) for k in ('net_pct','stress_pct','mae_pct')) and x['stress_pct']<=x['net_pct'],'outcome')
            rows.append((d,x))
        require(all(v<=2 for v in counts.values()),'capacity')
    require(seen==mat,'missing evaluation')
    results={}
    for lane in LANES:
        for pps in (False,True):
            key=lane+'_pps' if pps else lane
            a=metrics([(d,x) for d,x in rows if lane in x['lanes'] and (not pps or x['selected_pps'] is True)])
            ref=atr_reference if key=='atr' else prior['results'].get(key)
            supported=a['known']>=MIN_KNOWN and a['known_days']>=MIN_DAYS and a['coverage']>=MIN_COVERAGE
            reasons=[]
            if mis:reasons.append('MISSING_PREOPEN_RECEIPTS')
            if c['calendar_extension_required']:reasons.append('CALENDAR_EXTENSION_REQUIRED')
            if not supported:reasons.append('INSUFFICIENT_OUTCOMES')
            if ref is None:reasons.append('NO_MATCHING_HISTORICAL_REFERENCE')
            if supported:
                if a['stress_pct']<=0:reasons.append('NONPOSITIVE_STRESS_RETURN')
                if ref is not None:
                    if a['win_pct']<=ref['win_pct']-WIN_DROP_PP:reasons.append('WIN_RATE_DROP')
                    if a['conservative_bad_pct']>=ref['conservative_bad_pct']+RISK_RISE_PP:reasons.append('DOWNSIDE_INCREASE')
            alerts={'NONPOSITIVE_STRESS_RETURN','WIN_RATE_DROP','DOWNSIDE_INCREASE'}
            state='REVIEW_REQUIRED' if alerts.intersection(reasons) else 'INSUFFICIENT_EVIDENCE' if not supported or mis or c['calendar_extension_required'] or ref is None else 'NO_ALERT_OBSERVED'
            results[key]=dict(state=state,reasons=reasons,observed=a,historical_reference=ref,live_rollback_authorized=False)
    return dict(version=VERSION,protocol=PROTOCOL,reference_head_sha256=head,reference_scope=prior['scope'],atr_reference_available=atr_reference is not None,evaluation_sha256=digest(report),coverage=c,results=results,thresholds=dict(min_known=MIN_KNOWN,min_days=MIN_DAYS,min_coverage=MIN_COVERAGE,win_drop_pp=WIN_DROP_PP,risk_rise_pp=RISK_RISE_PP),provisional_thresholds=True,source_authenticated_by_module=False,independent_performance_validated=False,live_promotion_authorized=False,live_rollback_authorized=False,orders_enabled=False)
def read_chain(dsn):
    from research_energy_pro.cloud_runner import conn,identity
    from nova_aae_review_ledger import permission,load
    with conn(dsn,'neondb') as c:
        identity(c,'neondb');permission(c);chain=load(c)
        head=verify_chain(chain)
        perms=c.execute("SELECT has_table_privilege(current_user,%s,'SELECT'),has_any_column_privilege(current_user,%s,'INSERT'),has_any_column_privilege(current_user,%s,'UPDATE'),has_table_privilege(current_user,%s,'DELETE'),has_table_privilege(current_user,%s,'TRUNCATE')",(REFERENCE_TABLE,)*5).fetchone()
        require(perms==(True,False,False,False,False),'reference permission')
        row=c.execute(f'SELECT review_sha256,body,sha256 FROM {REFERENCE_TABLE} WHERE review_sha256=%s',(head,)).fetchone()
        return chain,row
def self_test():
    from nova_aae_champion_review import append_review
    p=dict(version='NOVA-AAE-CHAMPION-REVIEW-V1',comparison_baseline='atr',input_sha256='a'*64,scope={'last_day':'20261118','slots':200},results={k:dict(win_pct=80.,conservative_bad_pct=10.) for k in ('energy','pro','atr_pps','energy_pps','pro_pps')},live_promotion_authorized=False,orders_enabled=False)
    chain=append_review([],p)
    ds=['20261207','20261208','20261209','20261210','20261211']
    cov=dict(expected=ds,recorded=[],missing=ds,pending=[],mature=[],calendar_extension_required=[])
    r=dict(protocol=PROTOCOL,orders_enabled=False,decisions=[],coverage=cov,reports=[],independent_future_observations=False)
    ref=dict(version=REFERENCE_VERSION,review_sha256=chain[-1]['sha256'],input_sha256=p['input_sha256'],scope=p['scope'],baseline=dict(n=100,known=100,unknown=0,signal_days=50,net=1.,stress=.7,win_pct=55.,mae3_pct=40.,conservative_bad_pct=40.,slot_stress=.35),retrospective_only=True,live_promotion_authorized=False,orders_enabled=False)
    raw=json.dumps(ref,sort_keys=True,separators=(',',':'));ref_row=(ref['review_sha256'],raw,digest(ref))
    q=monitor(r,chain,ref_row);assert q['atr_reference_available'] and q['results']['atr_pps']['state']=='INSUFFICIENT_EVIDENCE'
    assert not monitor(r,chain)['atr_reference_available']
    try:checked_reference((ref_row[0],raw+' ',ref_row[2]),chain)
    except ValueError:pass
    else:raise AssertionError('tampered reference accepted')
    r.update(decisions=ds,coverage=dict(cov,recorded=ds,missing=[],mature=ds),independent_future_observations=True)
    from research_energy_pro.cloud_runner import EXPECTED
    r['reports']=[dict(decision_day=d,entry_day=EXPECTED[EXPECTED.index(d)+1],exit_day=EXPECTED[EXPECTED.index(d)+5],status='EVALUATED',research_only=True,orders_enabled=False,outcomes=[dict(code=c,lanes=['atr','energy'],selected_pps=True,status='KNOWN',net_pct=-1.,stress_pct=-1.3,mae_pct=-4.) for c in ('000001','000002')]) for d in ds]
    q=monitor(r,chain,ref_row);assert q['results']['energy_pps']['state']=='REVIEW_REQUIRED' and q['results']['atr']['state']=='REVIEW_REQUIRED' and not q['live_rollback_authorized']
    r['reports'].pop()
    try:monitor(r,chain)
    except ValueError:pass
    else:raise AssertionError('missing evaluation accepted')
    print('AAE_FORWARD_MONITOR_OK')
if __name__=='__main__':
    import os
    if sys.argv[1:]==['--test']:self_test()
    else:
        try:
            chain,ref_row=read_chain(os.environ['NOVA_VOLUME_RESEARCH_DSN'])
            q=monitor(json.loads(Path('pps-evaluation.json').read_text()),chain,ref_row)
            # Do not publish private historical reference values, raw outcomes or symbols.
            print(json.dumps(dict(status='AAE_MONITOR_COMPLETE',coverage=q['coverage'],atr_reference_available=q['atr_reference_available'],states={k:v['state'] for k,v in q['results'].items()},live_promotion_authorized=False,live_rollback_authorized=False,orders_enabled=False),allow_nan=False))
        except Exception as e:
            print('AAE_MONITOR_BLOCKED',type(e).__name__);raise SystemExit(1) from None
