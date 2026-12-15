"""Guarded automation, no production signal changes or broker/provider calls."""
from datetime import datetime,time
from pathlib import Path
import json,os,tempfile,argparse
from krx_publication import local,KST
from nova_atr_history_cache import prewarm
from nova_evolution_connection_preflight import run as preflight
from nova_evolution_forward_runner import run as runner

BASE=dict(provider_calls=0,orders_enabled=False,signal_authorized=False,independent_observation_verified=False)
def run(mode,*,env=None,now=None):
    if mode not in ("preflight","observe","observe_after_archive","outcomes"):raise ValueError("MODE")
    # Identical observation policy for scheduled and archive-triggered runs.
    # Never convert late observations into outcomes or backfill them.
    if mode=="observe_after_archive":mode="observe"
    env=os.environ if env is None else env
    if mode!="preflight" and env.get("NOVA_EVOLUTION_FORWARD_ENABLED")!="1":return dict(BASE,state="DISABLED")
    now=local(now or datetime.now(KST))
    if mode=="observe" and now.time()<time(8,35):return dict(BASE,state="OUTSIDE_OBSERVATION_WINDOW")
    if mode=="outcomes" and now.time()<time(20,30):return dict(BASE,state="OUTSIDE_AUDIT_WINDOW")
    source=env.get("NOVA_ATR_SOURCE_READ_DSN","").strip()
    writer=env.get("NOVA_EVOLUTION_WRITER_DSN","").strip()
    if not source or not writer:raise ValueError("CONFIGURATION")
    q=preflight(source,writer)
    if mode=="preflight":return q
    if mode=="observe" and q["source"].get("anchor_session") is False:
        return dict(BASE,state="NOT_DUE_THIS_SESSION",db_write=False,
                    source_metadata_ready=q["source"]["source_metadata_ready"])
    if mode=="observe" and not q["source"]["observation_window_ready"]:return dict(BASE,state="NOT_OBSERVATION_WINDOW")
    if not q["source"]["source_metadata_ready"]:return dict(BASE,state="SOURCE_NOT_READY",source=q["source"])
    if mode=="observe" and q.get("writer_entry_day_exists") is True:return dict(BASE,state="EXISTING_LANE_HOLD",db_write=False)
    if mode=="observe" and not q["writer_capacity_ready"]:return dict(BASE,state="CAPACITY_BLOCKED")
    if mode=="outcomes" and q["writer_batch_count"]==0:
        from nova_paper_league_report import empty
        return dict(BASE,state="NO_OBSERVATION_BATCHES",paper_league=empty())
    with tempfile.TemporaryDirectory(prefix="nova-evolution-") as tmp:
        path=Path(tmp)
        warm=prewarm(source,path)
        if warm["state"] not in ("VERIFIED_CACHE_CREATED","VERIFIED_CACHE_REUSED") or warm["observed_sessions"]!=729 or warm["panel_sizes"]!={"KOSPI":400,"KOSDAQ":400}:raise ValueError("CACHE_VERIFICATION")
        return runner(path,apply=mode=="observe",env=env,mode=mode)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("preflight","observe","observe_after_archive","outcomes"));a=p.parse_args()
    try:
        from nova_sre import research_diagnostic
        result=run(a.mode)
        result['sre']=research_diagnostic(result,a.mode,datetime.now(KST))
        print(json.dumps(result,allow_nan=False),flush=True)
        if a.mode=="outcomes" and os.getenv("GITHUB_ACTIONS")=="true":
            from nova_audit_job_status import outcome_job_status
            status,code=outcome_job_status("evolution",result,datetime.now(KST))
            print("AUDIT_JOB_STATUS="+status,flush=True)
            if code:raise SystemExit(code)
    except Exception as exc:
        print(json.dumps(dict(BASE,state="EVOLUTION_AUTOMATION_BLOCKED",error_type=type(exc).__name__)),flush=True)
        raise SystemExit(1) from None
