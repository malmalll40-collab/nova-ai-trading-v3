"""Scheduled capture only, never a retrospective or manual substitute."""
import json,os
from pathlib import Path
from nova_paper_cloud_ledger import require
import nova_rre_preopen_commitment as capture
import nova_rre_artifact_provenance as provenance

SAFETY=dict(signal_authorized=False,ranking_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)
def run(env,*,take=capture.capture,clock=None,scope_for=capture.scope):
    require(env.get("GITHUB_REPOSITORY")==provenance.REPO and env.get("GITHUB_REF")=="refs/heads/main"
        and env.get("GITHUB_RUN_ATTEMPT")=="1" and env.get("GITHUB_EVENT_NAME")=="schedule","TRUSTED_SCHEDULE")
    if env.get("NOVA_RRE_AUTOMATION_PAUSED")=="1":return dict(state="AUTOMATION_PAUSED",**SAFETY)
    from datetime import datetime
    now=clock or (lambda:datetime.now(capture.KST))
    if scope_for(now()) is None:return dict(state="OUTSIDE_CAPTURE_WINDOW",**SAFETY)
    dsn=env.get("NOVA_ATR_SOURCE_READ_DSN");require(bool(dsn),"SOURCE_CONFIGURATION")
    q=take(dsn,capture.key_bytes(env.get("NOVA_RRE_COMMITMENT_KEY")),env.get("GITHUB_RUN_ID",""),clock=now,scope_for=scope_for)
    if q["state"]=="PREOPEN_COMMITMENT_DRAFT":
        require(scope_for(now())==(q["decision_day"],q["entry_day"],q["opening_kst"]),"CAPTURE_SCOPE")
    return q
def main():
    try:
        provenance.check_scheduled_head(os.getenv("GITHUB_SHA",""))
        q=run(os.environ)
        committed=q["state"]=="PREOPEN_COMMITMENT_DRAFT"
        if committed:
            Path(os.environ["RUNNER_TEMP"],"rre-preopen-commitment.json").write_text(json.dumps(q,sort_keys=True,separators=(",",":"),allow_nan=False),encoding="utf-8")
        with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:f.write("committed="+str(committed).lower()+"\n")
        print("RRE_SCHEDULE_CAPTURE",json.dumps(dict(state=q["state"],committed=committed,**SAFETY)),flush=True)
    except Exception as e:
        print("RRE_SCHEDULE_CAPTURE_BLOCKED",json.dumps(dict(error_type=type(e).__name__,**SAFETY)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
