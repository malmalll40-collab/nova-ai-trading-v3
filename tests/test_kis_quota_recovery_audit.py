from datetime import datetime,timedelta,timezone
from research_kis_quota_recovery_audit import classify,FIELDS
NOW=datetime(2026,12,10,tzinfo=timezone.utc)
OLD=NOW-timedelta(seconds=121)

def test_legacy_columns_and_null_claim_do_not_authorize_recovery():
    q=classify([dict(kind='foreground',finished_at=None),dict(kind='research',finished_at=None)],
        now=NOW,columns=FIELDS[:4])
    assert q['state']=='INDEPENDENT_COMPLETION_EVIDENCE_REQUIRED'
    assert q['counts']['foreground']['legacy_unknown']==1
    assert q['counts']['research']['legacy_unknown']==1
    assert not q['lifecycle_columns_complete'] and not q['recovery_authorized']

def test_only_tracked_undispatched_past_grace_is_review_candidate():
    q=classify([dict(kind='research',research_claimed_at=OLD),dict(kind='research',research_claimed_at=NOW),
        dict(kind='foreground',foreground_claimed_at=OLD,foreground_dispatched_at=OLD)],
        now=NOW,columns=FIELDS)
    assert q['counts']['research']['tracked_undispatched']==2
    assert q['counts']['research']['past_grace']==1
    assert q['counts']['foreground']['dispatch_unconfirmed']==1
    assert q['state']=='INDEPENDENT_COMPLETION_EVIDENCE_REQUIRED' and not q['recovery_authorized']

def test_inconsistent_or_future_timestamps_fail_closed():
    q=classify([dict(kind='research',research_dispatched_at=OLD),
        dict(kind='foreground',foreground_claimed_at=NOW+timedelta(seconds=1)),
        dict(kind='foreground',foreground_claimed_at=OLD,foreground_dispatched_at=OLD-timedelta(seconds=1))],
        now=NOW,columns=FIELDS)
    assert q['counts']['research']['inconsistent']==1
    assert q['counts']['foreground']['inconsistent']==2
    assert not q['recovery_authorized']

def test_clean_is_not_provider_entitlement_and_unknown_schema_blocks():
    q=classify([],now=NOW,columns=FIELDS)
    assert q['state']=='NO_UNFINISHED_OBSERVED' and not q['account_quota_verified']
    assert not q['orders_enabled'] and not q['recovery_authorized']
    assert classify([],now=NOW,columns=[])['state']=='SCHEMA_UNVERIFIED'


def test_startup_audit_reports_legacy_holds_without_release():
    from research_kis_quota_recovery_audit import safe_inspect
    q=classify([dict(kind='foreground'),dict(kind='foreground'),dict(kind='research')],
               now=NOW,columns=FIELDS)
    q['dsn']='secret';q['lease_ids']=['secret'];q['recovery_authorized']=True
    out=safe_inspect('configured',reader=lambda _:q)
    assert out['state']=='INDEPENDENT_COMPLETION_EVIDENCE_REQUIRED'
    assert out['unfinished_total']==3 and out['lifecycle_columns_complete']
    assert out['counts']['foreground']['legacy_unknown']==2
    assert not out['recovery_authorized'] and not out['db_write']
    assert out['provider_calls']==0 and 'secret' not in str(out)

def test_startup_audit_fails_closed_and_sanitizes():
    from research_kis_quota_recovery_audit import safe_inspect
    def fail(_):raise RuntimeError('secret credential')
    assert safe_inspect('',reader=fail)['state']=='NOT_CONFIGURED'
    out=safe_inspect('configured',reader=fail)
    assert out['state']=='AUDIT_UNAVAILABLE' and 'secret' not in str(out)
    assert not out['recovery_authorized']
    q=classify([],now=NOW,columns=FIELDS)
    q['counts']['research']['legacy_unknown']=1
    assert safe_inspect('configured',reader=lambda _:q)['state']=='AUDIT_UNAVAILABLE'

def test_startup_audit_clean_not_activation_or_quota_proof():
    from research_kis_quota_recovery_audit import safe_inspect
    out=safe_inspect('configured',reader=lambda _:classify([],now=NOW,columns=FIELDS))
    assert out['unfinished_total']==0 and out['state']=='NO_UNFINISHED_OBSERVED'
    assert not out['account_quota_verified'] and not out['recovery_authorized']

def test_startup_audit_preserves_schema_and_limit_errors():
    from research_kis_quota_recovery_audit import safe_inspect
    for state in ('SCHEMA_UNVERIFIED','AUDIT_LIMIT_EXCEEDED'):
        out=safe_inspect('configured',reader=lambda _:dict(state=state))
        assert out['state']==state and not out['db_write']
