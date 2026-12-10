"""Read-only fixed artifact retrieval for private self-evolution reports.
No client-provided URL, token forwarding, paper account writes or activation.
"""
import nova_paper_scorecard_sync as transport
from nova_paper_cloud_ledger import require
from nova_paper_self_evolution_feedback import POLICY_SHA as FEEDBACK_SHA

SOURCES={
    "feedback":("nova-paper-feedback","nova-paper-feedback-report.json"),
    "registry":("nova-paper-challenger-registry","nova-paper-challenger-registry.json"),
    "exit":("nova-paper-exit-report","nova-paper-exit-report.json"),
    "risk":("nova-paper-risk-variants","nova-paper-risk-variants.json"),
}
FB_STATES={"COLLECTING","DISCOVERY_REVIEW_ONLY","DATA_QUALITY_HOLD","SOURCE_BLOCKED","FEEDBACK_BLOCKED"}
RG_STATES={"REGISTRY_DISABLED","REGISTRY_REVIEW_ONLY","REGISTRY_BLOCKED_OR_UNCERTAIN"}

def safe_scope(q):
    require(isinstance(q,dict) and q.get("virtual_only") is True
            and q.get("adoption")=="HOLD" and q.get("provider_calls")==0
            and all(q.get(k) is False for k in ("orders_enabled","signal_authorized","auto_apply",
                "independent_performance_verified","production_mutation")),"REPORT_SCOPE")

def decode(raw,kind):
    q=transport.unpack_document(raw,SOURCES[kind][1])
    if kind=="exit":
        from nova_paper_report_validation import exit_report
        return exit_report(q)
    if kind=="risk":
        from nova_paper_report_validation import risk_report
        return risk_report(q)
    safe_scope(q)
    if kind=="feedback":
        require(q.get("state") in FB_STATES and q.get("policy_sha256")==FEEDBACK_SHA
            and q.get("db_write") is False,"FEEDBACK_SCOPE")
        proposals=q.get("proposals")
        require(isinstance(proposals,list) and len(proposals)<=3,"PROPOSALS")
        for p in proposals:
            require(isinstance(p,dict) and p.get("adoption")=="HOLD"
                    and p.get("signal_authorized") is False and p.get("orders_enabled") is False,"PROPOSAL_SCOPE")
        keys=("state","policy_sha256","virtual_only","orders_enabled","signal_authorized","auto_apply",
              "adoption","independent_performance_verified","production_mutation","provider_calls","db_write",
              "source_report_sha256","settled_rounds","pending_rounds","missing_rounds","blocked_rounds","diagnostics","proposals")
    else:
        require(q.get("state") in RG_STATES,"REGISTRY_SCOPE")
        if q["state"]=="REGISTRY_REVIEW_ONLY":
            from nova_paper_shadow_adoption_guard import POLICY_SHA
            reviews=q.get("reviews")
            require(isinstance(reviews,list) and len(reviews)<=2,"REVIEWS")
            for row in reviews:
                require(isinstance(row,dict) and row.get("registry_readback_verified") is True,"REGISTRY_READBACK")
                g=row.get("shadow_guard");safe_scope(g)
                require(g.get("policy_sha256")==POLICY_SHA and g.get("production_policy_unchanged") is True
                        and g.get("shadow_execution_authorized") is False and g.get("db_write") is False,"SHADOW_SCOPE")
            q=dict(q,reviews=[{k:r[k] for k in ("challenger","freeze_sha256","stored_at","registry_readback_verified","shadow_guard")} for r in reviews])
        keys=("state","virtual_only","orders_enabled","signal_authorized","auto_apply","adoption",
              "independent_performance_verified","production_mutation","provider_calls","db_write",
              "registered","registered_total","feedback_state","reviews")
    return {k:q[k] for k in keys if k in q}

def fetch(kind,env=None,*,session_factory=None):
    require(kind in SOURCES,"REPORT_KIND")
    return transport._fetch(SOURCES[kind][0],lambda raw:decode(raw,kind),
                            "paper_evolution",env,session_factory=session_factory,
                            workflow={"exit":".github/workflows/nova-paper-exit-research.yml","risk":".github/workflows/nova-paper-risk-variant-research.yml"}.get(kind,transport.WORKFLOW))
