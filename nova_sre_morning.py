"""Morning SRE checks. No provider I/O, no live orders or signal authorization.

08:30 metadata-only readiness; 08:50 bounded fallback delegates existing
immutable prospective writers. Never backfill a missed pre-open observation.
Fallback shares the primary workflow's concurrency group.
"""
import argparse,json,os
from datetime import datetime,time,timedelta
from krx_publication import local,KST
from nova_sre import stage_failure

BASE=dict(provider_calls=0,orders_enabled=False,signal_authorized=False,independent_observation_verified=False)
FLAGS={"atr":("NOVA_ATR_AUTOMATION_ENABLED","NOVA_ATR_FORWARD_ENABLED","NOVA_ATR_DOWN_FORWARD_ENABLED"),
       "evolution":("NOVA_EVOLUTION_FORWARD_ENABLED",)}
def calendar(day):
    from nova_atr_reviewed_calendar import reviewed_sessions
    from krx_calendar_verified import get_krx_calendar
    if day not in reviewed_sessions(day-timedelta(days=7),day):return None
    return local(get_krx_calendar(day).session_open(day.isoformat()).to_pydatetime())

def gate(mode,now,opening):
    now=local(now)
    if opening is None:return "NON_SESSION"
    opening=local(opening)
    if opening.date()!=now.date() or now>=opening:return "OUTSIDE_PREOPEN_WINDOW"
    if mode=="preflight":
        if not time(8,30)<=now.time()<time(8,40):return "OUTSIDE_PREFLIGHT_WINDOW"
    elif mode=="fallback":
        # Leave at least five minutes for the existing bounded runner.
        # Existing DB clocks and stores enforce the actual opening cutoff.
        if not time(8,50)<=now.time()<time(8,55) or opening-now<timedelta(minutes=5):
            return "OUTSIDE_FALLBACK_WINDOW"
    else:raise ValueError("MODE")
    return None

def summarize(q):
    s=q["source"]
    for key in ("missing_days","unexpected_days","invalid_days"):
        if not isinstance(s[key],list):raise ValueError("SOURCE_METADATA")
    return dict(source_metadata_ready=s["source_metadata_ready"] is True,
        first_anchor_reached=s["first_anchor_reached"] is True,
        latest_published=s["latest_published"],latest_stored=s["latest_stored"],
        missing_count=len(s["missing_days"]),unexpected_count=len(s["unexpected_days"]),
        invalid_count=len(s["invalid_days"]),
        observation_window_ready=s.get("observation_window_ready") is True if "observation_window_ready" in s else None,
        writer_capacity_ready=q.get("writer_capacity_ready",True) is True,
        writer_entry_day_exists=q.get("writer_entry_day_exists") is True if "writer_entry_day_exists" in q else None)

def preflight(lane,env):
    if lane=="atr":
        from nova_atr_forward_runner import run as parent
        from nova_atr_down_runner import run as down
        return [summarize(parent("preflight",env=env)),summarize(down("preflight",env=env))]
    from nova_evolution_guarded_automation import run
    return [summarize(run("preflight",env=env))]

def delegate(lane,env):
    if lane=="atr":
        from nova_atr_guarded_automation import observe_once
        return observe_once(env=env)
    from nova_evolution_guarded_automation import run
    return run("observe",env=env)

def run(lane,mode,*,env=None,clock=None,opening_for=calendar,check=preflight,observe=delegate):
    if lane not in FLAGS or mode not in ("preflight","fallback"):raise ValueError("MODE_OR_LANE")
    env=os.environ if env is None else env
    clock=clock or (lambda:datetime.now(KST))
    now=local(clock())
    common=dict(BASE,lane=lane,mode=mode,checked_kst=now.isoformat())
    def held(state,**kw):return dict(common,state=state,db_write=False,**kw)
    opening=opening_for(now.date())
    stop=gate(mode,now,opening)
    if stop:return held(stop)
    if any(env.get(k)!="1" for k in FLAGS[lane]):return held("LANE_DISABLED")
    try:
        reports=check(lane,env)
        if not isinstance(reports,list) or len(reports)!=(2 if lane=="atr" else 1):raise ValueError("SOURCE_METADATA")
        if not all(q["source_metadata_ready"] and q["first_anchor_reached"] and q["writer_capacity_ready"] for q in reports):
            return held("SOURCE_OR_CAPACITY_NOT_READY",reports=reports)
        if mode=="preflight":
            return held("METADATA_READY_NOT_OBSERVATION",reports=reports)
        if lane=="evolution" and reports[0]["writer_entry_day_exists"]:
            return held("EXISTING_LANE_HOLD",reports=reports)
        if lane=="evolution" and reports[0]["observation_window_ready"] is not True:
            return held("NOT_ELIGIBLE_OBSERVATION_DAY",reports=reports)
        # Check actual clock again after the metadata query; never start late.
        stop=gate(mode,clock(),opening)
        if stop:return held(stop,reports=reports)
        # The original ATR helper checks both daily rows before any write.
        # Evolution rechecks its own daily row, source and capacity. Shared
        # workflow concurrency serializes primary, handoff and fallback runs.
        q=observe(lane,env)
        if not isinstance(q,dict):raise ValueError("RESULT_SHAPE")
        state=q.get("state")
        if lane=="atr" and state=="BOTH_LANES_READBACK":
            if q.get("parent",{}).get("state")=="ATR_EVIDENCE_READBACK_OK" and q.get("down",{}).get("state")=="DOWN_ATR_EVIDENCE_READBACK_OK":
                return dict(common,state="ATR_FALLBACK_READBACK_OK",db_write=True)
        if lane=="evolution" and state=="EVOLUTION_EVIDENCE_READBACK_OK":
            return dict(common,state="EVOLUTION_FALLBACK_READBACK_OK",db_write=True)
        if state in ("EXISTING_LANE_HOLD","NOT_OBSERVATION_WINDOW","OUTSIDE_OBSERVATION_WINDOW","HANDOFF_CLOCK_BLOCKED","SOURCE_NOT_READY","LANES_DISABLED","DISABLED","CAPACITY_BLOCKED"):
            return held(state)
        return dict(common,state="FALLBACK_RESULT_UNCONFIRMED",db_write=None)
    except Exception as exc:
        # A thrown error after delegation may include a partial ATR commit.
        # Never infer no write or retry from an exception.
        return dict(common,state="MORNING_REVIEW_BLOCKED",db_write=False if mode=="preflight" else None,
                    diagnostic=stage_failure(exc,"SOURCE_READ"))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("preflight","fallback"));p.add_argument("lane",choices=tuple(FLAGS));a=p.parse_args()
    if os.getenv("GITHUB_REPOSITORY")!="malmalll40-collab/nova-ai-trading-v3" or os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("GITHUB_EVENT_NAME")!="schedule" or os.getenv("GITHUB_RUN_ATTEMPT")!="1":
        raise SystemExit("TRUSTED_SCHEDULE_ONLY")
    q=run(a.lane,a.mode)
    print(json.dumps(q,allow_nan=False),flush=True)
    if q["state"] in ("MORNING_REVIEW_BLOCKED","FALLBACK_RESULT_UNCONFIRMED"):raise SystemExit(1)
if __name__=="__main__":main()
