"""Automatic archival only after a successful scheduled capture. No orders."""
import os,json
from nova_paper_cloud_ledger import require
import nova_rre_artifact_provenance as provenance
import nova_rre_authenticated_pipeline as pipeline
import nova_rre_commitment_store as ledger

def run(env,*,client_factory=provenance.GitHub,archive=pipeline.verify_archive,readiness=pipeline.readiness):
    require(env.get("GITHUB_REPOSITORY")==provenance.REPO and env.get("GITHUB_REF")=="refs/heads/main"
        and env.get("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
    event=env.get("GITHUB_EVENT_NAME")
    require(event in ("push","workflow_run"),"EVENT")
    if event=="push":
        q=readiness(env);return dict(q,automatic_archive=False)
    if env.get("NOVA_RRE_AUTOMATION_PAUSED")=="1":
        return dict(state="AUTOMATION_PAUSED",db_write=False,**pipeline.SAFETY)
    run_id=int(env.get("UPSTREAM_RUN_ID","0"));require(ledger.posint(run_id),"RUN_ID")
    client=client_factory(env.get("GH_TOKEN"))
    run=client.get("/actions/runs/"+str(run_id))
    require(run["id"]==run_id and run["path"]==provenance.SCHEDULED_WORKFLOW
        and run["event"]=="schedule" and run["head_branch"]=="main"
        and run["repository"]["id"]==run["head_repository"]["id"]==provenance.REPO_ID
        and type(run["run_attempt"]) is int and run["run_attempt"]==1
        and run["status"]=="completed" and run["conclusion"]=="success","SCHEDULED_ORIGIN")
    listing=client.get("/actions/runs/"+str(run_id)+"/artifacts?per_page=100")
    if listing["total_count"]==0 and listing["artifacts"]==[]:
        return dict(state="NO_COMMITMENT_ARTIFACT",run_id=run_id,db_write=False,**pipeline.SAFETY)
    require(listing["total_count"]==1 and len(listing["artifacts"])==1,"ARTIFACT_COUNT")
    # The only automatic writer authorization is this reviewed scheduled caller.
    # Legacy artifact-only archive is disabled; existing variables are untouched.
    return archive(dict(env,NOVA_RRE_VERIFIED_ARCHIVE_ENABLED="1"),run_id)

def main():
    try:
        provenance.check_scheduled_head(os.getenv("GITHUB_SHA",""))
        q=run(os.environ)
        print("RRE_AUTO_ARCHIVE_STATUS",json.dumps(q,allow_nan=False),flush=True)
    except Exception as exc:
        print("RRE_AUTO_ARCHIVE_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,
            db_write=False if os.getenv("GITHUB_EVENT_NAME")=="push" else None,**pipeline.SAFETY)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
