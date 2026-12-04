"""Read-only PPS cloud capture. Records are drafts until artifact time is verified."""
import argparse,json,os,time as clock
from datetime import date,datetime,time
from pathlib import Path
import pandas as pd
from research_energy_pro.cloud_runner import (KST,EXPECTED,HIST,SOURCE,MANIFEST_SHA,SEED,HASHES,sha,conn,identity,checked_calendar,coverage_in_transaction,verify_snapshot,archive,check_files,analysis_publication,publication_guard,StageCoverageError)
from research_energy_pro.feature_bridge import build
from research_energy_pro.selector import canonical
from research_energy_pro.pps import PROTOCOL,window,features,make_receipt,flags,PARAMS

def load(dsn,day):
    check_files()
    publication_guard(day,datetime.now(KST))
    with conn(dsn,'nova_research') as c:
        identity(c,'nova_research')
        seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
        idx,days=checked_calendar(seed,day)
        coverage=coverage_in_transaction(c,days)
        if coverage['missing_stage_sessions']:raise StageCoverageError(coverage)
        stocks=[];indices=[];proof=[]
        for d in days:
            if d<='20261125':continue
            iso=date.fromisoformat(d)
            m=c.execute('SELECT digest,received_at,inventory_verified FROM nova_volume_stage.snapshot WHERE day=%s',(iso,)).fetchone()
            if not m:raise ValueError('snapshot missing')
            s=c.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code',(iso,)).fetchall()
            i=c.execute('SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market',(iso,)).fetchall()
            a,b=verify_snapshot(d,m[0],s,i);stocks.extend(a);indices.extend(b)
            proof.append(dict(day=d,digest=m[0],received_at=m[1].isoformat(),inventory_verified=m[2] is True))
    raw=archive(dsn)
    if sorted(raw.BAS_DD.unique())!=[d for d in days if d<='20261125']:raise ValueError('archive days')
    raw=pd.concat([raw,pd.DataFrame(stocks)],ignore_index=True)
    idx=pd.concat([idx,pd.DataFrame(indices).assign(close=lambda x:x.close.astype(float))],ignore_index=True)
    if sorted(raw.BAS_DD.unique())!=days or days[-1]!=day:raise ValueError('as-of')
    h=sha(canonical(dict(archive=SOURCE,manifest=MANIFEST_SHA,seed=SEED,code=HASHES,days=days,stage=proof,calendar_verified=False,nov30_feature_only=True)).encode())
    return raw,idx,days,h

def wait_for_stage(dsn,day,entry):
    # The collector starts at 08:15. Only poll read-only snapshot metadata,
    # never request KRX or repeatedly decompress the archive.
    while True:
        now=datetime.now(KST)
        eligible,_=analysis_publication(now)
        if window(now,EXPECTED,eligible)!=(day,entry) or now.time()>=time(8,35):
            raise ValueError('preopen stage deadline')
        with conn(dsn,'nova_research') as c:
            identity(c,'nova_research')
            seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
            _,days=checked_calendar(seed,day)
            report=coverage_in_transaction(c,days)
        if not report['missing_stage_sessions']:return
        print(json.dumps(dict(status='WAITING_STAGE',decision_day=day,missing_stage_sessions=report['missing_stage_sessions'])),flush=True)
        clock.sleep(60)

def preflight_counts(rows,f,selected):
    # Candidate scarcity is not a feature computation error.
    if not rows:raise ValueError('PPS_NO_ELIGIBLE_ROWS')
    if f.code.duplicated().any():raise ValueError('PPS_DUPLICATE_FEATURE_CODE')
    lookup=f.set_index('code').to_dict('index')
    checked=[(r,flags(lookup.get(r['code']))) for r in rows]
    ready=sum(q['status']=='READY' for _,q in checked)
    candidates=[q for r,q in checked if r['core'] or r['code'] in selected['atr']]
    candidate_ready=sum(q['status']=='READY' for q in candidates)
    if not ready:raise ValueError('PPS_NO_READY_ELIGIBLE_FEATURES')
    if candidates and not candidate_ready:raise ValueError('PPS_NO_READY_CANDIDATE_FEATURES')
    return dict(eligible_feature_ready=ready,eligible_feature_unavailable=len(rows)-ready,core_or_selected_count=len(candidates),pps_ready=candidate_ready,selection_status='CANDIDATES_PRESENT' if candidates else 'NO_BUY_CANDIDATES')

def preflight(dsn):
    # Frozen previously published session. Never emit a preopen receipt or
    # treat these diagnostic rows as independent observations.
    day='20261203'
    raw,idx,days,h=load(dsn,day)
    f=features(raw,days,day)
    rows=build(raw,idx,days,day).to_dict('records')
    from research_energy_pro.selector import select
    import math
    for r in rows:
        if not math.isfinite(r['range_ratio']):r['range_ratio']=None
    selected=select(day,rows)
    counts=preflight_counts(rows,f,selected)
    return dict(status='HISTORICAL_PREFLIGHT_READY',day=day,raw_rows=len(raw),session_count=len(days),eligible_rows=len(rows),**counts,selected_counts={k:len(selected[k]) for k in ('atr','energy','pro')},source_sha256=h,prospective_receipt=False,orders_enabled=False)

def capture(dsn,path):
    now=datetime.now(KST);eligible,_=analysis_publication(now)
    scope=window(now,EXPECTED,eligible)
    if scope is None:return dict(status='NO_ELIGIBLE_PREOPEN_WINDOW',orders_enabled=False)
    day,entry=scope
    wait_for_stage(dsn,day,entry)
    raw,idx,days,h=load(dsn,day)
    rows=build(raw,idx,days,day).to_dict('records')
    import math
    for r in rows:
        if not math.isfinite(r['range_ratio']):r['range_ratio']=None
    f=features(raw,days,day)
    receipt=make_receipt(day,entry,rows,f,h)
    # No late backfill. Recheck after calculation; upload timestamp is checked independently.
    now=datetime.now(KST);eligible,_=analysis_publication(now)
    if window(now,EXPECTED,eligible)!=scope:raise ValueError('capture deadline')
    path.write_text(canonical(receipt),encoding='utf-8')
    return dict(status='PREOPEN_DRAFT_READY',decision_day=day,entry_day=entry,records=len(receipt['payload']['records']),sha256=receipt['sha256'],prospective_receipt=False,orders_enabled=False)

def self_test():
    row=dict(code='000001',core=False)
    f=pd.DataFrame([dict(code='000001',p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8)])
    out=preflight_counts([row],f,{'atr':[]})
    assert out['selection_status']=='NO_BUY_CANDIDATES' and out['eligible_feature_ready']==1 and out['pps_ready']==0
    out=preflight_counts([dict(row,core=True)],f,{'atr':[]})
    assert out['selection_status']=='CANDIDATES_PRESENT' and out['pps_ready']==1
    for rows,frame,expected in [([],f,'PPS_NO_ELIGIBLE_ROWS'),([row],f.assign(p120=float('nan')),'PPS_NO_READY_ELIGIBLE_FEATURES'),([row,dict(code='000002',core=True)],f,'PPS_NO_READY_CANDIDATE_FEATURES')]:
        try:preflight_counts(rows,frame,{'atr':[]})
        except ValueError as exc:assert str(exc)==expected
        else:raise AssertionError(expected)
    print('PPS_PREFLIGHT_ZERO_SIGNAL_SYNTHETIC_OK')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',default='pps-receipt.json');ap.add_argument('--preflight',action='store_true');ap.add_argument('--test',action='store_true');args=ap.parse_args()
    if args.test:self_test();return
    try:
        dsn=os.environ['NOVA_VOLUME_RESEARCH_DSN']
        print(json.dumps(preflight(dsn) if args.preflight else capture(dsn,Path(args.output)),allow_nan=False))
    except StageCoverageError as e:print(json.dumps(dict(status='BLOCKED_MISSING_STAGE',detail=e.report,orders_enabled=False)));raise SystemExit(1) from None
    except Exception as e:
        # Emit only whitelisted internal codes and repository-relative stack locations,
        # never database DSNs, raw values or exception strings from external libraries.
        import traceback
        allowed={'PPS_NO_ELIGIBLE_ROWS','PPS_DUPLICATE_FEATURE_CODE','PPS_NO_READY_ELIGIBLE_FEATURES','PPS_NO_READY_CANDIDATE_FEATURES','preopen stage deadline','capture deadline','snapshot missing','archive days','as-of','no ready PPS features','feature bounds','coverage/duplicate','identity','future data forbidden'}
        code=str(e) if type(e) is ValueError and str(e) in allowed else 'UNCLASSIFIED'
        locations=[f'{Path(x.filename).name}:{x.lineno}:{x.name}' for x in traceback.extract_tb(e.__traceback__) if 'research_energy_pro' in Path(x.filename).parts or Path(x.filename).name=='research_krx_archive.py']
        print(json.dumps(dict(status='PPS_BLOCKED',error_type=type(e).__name__,code=code,locations=locations,orders_enabled=False)))
        raise SystemExit(1) from None
if __name__=='__main__':main()
