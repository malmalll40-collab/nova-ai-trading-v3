"""Evaluate only pre-open artifacts anchored by GitHub metadata, with explicit unknown outcomes."""
import io,json,os,re,subprocess,zipfile
from datetime import datetime
from pathlib import Path
from research_energy_pro.cloud_runner import KST,analysis_publication,EXPECTED
from research_energy_pro.pps import PROTOCOL,FIRST_DECISION,LAST_DECISION,PARAMS,digest,evaluate
from research_energy_pro.pps_runner import load
from research_energy_pro.selector import canonical

def gh(path):
    return subprocess.check_output(['gh','api',path],timeout=90)
def collect(repo,eligible):
    # Dedicated workflow identity; never accept artifacts from another branch/workflow.
    root=f'repos/{repo}/actions'
    result=json.loads(gh(root+'/artifacts?name=pps-receipt&per_page=100'))
    if result.get('total_count',0)>100:raise ValueError('artifact pagination required')
    found={}
    for a in result.get('artifacts',[]):
        if a.get('name')!='pps-receipt' or a.get('expired') or a.get('size_in_bytes',0)>5_000_000:continue
        run_id=a['workflow_run']['id']
        run=json.loads(gh(root+f'/runs/{run_id}'))
        if run.get('path','').split('@')[0]!='.github/workflows/pps-forward.yml' or run.get('head_branch')!='main' or run.get('conclusion')!='success' or run.get('event') not in ('schedule','workflow_dispatch'):continue
        # Metadata comes directly from GitHub's authenticated API, not the receipt itself.
        t=datetime.fromisoformat(a['created_at'].replace('Z','+00:00'))
        entry=t.astimezone(KST).strftime('%Y%m%d')
        if entry not in EXPECTED or EXPECTED.index(entry)==0:continue
        day=EXPECTED[EXPECTED.index(entry)-1]
        if not FIRST_DECISION<=day<=LAST_DECISION or day not in eligible:continue
        if not 8<=t.astimezone(KST).hour<9:continue
        blob=gh(root+f"/artifacts/{a['id']}/zip")
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if z.namelist()!=['pps-receipt.json'] or z.getinfo('pps-receipt.json').file_size>8_000_000:raise ValueError('artifact format')
            receipt=json.loads(z.read('pps-receipt.json'))
        p=receipt['payload']
        if p['decision_day']!=day or p['entry_day']!=entry or p['protocol']!=PROTOCOL or p['parameters']!=PARAMS or p['orders_enabled'] is not False or digest(p)!=receipt['sha256']:raise ValueError('artifact identity')
        if day in found:
            if found[day][0]['sha256']!=receipt['sha256']:raise ValueError('conflicting preopen drafts')
            continue
        found[day]=(receipt,t)
    return found
def summary(outcomes):
    report={}
    for lane in ('atr','energy','pro','core_eligible_scope'):
        rows=[r for r in outcomes if lane in r['lanes']]
        flag='core_pps' if lane=='core_eligible_scope' else 'selected_pps'
        def metrics(a):
            b=[r for r in a if r['status']=='KNOWN'];n=len(a);k=len(b)
            return dict(n=n,known=k,unknown=n-k,mean_net_pct=sum(r['net_pct'] for r in b)/k if k else None,win_pct=100*sum(r['net_pct']>0 for r in b)/k if k else None,mae3_pct=100*sum(r['mae_pct']<=-3 for r in b)/k if k else None,stress_pct=sum(r['stress_pct'] for r in b)/k if k else None,stress_unknown_minus100_pct=(sum(r['stress_pct'] for r in b)-100*(n-k))/n if n else None)
        report[lane]=dict(all=metrics(rows),pps=metrics([r for r in rows if r[flag] is True]),not_pps=metrics([r for r in rows if r[flag] is False]),feature_unavailable=metrics([r for r in rows if r[flag] is None]))
    return report
def coverage_status(eligible,receipts):
    expected=[d for d in eligible if FIRST_DECISION<=d<=LAST_DECISION]
    recorded=sorted(d for d in expected if d in receipts)
    mature=[d for d in recorded if len(eligible)-eligible.index(d)>5]
    return dict(expected=expected,recorded=recorded,missing=[d for d in expected if d not in receipts],pending=[d for d in recorded if d not in mature],mature=mature,
                calendar_extension_required=[d for d in expected if EXPECTED.index(d)+6>=len(EXPECTED)])
def main():
    eligible,_=analysis_publication(datetime.now(KST))
    repo=os.environ['GITHUB_REPOSITORY']
    receipts=collect(repo,eligible)
    coverage=coverage_status(eligible,receipts)
    reports=[]
    if coverage['mature']:
        raw,_,days,_=load(os.environ['NOVA_VOLUME_RESEARCH_DSN'],eligible[-1])
        reports=[evaluate(receipts[d][0],raw,days,receipts[d][1]) for d in coverage['mature']]
    outcomes=[x for report in reports for x in report['outcomes']]
    result=dict(protocol=PROTOCOL,decisions=coverage['mature'],coverage=coverage,summary=summary(outcomes),reports=reports,
                independent_future_observations=bool(reports),calendar_verified=False,orders_enabled=False)
    Path('pps-evaluation.json').write_text(canonical(result),encoding='utf-8')
    print(json.dumps(dict(status='PPS_EVALUATED' if reports else 'PPS_NO_MATURE_VERIFIED_ARTIFACT',coverage=coverage,summary=result['summary'],orders_enabled=False),allow_nan=False))
def self_test():
    days=['20261207','20261208','20261209','20261210','20261211','20261214']
    c=coverage_status(days,{'20261207':None,'20261208':None})
    assert c['mature']==['20261207'] and c['pending']==['20261208'] and c['missing']==days[2:]
    assert not c['calendar_extension_required']
    assert coverage_status(['20261222','20261223','20261224','20261228','20261229'],{})['calendar_extension_required']==['20261222','20261223','20261224','20261228','20261229']
    assert summary([])['atr']['all']['mean_net_pct'] is None
    print('PPS_COVERAGE_SYNTHETIC_OK')
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--test']:self_test()
    else:main()
