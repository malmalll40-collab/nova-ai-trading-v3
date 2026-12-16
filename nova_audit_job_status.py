"""Truthful Actions exit status for guarded outcomes; no dispatch or writes.

Reuse the approved receipt predicate unchanged. Never authorize observations,
extend a window, alter an outcome report, or create a receipt here.
"""
import json,sys
from datetime import datetime,time,timedelta
from krx_publication import local
from nova_sre_night_audit import PRIMARY,readonly,receipt

def outcome_job_status(lane,report,now,*,is_session=None):
    now=local(now)
    if lane not in PRIMARY or not readonly(report):
        return "AUDIT_UNCONFIRMED",1
    if is_session is None:
        from nova_atr_reviewed_calendar import reviewed_sessions
        is_session=lambda day:day in reviewed_sessions(day-timedelta(days=7),day)
    if not is_session(now.date()):
        return "NON_SESSION",0
    state=report.get("state")
    if state in ("OUTSIDE_AUDIT_WINDOW","SOURCE_NOT_READY","DISABLED","LANES_DISABLED"):
        return state,1
    try:
        stamp=report.get("sre")
        if not isinstance(stamp,dict):return "AUDIT_UNCONFIRMED",1
        raw=datetime.fromisoformat(stamp["checked_kst"])
        if raw.tzinfo is None or raw.utcoffset() is None:return "AUDIT_UNCONFIRMED",1
        checked=local(raw)
        if checked.date()!=now.date() or checked.time()<time(20,30) or checked>now:
            return "AUDIT_UNCONFIRMED",1
        q=receipt(lane,report,now)
    except (ValueError,TypeError,KeyError,AttributeError):
        return "AUDIT_UNCONFIRMED",1
    if q is None:return "AUDIT_UNCONFIRMED",1
    return q["state"],0


def emit_outcome_report(lane,report,now,*,is_session=None):
    """Keep the tee'd stdout a single JSON document; status is stderr only."""
    print(json.dumps(report,allow_nan=False),flush=True)
    status,code=outcome_job_status(lane,report,now,is_session=is_session)
    print("AUDIT_JOB_STATUS="+status,file=sys.stderr,flush=True)
    return code
