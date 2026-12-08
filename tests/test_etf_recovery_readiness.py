from datetime import datetime
from krx_publication import KST
from nova_etf_recovery_readiness import assess,DAYS
S=['20261208','20261209','20261210']
A={'20261207':'STORED'}
def run(hour,stored=None,attempts=None,d=8,session=S):
    return assess(datetime(2026,12,d,hour,tzinfo=KST),list(DAYS[:1]) if stored is None else stored,A if attempts is None else attempts,session)
def test_expired_slot_capacity_shortfall():
    q=run(22)
    assert q['state']=='RECOVERY_PLAN_REQUIRED' and len(q['missing_prefix_days'])==5
    assert q['remaining_fixed_session_days']==['20261209'] and q['max_remaining_requests']==3
    assert q['capacity_shortfall']==2 and q['minimum_additional_sessions']==1
    assert q['continuous_prefix_gate_blocks_now'] and not q['activation_authorized']
def test_no_automatic_retry_or_assumed_session():
    q=run(21,attempts=dict(A,**{'20261208':'FAILED'}))
    assert q['state']=='CLAIM_OR_FAILURE_REVIEW_REQUIRED'
    assert run(22,session=[])['max_remaining_requests']==0
def test_prefix_gap_and_pilot_absence():
    assert run(21,stored=[DAYS[0],DAYS[2]])['state']=='PREFIX_GAP_REVIEW_REQUIRED'
    assert run(21,attempts={})['state']=='ORIGINAL_PILOT_UNCONFIRMED'
def test_complete_metadata_not_activation():
    q=run(21,stored=list(DAYS))
    assert q['state']=='PREFIX_METADATA_COMPLETE' and q['continuous_content_verification_required']
    assert not q['receipt_content_verified'] and q['provider_calls']==0
