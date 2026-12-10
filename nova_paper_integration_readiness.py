"""Read-only end-to-end paper evolution readiness audit.

Uses the existing restricted preflights; never calls a provider, writes a
research row, changes a flag, or treats a connection as verified execution.
"""
import json,os
from nova_evolution_connection_preflight import run as evolution_check
from nova_paper_depth_preflight import run as depth_check
from nova_paper_challenger_preflight import run as registry_check
from nova_evolution_forward_contract import ANCHOR
from nova_paper_risk_variant_preflight import run as risk_check
from nova_paper_live_exit_store import preflight as exit_check

FLAGS=("NOVA_EVOLUTION_FORWARD_ENABLED","NOVA_PAPER_DEPTH_ENABLED",
       "NOVA_PAPER_DEPTH_AUDIT_ENABLED","NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED",
       "NOVA_ATR_ARCHIVE_TRIGGER_ENABLED","NOVA_PAPER_RISK_VARIANT_REGISTRY_ENABLED",
       "NOVA_PAPER_VARIANT_RESEARCH_ENABLED","NOVA_PAPER_EXIT_ENABLED","NOVA_PAPER_EXIT_AUDIT_ENABLED")
def base():
    return dict(state="INTEGRATION_HOLD",virtual_only=True,orders_enabled=False,
        signal_authorized=False,auto_apply=False,adoption="HOLD",provider_calls=0,
        db_write=False,production_mutation=False,independent_performance_verified=False,
        live_feed_verified=False,live_execution_connected=False,
        first_planned_entry=ANCHOR.isoformat())

def run(env=None,*,evolution=None,depth=None,registry=None,risk=None,exit_=None):
    env=os.environ if env is None else env
    report=base()
    flags={k:("ENABLED" if env.get(k)=="1" else "DISABLED" if env.get(k,"0")=="0" else "INVALID") for k in FLAGS}
    report["configured_flags"]=flags
    checks={}
    report["checks"]=checks
    try:
        source=env.get("NOVA_ATR_SOURCE_READ_DSN","").strip()
        writer=env.get("NOVA_EVOLUTION_WRITER_DSN","").strip()
        if not source or not writer:
            checks["evolution"]={"state":"CONFIG_MISSING"}
        else:
            q=(evolution or evolution_check)(source,writer)
            if q.get("state")!="EVOLUTION_CONNECTION_PREFLIGHT_METADATA_ONLY" or q.get("orders_enabled") is not False:
                raise ValueError("EVOLUTION_SCOPE")
            s=q["source"]
            checks["evolution"]={"state":q["state"],"source_ready":s["source_metadata_ready"],
                "missing_days":s["missing_days"],"latest_published":s["latest_published"],
                "latest_stored":s["latest_stored"],"first_anchor_reached":s["first_anchor_reached"],
                "observation_window_ready":s["observation_window_ready"],
                "writer_batch_count":q["writer_batch_count"],"writer_capacity_ready":q["writer_capacity_ready"]}
    except Exception:checks["evolution"]={"state":"CHECK_BLOCKED"}
    # Existing preflight intentionally refuses enabled writers. Preserve that
    # refusal rather than overriding a flag or assuming connectivity.
    for name,fn in (("depth",depth or depth_check),("registry",registry or registry_check),
                    ("risk",risk or risk_check),("exit",exit_ or exit_check)):
        try:
            q=fn(env)
            if q.get("db_write") is not False or q.get("orders_enabled") is not False or q.get("provider_calls")!=0:
                raise ValueError("CHECK_SCOPE")
            checks[name]={k:q[k] for k in ("state","registered_records","records") if k in q}
        except Exception:checks[name]={"state":"CHECK_BLOCKED"}
    blockers=["LIVE_DEPTH_FEED_NOT_VERIFIED","AUTOMATIC_PAPER_EXECUTION_NOT_CONNECTED","PRODUCTION_ADOPTION_NOT_CONNECTED"]
    e=checks["evolution"]
    if e.get("source_ready") is not True:blockers.append("OFFICIAL_SOURCE_NOT_READY_OR_UNVERIFIED")
    if e.get("writer_capacity_ready") is not True:blockers.append("EVOLUTION_WRITER_NOT_READY_OR_UNVERIFIED")
    if e.get("first_anchor_reached") is not True:blockers.append("FIRST_ANCHOR_NOT_REACHED_OR_UNVERIFIED")
    for name in ("depth","registry","risk","exit"):
        if checks[name]["state"]!="READ_ONLY_READY":blockers.append(name.upper()+"_CONNECTION_NOT_VERIFIED")
    if flags["NOVA_EVOLUTION_FORWARD_ENABLED"]!="ENABLED":blockers.append("EVOLUTION_OBSERVATION_NOT_ENABLED")
    if flags["NOVA_PAPER_DEPTH_AUDIT_ENABLED"]!="ENABLED":blockers.append("EVENING_DEPTH_AUDIT_NOT_ENABLED")
    if flags["NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED"]!="ENABLED":blockers.append("REGISTRY_AUTOMATION_NOT_ENABLED")
    if flags["NOVA_PAPER_VARIANT_RESEARCH_ENABLED"]!="ENABLED":blockers.append("RISK_REPORT_AUTOMATION_NOT_ENABLED")
    if flags["NOVA_PAPER_EXIT_AUDIT_ENABLED"]!="ENABLED":blockers.append("EXIT_REPORT_AUTOMATION_NOT_ENABLED")
    report["blockers"]=blockers
    return report

if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True,allow_nan=False))
