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
