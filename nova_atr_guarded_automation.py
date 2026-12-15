"""Guarded operator automation for existing ATR research lanes only.
No collection, schedule creation, production signal or order actions.
"""
import argparse,json,os,tempfile
from pathlib import Path
import nova_atr_forward_runner as parent
import nova_atr_down_runner as down
from nova_atr_reviewed_calendar import reviewed_sessions
from krx_calendar_verified import get_krx_calendar
from krx_publication import local,KST
from datetime import datetime,time,timedelta

def schedule_gate(mode,now):
    now=local(now)
    days=list(reviewed_sessions(now.date()-timedelta(days=7),now.date()))
    if now.date() not in days:return "NON_SESSION"
    if mode=="observe":
        opening=local(get_krx_calendar(now.date()).session_open(now.date().isoformat()).to_pydatetime())
        if now.time()<time(8,40) or now>=opening:return "OUTSIDE_OBSERVATION_WINDOW"
    elif mode=="outcomes":
        if now.time()<time(20,30):return "OUTSIDE_AUDIT_WINDOW"
    else:raise ValueError("MODE")
    return None

def run(mode,*,env=None,now=None):
    env=os.environ if env is None else env
    if mode not in ("observe","outcomes"):raise ValueError("MODE")
    if env.get("NOVA_ATR_AUTOMATION_ENABLED")!="1":
        return dict(state="DISABLED",provider_calls=0,orders_enabled=False,signal_authorized=False)
    if any(env.get(k)!="1" for k in ("NOVA_ATR_FORWARD_ENABLED","NOVA_ATR_DOWN_FORWARD_ENABLED")):
        return dict(state="LANES_DISABLED",provider_calls=0,orders_enabled=False,signal_authorized=False)
    blocked=schedule_gate(mode,now or datetime.now(KST))
    if blocked:return dict(state=blocked,provider_calls=0,orders_enabled=False,signal_authorized=False)
    checks=[runner.run("preflight",env=env) for runner in (parent,down)]
    if not all(q["source"]["source_metadata_ready"] and q["source"]["first_anchor_reached"] for q in checks):
        return dict(state="SOURCE_NOT_READY",source=[q["source"] for q in checks],provider_calls=0,orders_enabled=False,signal_authorized=False)
    if mode=="outcomes":
        reports=[runner.run("outcomes",env=env) for runner in (parent,down)]
        return dict(state="OUTCOME_AUDIT",reports=[{k:v for k,v in q.items() if k!="rows"} for q in reports],provider_calls=0,orders_enabled=False,signal_authorized=False)
    with tempfile.TemporaryDirectory(prefix="nova-atr-auto-") as cache:
        path=Path(cache)
        warmed=parent.run("prewarm",env=env,cache_dir=path)
        if warmed["state"] not in ("VERIFIED_CACHE_CREATED","VERIFIED_CACHE_REUSED") or warmed["observed_sessions"]!=729 or warmed["panel_sizes"]!={"KOSPI":400,"KOSDAQ":400}:
            raise ValueError("CACHE_VERIFICATION")
        # Each lane independently verifies current DB clock before persisting.
        # A first-lane commit is never rolled back or retried if the second fails.
        first=parent.run("observe",apply=True,env=env,cache_dir=path)
        print(json.dumps(dict(lane="parent",result=first),allow_nan=False),flush=True)
        second=down.run("observe",apply=True,env=env,cache_dir=path)
    return dict(state="BOTH_LANES_READBACK",parent=first,down=second,provider_calls=0,orders_enabled=False,signal_authorized=False,independent_observation_verified=False)

def archive_handoff(env=None,*,connect=None,now=None):
    """A successful collection is a trigger, never proof of valid input.

    Reuse all existing source, clock and persistence guards. Skip both lanes
    if either already has a batch today; do not resume a partial commit.
    """
    env=os.environ if env is None else env
    def result(state):
        return dict(state=state,provider_calls=0,orders_enabled=False,signal_authorized=False,db_write=False)
    if env.get("NOVA_ATR_ARCHIVE_TRIGGER_ENABLED","0")!="1":
        return result("ARCHIVE_HANDOFF_DISABLED")
    return observe_once(env=env,connect=connect,now=now)

def observe_once(env=None,*,connect=None,now=None):
    """Shared scheduled/manual and archive-triggered duplicate guard."""
    env=os.environ if env is None else env
    def result(state):
        return dict(state=state,provider_calls=0,orders_enabled=False,signal_authorized=False,db_write=False)
    if any(env.get(k)!="1" for k in ("NOVA_ATR_AUTOMATION_ENABLED","NOVA_ATR_FORWARD_ENABLED","NOVA_ATR_DOWN_FORWARD_ENABLED")):
        return result("LANES_DISABLED")
    current=local(now or datetime.now(KST))
    blocked=schedule_gate("observe",current)
    if blocked:return result(blocked)
    from nova_atr_forward_store import TABLE as first_table
    from nova_atr_down_store import TABLE as second_table
    if connect is None:
        from psycopg import connect
    with connect(env["NOVA_ATR_WRITER_DSN"],connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_atr_writer"):
            raise ValueError("WRITER_IDENTITY")
        actual=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if not 0<=(actual-current).total_seconds()<=30 or schedule_gate("observe",actual):
            return result("HANDOFF_CLOCK_BLOCKED")
        for table in (first_table,second_table):
            if db.execute(f"SELECT 1 FROM {table} WHERE entry_day=%s",(actual.date(),)).fetchone():
                return result("EXISTING_LANE_HOLD")
    return run("observe",env=env,now=actual)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("observe","outcomes","observe_after_archive"))
    args=p.parse_args()
    try:
        from nova_sre import research_diagnostic
        result=archive_handoff() if args.mode=="observe_after_archive" else observe_once() if args.mode=="observe" else run(args.mode)
        result['sre']=research_diagnostic(result,args.mode,datetime.now(KST))
        print(json.dumps(result,allow_nan=False),flush=True)
        if args.mode=="outcomes" and os.getenv("GITHUB_ACTIONS")=="true":
            from nova_audit_job_status import outcome_job_status
            status,code=outcome_job_status("atr",result,datetime.now(KST))
            print("AUDIT_JOB_STATUS="+status,flush=True)
            if code:raise SystemExit(code)
    except Exception as exc:
        print(json.dumps(dict(state="ATR_AUTOMATION_BLOCKED",error_type=type(exc).__name__,signal_authorized=False,orders_enabled=False)),flush=True)
        raise SystemExit(1) from None
