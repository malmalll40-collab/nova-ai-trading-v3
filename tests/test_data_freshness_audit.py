from datetime import date,datetime
import pytest
from krx_publication import KST
from nova_data_freshness_audit import freshness
D=[date(2026,12,d) for d in (1,2,3,4,7,8,9)]
def now(d,h,m=0):return datetime(2026,12,d,h,m,tzinfo=KST)
def test_publication_boundary_and_lag():
    q=freshness(now(8,22),D,['20261201','20261202','20261203','20261204','20261207'],[])
    assert q['state']=='CURRENT' and q['expected_published_day']=='2026-12-07'
    assert freshness(now(9,7,59),D,['20261207'],[])['state']=='CURRENT'
    q=freshness(now(9,8),D,['20261207'],[])
    assert q['missing_after_latest']==['2026-12-08'] and q['state']=='GAP_OR_LAG'
def test_gap_attempt_and_future_rejection():
    q=freshness(now(8,22),D,['20261201','20261203'],[('20261208','20261204','FAILED')])
    assert q['internal_gaps_in_review_window']==['2026-12-02']
    assert q['missing_after_latest']==['2026-12-04','2026-12-07']
    assert q['scheduler_evidence']=='ATTEMPT_RECORDED' and not q['exact_failure_cause_verified']
    with pytest.raises(ValueError):freshness(now(8,22),D,['20261208'],[])
