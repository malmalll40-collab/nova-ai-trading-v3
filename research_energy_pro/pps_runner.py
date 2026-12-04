"""Read-only PPS cloud capture. Records are drafts until artifact time is verified."""
import argparse,json,os,time as clock,traceback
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
    selected=select(day,rows);lookup=f.set_index('code').to_dict('index')
    checked=[flags(lookup.get(r['code'])) for r in rows if r['core'] or r['code'] in selected['atr']]
    if not checked or not any(x['status']=='READY' for x in checked):raise ValueError('no ready PPS features')
    return dict(status='HISTORICAL_PREFLIGHT_READY',day=day,raw_rows=len(raw),session_count=len(days),eligible_rows=len(rows),core_or_selected_count=len(checked),pps_ready=sum(x['status']=='READY' for x in checked),selected_counts={k:len(selected[k]) for k in ('atr','energy','pro')},source_sha256=h,prospective_receipt=False,orders_enabled=False)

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

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',default='pps-receipt.json');ap.add_argument('--preflight',action='store_true');args=ap.parse_args()
    try:
        dsn=os.environ['NOVA_VOLUME_RESEARCH_DSN']
        print(json.dumps(preflight(dsn) if args.preflight else capture(dsn,Path(args.output)),allow_nan=False))
    except StageCoverageError as e:print(json.dumps(dict(status='BLOCKED_MISSING_STAGE',detail=e.report,orders_enabled=False)));raise SystemExit(1) from None
    except Exception as e:
        # Do not emit exception messages, source lines, locals, absolute paths or DSNs.
        frames=[dict(file=Path(f.filename).name,function=f.name,line=f.lineno)
                for f in traceback.extract_tb(e.__traceback__)]
        print(json.dumps(dict(status='PPS_BLOCKED',error_type=type(e).__name__,
                              frames=frames,orders_enabled=False)),flush=True)
        raise SystemExit(1) from None
if __name__=='__main__':main()
