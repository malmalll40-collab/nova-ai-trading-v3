from datetime import datetime,timezone,timedelta
from contextlib import contextmanager
import pytest
from nova_v578_kis_telemetry import LocalTelemetry
from nova_v579_admission import QuotaEvidence,ResearchBlocked
from research_kis_transport_gate import SharedRequestGate

NOW=datetime(2026,11,26,tzinfo=timezone.utc)

class Ledger:
    def __init__(self):
        self.claims=[];self.finished=[];self.busy=False;self.fail=False;self.marked=[];self.mark_ok=True
    def claim(self,kind,limit):
        self.claims.append((kind,limit))
        return None if self.busy else len(self.claims)
    def mark_research_dispatched(self,lease):
        self.marked.append(lease)
        return self.mark_ok
    def finish(self,lease):
        self.finished.append(lease)
        if self.fail:raise RuntimeError('secret db detail')
        return True

def proof():
    return QuotaEvidence(NOW,4,True,True)

def test_foreground_dispatch_claims_and_finishes_one_slot():
    db=Ledger();t=LocalTelemetry(shared_gate=SharedRequestGate(db,4))
    with t.physical(token=True):
        assert db.claims==[('foreground',4)] and db.finished==[]
        assert t.snapshot()['physical_active']==1
    assert db.finished==[1] and t.snapshot()['physical_attempts_total']==1

def test_refused_slot_never_counts_or_dispatches():
    db=Ledger();db.busy=True;t=LocalTelemetry(shared_gate=SharedRequestGate(db,4))
    with pytest.raises(ResearchBlocked,match='SHARED_QUOTA_BUSY'):
        with t.physical():pytest.fail('dispatch must be blocked')
    assert t.snapshot()['physical_attempts_total']==0 and not db.finished

def test_uncertain_dispatch_retains_slot():
    db=Ledger();t=LocalTelemetry(shared_gate=SharedRequestGate(db,4))
    with pytest.raises(TimeoutError):
        with t.physical():raise TimeoutError('unknown provider outcome')
    assert not db.finished and t.snapshot()['physical_active']==0
    assert t.snapshot()['recent_provider_errors']==1

def test_research_requires_independent_evidence_before_ledger():
    db=Ledger();t=LocalTelemetry(wall=lambda:NOW,shared_gate=SharedRequestGate(db,4))
    with pytest.raises(ResearchBlocked,match='ACCOUNT_QUOTA_UNVERIFIED'):
        with t.research_attempt(None):pytest.fail('dispatch')
    assert not db.claims

def test_research_rechecks_after_shared_claim_and_releases_if_stale():
    db=Ledger();times=iter([NOW,NOW+timedelta(seconds=6)])
    t=LocalTelemetry(wall=lambda:next(times),shared_gate=SharedRequestGate(db,4))
    with pytest.raises(ResearchBlocked,match='ACCOUNT_QUOTA_STALE'):
        with t.research_attempt(proof()):pytest.fail('dispatch')
    assert db.claims==[('research',4)] and db.finished==[1]
    assert t._total==0

def test_research_success_is_counted_once():
    db=Ledger();t=LocalTelemetry(wall=lambda:NOW,shared_gate=SharedRequestGate(db,4))
    with t.research_attempt(proof()):
        assert t.snapshot()['research_active']==1
    assert db.claims==[('research',4)] and db.finished==[1]
    assert t.snapshot()['research_attempts_total']==1
    assert not t.snapshot()['verified']

def test_release_failure_is_sanitized_without_reissuing():
    db=Ledger();db.fail=True;t=LocalTelemetry(shared_gate=SharedRequestGate(db,4))
    with pytest.raises(ResearchBlocked,match='SHARED_QUOTA_RELEASE_UNVERIFIED') as exc:
        with t.physical():pass
    assert 'secret' not in str(exc.value) and db.claims==[('foreground',4)]

def test_research_durable_marker_precedes_transport():
    db=Ledger();t=LocalTelemetry(wall=lambda:NOW,shared_gate=SharedRequestGate(db,4))
    with t.research_attempt(proof()):
        assert db.marked==[1] and not db.finished
    assert db.finished==[1]

def test_cancelled_or_unverified_marker_prevents_dispatch():
    db=Ledger();db.mark_ok=False
    t=LocalTelemetry(wall=lambda:NOW,shared_gate=SharedRequestGate(db,4))
    with pytest.raises(ResearchBlocked,match='SHARED_QUOTA_DISPATCH_UNVERIFIED'):
        with t.research_attempt(proof()):pytest.fail('must not dispatch')
    assert db.marked==[1] and not db.finished

def test_ambiguous_research_transport_keeps_marked_lease():
    db=Ledger();t=LocalTelemetry(wall=lambda:NOW,shared_gate=SharedRequestGate(db,4))
    with pytest.raises(TimeoutError):
        with t.research_attempt(proof()):raise TimeoutError('ambiguous')
    assert db.marked==[1] and not db.finished

@pytest.mark.parametrize('marker_ok',[True,False])
def test_opt_in_foreground_marker_before_physical_dispatch(marker_ok):
    class TrackedLedger(Ledger):
        def claim(self,kind,limit,*,track_foreground=False):
            assert track_foreground is True and kind=='foreground'
            return super().claim(kind,limit)
        def mark_foreground_dispatched(self,lease):
            self.marked.append(lease)
            return marker_ok
    db=TrackedLedger()
    t=LocalTelemetry(shared_gate=SharedRequestGate(db,4,foreground_lifecycle=True))
    if marker_ok:
        with t.physical():
            assert db.marked==[1] and not db.finished
        assert db.finished==[1]
    else:
        with pytest.raises(ResearchBlocked,match='SHARED_QUOTA_DISPATCH_UNVERIFIED'):
            with t.physical():pytest.fail('unverified foreground dispatch')
        assert db.marked==[1] and not db.finished

def test_opt_in_foreground_ambiguous_dispatch_remains_held():
    class TrackedLedger(Ledger):
        def claim(self,kind,limit,*,track_foreground=False):
            assert track_foreground is True
            return super().claim(kind,limit)
        def mark_foreground_dispatched(self,lease):
            self.marked.append(lease)
            return True
    db=TrackedLedger()
    t=LocalTelemetry(shared_gate=SharedRequestGate(db,4,foreground_lifecycle=True))
    with pytest.raises(TimeoutError):
        with t.physical():raise TimeoutError('ambiguous')
    assert db.marked==[1] and not db.finished
