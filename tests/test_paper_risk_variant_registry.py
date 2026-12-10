from datetime import timedelta
import pytest
import nova_paper_risk_variant_registry as m
from test_paper_risk_variant_future import fixture

def test_disabled_registry_never_connects(monkeypatch):
    monkeypatch.setattr(m,"sync",lambda *args,**kw:pytest.fail("unexpected connection"))
    assert m.guarded({})["state"]=="VARIANT_REGISTRY_DISABLED"
    with pytest.raises(ValueError):m.guarded({m.FLAG:"1"})
    with pytest.raises(ValueError):m.guarded({m.FLAG:"yes"})

def test_freeze_pack_roundtrip():
    q,ds,now=fixture(12)
    args=m.pack(q,"half_slot",now,ds)
    got=m.decode((*args,now+timedelta(seconds=1)),now+timedelta(seconds=2),ds)
    assert got["freeze"]["variant"]=="half_slot" and got["discovery"]==q

def test_digest_and_clock_fail_closed():
    q,ds,now=fixture(12);args=m.pack(q,"half_slot",now,ds)
    with pytest.raises(ValueError):m.decode((*args,now+timedelta(seconds=11)),now+timedelta(seconds=12),ds)
    broken=list(args);broken[4]="0"*64
    with pytest.raises(ValueError):m.decode((*broken,now),now,ds)
    broken=list(args);broken[1]="regime_bracket"
    with pytest.raises(ValueError):m.decode((*broken,now),now,ds)

def test_config_exact_restricted_identity():
    m.config("postgresql://nova_paper_risk_variant_writer:fixture@localhost/nova_research?sslmode=require")
    for bad in ("postgresql://wrong:fixture@localhost/nova_research?sslmode=require",
                "postgresql://nova_paper_risk_variant_writer:fixture@localhost/neondb?sslmode=require",
                "postgresql://nova_paper_risk_variant_writer:fixture@localhost/nova_research?sslmode=disable"):
        with pytest.raises(ValueError):m.config(bad)

def test_capacity_blocked():
    class DB:
        def execute(self,*args):return self
        def fetchall(self):return [None]*17
    with pytest.raises(ValueError):m.rows(DB())
