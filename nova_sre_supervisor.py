"""SRE v1 supervisory review, read-only, no execution or recovery authority.

Explicit invocation only. Existing narrow recovery workflows keep their own
authorization, time, source and persistence guards. No scheduler or broker IO.
"""
from datetime import date,datetime,timedelta
import json,os
from nova_sre_incident_memory import read,suggest,CASES,SAFETY
from nova_sre import stage_failure
from krx_publication import KST,local

DAY=date(2026,12,9)
DIGEST=CASES["KRX_STAGE_20261209"]["target_sha256"]
def stage_review(dsn):
    from research_energy_pro.archive_import_dec09 import check,evidence,ISO
    from research_v30.volume_daily_stage import verify
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        check(c)
        evidence(c)
        row=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(ISO,)).fetchone()
        if row!=(DIGEST,):raise ValueError("IMMUTABLE_CONFLICT")
        q=verify(c,ISO,DIGEST)
        if q["stock_rows"]!=2770 or q["index_rows"]!=2:raise ValueError("STAGE_COUNT")
        return dict(state="REVIEWED_HISTORICAL_REPAIR_READBACK_OK",stock_rows=2770,index_rows=2,
                    digest=DIGEST,claim_preserved=True,prospective_receipt=False,**SAFETY)
def memory_review(dsn):
    import psycopg
    return read(lambda:psycopg.connect(dsn,connect_timeout=5))
def broker_review(dsn,day):
    from nova_sre_broker_evidence import inspect
    return inspect(dsn,day)
def night_review(lane,now,token):
    from nova_sre_night_audit import decide,api_get
    from nova_atr_reviewed_calendar import reviewed_sessions
    # Observer only, no dispatch or fallback invocation. -1 never matches a real run.
    state=decide(lane,now,-1,lambda path,q:api_get(path,q,token),
                 lambda d:d in reviewed_sessions(d-timedelta(days=7),d))
    return dict(state=state,**SAFETY)
def guarded(fn,*args):
    try:return fn(*args)
    except Exception as exc:
        return dict(state="REVIEW_BLOCKED",diagnostic=stage_failure(exc,"SOURCE_READ"),**SAFETY)
def lane(q,allowed):
    if not isinstance(q,dict):return "REVIEW_BLOCKED"
    if any(q.get(k) is not v for k,v in SAFETY.items() if k!="provider_calls" and k in q):
        return "REVIEW_BLOCKED"
    if type(q.get("provider_calls")) is not int or q["provider_calls"]!=0:return "REVIEW_BLOCKED"
    if q.get("state") not in allowed:return "REVIEW_BLOCKED"
    return q["state"]
def synthesize(stage,broker,memory,night,now):
    stage_state=lane(stage,{"REVIEWED_HISTORICAL_REPAIR_READBACK_OK"})
    if stage_state!="REVIEW_BLOCKED" and (stage.get("digest")!=DIGEST or stage.get("stock_rows")!=2770 or stage.get("index_rows")!=2 or stage.get("claim_preserved") is not True or stage.get("prospective_receipt") is not False):
        stage_state="REVIEW_BLOCKED"
    broker_state=lane(broker,{"BROKER_EVIDENCE_COMPARISON"})
    if broker_state=="BROKER_EVIDENCE_COMPARISON":
        if broker.get("recovery_authorized") is not False or broker.get("account_quota_verified") is not False or broker.get("kiwoom_evidence_applies_to_kis") is not False or broker.get("db_write") is not False or type(broker.get("unfinished_slots")) is not int or broker["unfinished_slots"]<0:
            broker_state="REVIEW_BLOCKED"
        else:broker_state="UNFINISHED_CLAIMS_HOLD" if broker["unfinished_slots"] else "ENTITLEMENT_AND_COVERAGE_REVIEW"
    memory_ok=isinstance(memory,list)
    if memory_ok:
        from nova_sre_incident_memory import encode,decode
        seen=set()
        try:
            for r in memory:
                key=r["case_id"];body,h=encode(key)
                if key in seen or r!=decode(key,h,body):raise ValueError("CASE_INTEGRITY")
                seen.add(key)
            if seen!=set(CASES):raise ValueError("MISSING_REVIEWED_CASE")
        except (ValueError,KeyError,TypeError,AttributeError):memory_ok=False
    stage_match=suggest("KRX_STAGE","PREEXISTING_CLAIM",memory if memory_ok else [])
    broker_match=suggest("KIS_QUOTA","LEGACY_UNFINISHED",memory if memory_ok else [])
    nightly={}
    for key in ("atr","evolution"):
        nightly[key]=lane(night.get(key),{"OUTSIDE_BACKUP_WINDOW","ACTIVE_RUN_HOLD","AUDIT_RECEIPT_EXISTS","NO_RECEIPT_READ_ONLY_FALLBACK","NOT_REQUESTED"})
    blocked=stage_state=="REVIEW_BLOCKED" or broker_state=="REVIEW_BLOCKED" or not memory_ok or "REVIEW_BLOCKED" in nightly.values()
    return dict(version="SRE_V1_REVIEW",state="PARTIAL_REVIEW_BLOCKED" if blocked else "REVIEW_COMPLETE_NOT_RECOVERY_AUTHORIZED",
      checked_kst=local(now).isoformat(),stage=stage_state,broker=broker_state,memory="VERIFIED_REVIEWED_CASES" if memory_ok else "MEMORY_UNAVAILABLE",
      night=nightly,history=[stage_match,broker_match],fresh_evidence_required=True,independent_observation_verified=False,
      recovery_authorized=False,db_write=False,**SAFETY)
def run(env=None,now=None):
    env=os.environ if env is None else env
    now=local(now or datetime.now(KST))
    stage=guarded(stage_review,env.get("NOVA_VOLUME_RESEARCH_DSN","")) if env.get("NOVA_VOLUME_RESEARCH_DSN") else None
    broker=guarded(broker_review,env.get("NOVA_SRE_BROKER_READ_DSN",""),date(2026,12,10)) if env.get("NOVA_SRE_BROKER_READ_DSN") else None
    memory=guarded(memory_review,env.get("NOVA_SRE_WRITER_DSN","")) if env.get("NOVA_SRE_WRITER_DSN") else None
    night={k:guarded(night_review,k,now,env["NOVA_SRE_ACTIONS_READ_TOKEN"]) if env.get("NOVA_SRE_ACTIONS_READ_TOKEN") else dict(state="NOT_REQUESTED",**SAFETY) for k in ("atr","evolution")}
    return synthesize(stage,broker,memory,night,now)
if __name__=="__main__":
    print(json.dumps(run(),allow_nan=False))
