"""Reproduce preopen commitments using only the exact historical source prefix.

Separate from the frozen future window. No outcome metrics, candidate exports,
provider calls, DB writes, or retrospective manufacture of receipts.
"""
import argparse,datetime,json,os,tempfile,hmac
import pandas as pd
from krx_publication import local,latest_published
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_forward_source import BASE,FIRST,unpack,d
from nova_atr_forward_contract import STOCK_SHA,verify_panel
from nova_atr_down_index_source import read_seed,positive
from nova_atr_history_cache import prewarm,load
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require
import nova_rre_preopen_commitment as capture
import nova_rre_artifact_provenance as provenance
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v6 as v6
from nova_rre_commitment_store import validate

MARKETS=tuple(v2.v1.MARKETS)
PREFLIGHT_DAY="20261209"
PREFLIGHT_SHA="98b441dfae832df977cf006e8cf26500cfd36d0715e1a448c1ca4a90b283320b"
SAFETY=dict(signal_authorized=False,ranking_authorized=False,orders_enabled=False,
    independent_holdout=False,db_write=False,provider_calls=0,raw_codes_exported=False)

def prefix_days(decision,observed_at,*,calendar=reviewed_sessions):
    t=local(observed_at);day=datetime.date.fromisoformat(decision)
    require(day.strftime("%Y%m%d")==decision and day>=BASE and day<t.date(),"PREFIX_DAY")
    ds=list(calendar(FIRST,t.date()))
    require(ds==sorted(set(ds)) and day in ds,"PREFIX_CALENDAR")
    pub=latest_published(t,ds)
    require(pub is not None and day<=pub,"PUBLICATION")
    required=[x.strftime("%Y%m%d") for x in ds if BASE<x<=day]
    require(len(required)<=150,"PREFIX_CAP")
    return [x.strftime("%Y%m%d") for x in ds if x<=BASE],required

def append_prefix(db,frames,old,chosen,required,observed_at):
    idx=read_seed(db,old);prior=dict(d.BASE_COUNTS);proofs=[];parts={m:[] for m in MARKETS}
    for day in required:
        row=db.execute("SELECT day,body,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily WHERE day=%s",(day,)).fetchone()
        require(row is not None,"PREFIX_GAP")
        # unpack enforces stored_at <= authenticated artifact time, and
        # validates original raw bundle digest and reconstructed metadata.
        data,prior,h=unpack(row,day,prior,observed_at)
        closes=row[4].get("index_close")
        require(isinstance(closes,dict) and set(closes)==set(MARKETS),"INDEX")
        for m in MARKETS:
            idx[m][day]=positive(closes[m]);parts[m].append(data[m][data[m].code.isin(chosen[m])])
        proofs.append([day,h])
    out={m:pd.concat([frames[m],*parts[m]],ignore_index=True) for m in MARKETS}
    days=old+required
    require(all(set(idx[m])==set(days) and out[m].day.isin(days).all() for m in MARKETS),"PREFIX_SCOPE")
    return out,idx,days,chosen,digest(dict(history=STOCK_SHA,days=proofs))

def read_prefix(dsn,decision,observed_at):
    import psycopg
    old_expected,required=prefix_days(decision,observed_at)
    with tempfile.TemporaryDirectory(prefix="nova-rre-prefix-") as tmp:
        warm=prewarm(dsn,tmp)
        require(warm["observed_sessions"]==729 and warm["panel_sizes"]=={"KOSPI":400,"KOSDAQ":400},"CACHE")
        frames,old,chosen=load(dsn,tmp)
        require(old==old_expected and set(chosen)==set(MARKETS),"HISTORY_SCOPE")
        for m in MARKETS:verify_panel(m,chosen[m])
        with psycopg.connect(dsn,connect_timeout=8) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            db.execute("SET LOCAL statement_timeout='25s'")
            require(db.execute("SELECT current_database(),current_user").fetchone()==("neondb","nova_atr_source_reader"),"SOURCE_IDENTITY")
            require(db.execute("SELECT has_table_privilege(current_user,'nova_krx_daily_v1.daily','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),"SOURCE_WRITE_PRIVILEGE")
            require(local(observed_at)<=local(db.execute("SELECT clock_timestamp()").fetchone()[0]),"FUTURE_ARTIFACT")
            return append_prefix(db,frames,old,chosen,required,local(observed_at))

def replay_rows(prefix,day,*,extract=capture.entries):
    f,idx,days,chosen,sha=prefix
    require(days==sorted(set(days)) and days[-1]==day and all(q.day.isin(days).all() for q in f.values()),"REPLAY_CUTOFF")
    return extract(f,idx,days,chosen,day),sha

def reproduce(receipt,meta,key,dsn,*,read=read_prefix,extract=capture.entries):
    validate(receipt,meta)
    observed=provenance.utc(meta["artifact_created_at"])
    day=receipt["decision_day"];scope=capture.scope(observed)
    require(scope is not None and scope==(day,receipt["entry_day"],receipt["opening_kst"]),"ARTIFACT_SCOPE")
    prefix=read(dsn,day,observed)
    rows,sha=replay_rows(prefix,day,extract=extract)
    require(hmac.compare_digest(sha,receipt["source_archive_sha256"]),"SOURCE_HASH_MISMATCH")
    expected=capture.make_commitment(rows,sha,*scope,str(meta["run_id"]),key)
    require(hmac.compare_digest(expected["commitment_hmac_sha256"],receipt["commitment_hmac_sha256"]),"HMAC_MISMATCH")
    capture.verify_commitment(receipt,rows,key,observed,expected_run_id=str(meta["run_id"]),expected_scope=scope,expected_source_hash=sha)
    return dict(state="COMMITMENT_HMAC_REPRODUCED",decision_day=day,run_id=meta["run_id"],artifact_id=meta["artifact_id"],github_api_artifact_provenance_checked=True,hmac_content_verified=True,**SAFETY)

def preflight(receipt,meta,dsn):
    # An actual historical preflight file, never a substitute for a real capture.
    require(receipt["state"]=="SOURCE_PREFLIGHT_ONLY" and receipt["last_contiguous_day"]==PREFLIGHT_DAY and receipt["sessions"]==739,"PREFLIGHT_SOURCE")
    prefix=read_prefix(dsn,PREFLIGHT_DAY,provenance.utc(meta["artifact_created_at"]))
    rows,sha=replay_rows(prefix,PREFLIGHT_DAY)
    require(sha==PREFLIGHT_SHA,"PREFLIGHT_HASH")
    # Check capture admissions against original parent replay, not another
    # copy of the new admission loop. No performance output.
    f,idx,days,chosen,_=prefix;expected=[]
    def observer(m,c,day,rule,status,net,mae,g,i,masks):
        if day==PREFLIGHT_DAY:expected.append((m,c,rule))
    v2.compare(f,idx,days,chosen=chosen,mask_fn=v6.masks,rules=v6.RULES,targets=v6.TARGETS,policy=v6.POLICY,observer=observer)
    require(rows==sorted(expected),"PREFLIGHT_PARENT_ADMISSION")
    return dict(state="HISTORICAL_PREFIX_PARENT_PARITY_OK",decision_day=PREFLIGHT_DAY,sessions=len(days),source_archive_sha256=sha,
        github_api_artifact_provenance_checked=True,hmac_content_verified=False,prospective_receipt=False,**SAFETY)

def main():
    a=argparse.ArgumentParser();a.add_argument("mode",choices=("preflight","verify"));a.add_argument("--run-id",type=int,default=provenance.PREFLIGHT_RUN);args=a.parse_args()
    try:
        require(os.getenv("GITHUB_REPOSITORY")==provenance.REPO and os.getenv("GITHUB_REF")=="refs/heads/main" and os.getenv("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
        require(os.getenv("GITHUB_EVENT_NAME") in (("push","workflow_dispatch") if args.mode=="preflight" else ("workflow_dispatch",)),"EVENT")
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN");require(bool(dsn),"SOURCE_CONFIGURATION")
        provenance.check_head(os.getenv("GITHUB_SHA",""))
        q,meta=provenance.verify(provenance.GitHub(os.getenv("GH_TOKEN")),args.run_id,preflight=args.mode=="preflight")
        result=preflight(q,meta,dsn) if args.mode=="preflight" else reproduce(q,meta,capture.key_bytes(os.getenv("NOVA_RRE_COMMITMENT_KEY")),dsn)
        print("RRE_PREFIX_STATUS",json.dumps(result,allow_nan=False),flush=True)
    except Exception as exc:
        print("RRE_PREFIX_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,**SAFETY)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
