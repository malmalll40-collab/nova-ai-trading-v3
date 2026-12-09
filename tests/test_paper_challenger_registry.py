from datetime import timedelta
import pytest
import nova_paper_challenger_registry as r
import nova_paper_self_evolution_feedback as fb
from test_paper_challenger_validation import report,T

def fixture():
    d=report(12)
    p=fb.evaluate(d)["proposals"][0]
    return r.pack(d,p["proposal_sha256"],T)

def test_registry_roundtrip():
    args=fixture()
    q=r.decode((*args,T+timedelta(seconds=1)),T+timedelta(seconds=2))
    assert q["freeze"]["freeze_sha256"]==args[2]
    assert q["discovery"]==report(12)

def test_registry_digest_and_identity():
    a=fixture()
    for bad in [(*a[:5],a[5]+b" "), (a[0],"wrong",*a[2:])]:
        with pytest.raises(ValueError):
            r.decode((*bad,T),T)

def test_registry_reject_backdated_and_future_storage():
    a=fixture()
    for stored,now in [(T+timedelta(seconds=11),T+timedelta(seconds=12)),(T-timedelta(seconds=1),T),(T+timedelta(seconds=2),T)]:
        with pytest.raises(ValueError,match="REGISTRY_CLOCK"):
            r.decode((*a,stored),now)

def test_registry_disabled_has_no_io(monkeypatch):
    monkeypatch.setattr(r,"sync",lambda *a,**k:pytest.fail("unexpected sync"))
    q=r.guarded({})
    assert q["state"]=="REGISTRY_DISABLED" and q["db_write"] is False
    assert q["orders_enabled"] is False and q["auto_apply"] is False

def test_registry_missing_configuration():
    with pytest.raises(ValueError,match="REGISTRY_CONFIGURATION"):
        r.guarded({r.FLAG:"1"})
