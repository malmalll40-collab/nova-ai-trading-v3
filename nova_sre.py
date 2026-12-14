"""SRE v0.1: closed diagnostic vocabulary and fail-closed recovery decisions.
No DB, provider, scheduler, order, or automatic retry side effects.
"""
from datetime import datetime
from krx_publication import local

STAGES=frozenset(("PUBLICATION","CONFIGURATION","SOURCE_READ","SOURCE_VERIFY","TARGET_APPEND","BRIDGE_IMPORT_OR_CALL"))
CODES=frozenset(("NOT_PUBLISHED","SOURCE_METADATA","SOURCE_COUNTS","SOURCE_READBACK","ARCHIVE_ONLY","STAGE_COUNT","TARGET_IDENTITY","SOURCE_IDENTITY","SOURCE_UNAVAILABLE","IMMUTABLE_CONFLICT","PREEXISTING_CLAIM","BUNDLE_HASH","BUNDLE_SIZE","missing or unexpected manifest","row key mismatch","incomplete snapshot","readback mismatch"))
SQLSTATES={"28P01":"AUTHENTICATION","28000":"AUTHORIZATION","42501":"PRIVILEGE","55P03":"LOCK_UNAVAILABLE","57014":"QUERY_CANCELLED","23505":"UNIQUE_CONFLICT","23503":"FOREIGN_KEY","40001":"SERIALIZATION","40P01":"DEADLOCK","08001":"CONNECTION","08006":"CONNECTION"}
def stage_failure(exc,phase):
    stage=phase if isinstance(phase,str) and phase in STAGES else "UNCLASSIFIED"
    # Never expose arbitrary exception text, SQL, host, credentials or traceback.
    code="UNCLASSIFIED"
    if type(exc) is ValueError and len(exc.args)==1 and type(exc.args[0]) is str and exc.args[0] in CODES:
        code={"missing or unexpected manifest":"MANIFEST_MISMATCH","row key mismatch":"ROW_KEY_MISMATCH","incomplete snapshot":"INCOMPLETE_SNAPSHOT","readback mismatch":"READBACK_MISMATCH"}.get(exc.args[0],exc.args[0])
    else:
        sqlstate=getattr(exc,"sqlstate",None)
        if type(sqlstate) is str and sqlstate in SQLSTATES:code=SQLSTATES[sqlstate]
        elif isinstance(exc,TimeoutError):code="TIMEOUT"
        elif isinstance(exc,ConnectionError):code="CONNECTION"
    action="PRESERVE_CLAIM_REVIEW_TERMINAL_EVIDENCE" if code=="PREEXISTING_CLAIM" else "READ_ONLY_REVIEW_REQUIRED"
    return dict(version="SRE_V0_1",phase=stage,code=code,action=action,automatic_retry=False,claim_release=False,orders_enabled=False)

def research_diagnostic(result,mode,now):
    """Annotate observed outcome; never turn late observation into an audit."""
    state=result.get("state")
    stamp=local(now)
    if mode in ("observe","observe_after_archive") and state in ("OUTSIDE_OBSERVATION_WINDOW","NOT_OBSERVATION_WINDOW","HANDOFF_CLOCK_BLOCKED"):
        action="PRESERVE_MISSED_WINDOW_NO_BACKFILL"
    elif state=="NOT_DUE_THIS_SESSION":
        action="WAIT_FOR_NEXT_ANCHOR" if result.get("source_metadata_ready") is True else "VERIFY_PUBLISHED_ARCHIVE_AND_ANCHOR"
    elif state=="SOURCE_NOT_READY":
        action="VERIFY_PUBLISHED_ARCHIVE_AND_ANCHOR"
    elif state=="NO_OBSERVATION_BATCHES":
        action="WAIT_FOR_VALID_PROSPECTIVE_OBSERVATION"
    elif state=="EXISTING_LANE_HOLD":
        action="VERIFY_EXISTING_BATCH_NO_RETRY"
    elif state in ("DISABLED","LANES_DISABLED","ARCHIVE_HANDOFF_DISABLED"):
        action="VERIFY_AUTHORIZED_ACTIVATION"
    elif state=="OUTSIDE_AUDIT_WINDOW":
        action="REVIEW_NEXT_ALLOWED_AUDIT"
    elif state in ("OUTCOME_AUDIT","BOTH_LANES_READBACK"):
        action="VERIFY_DATABASE_READBACK"
    else:
        action="REVIEW_REPORTED_STATE"
    return dict(version="SRE_V0_1",mode=mode if mode in ("observe","observe_after_archive","outcomes","preflight") else "UNKNOWN",checked_kst=stamp.isoformat(),action=action,automatic_retry=False,claim_release=False,orders_enabled=False,signal_authorized=False)
