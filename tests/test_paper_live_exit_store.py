import pytest
import nova_paper_live_exit_store as m
import nova_paper_risk_variant_preflight as v

def test_exit_disabled_never_reads_or_writes(monkeypatch):
    monkeypatch.setattr(m,"source_context",lambda *args:pytest.fail("unexpected source"))
    assert m.append("", "", None, "", "", None)["state"]=="DISABLED"
    assert m.guarded_audit({})["state"]=="AUDIT_DISABLED"

def test_exit_config_requires_exact_restricted_identity():
    m.config("postgresql://nova_paper_exit_writer:fixture@localhost/nova_research?sslmode=require")
    for dsn in ("postgresql://wrong:fixture@localhost/nova_research?sslmode=require",
                "postgresql://nova_paper_exit_writer:fixture@localhost/neondb?sslmode=require",
                "postgresql://nova_paper_exit_writer:fixture@localhost/nova_research?sslmode=disable"):
        with pytest.raises(ValueError):m.config(dsn)

def test_exit_preflight_scope_and_no_writes():
    class DB:
        def __init__(self):self.calls=[]
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def execute(self,sql,*args):
            self.calls.append(sql);return self
        def fetchone(self):return (True,) if self.calls[-1]==m.PERMISSIONS else (0,)
    db=DB()
    env={m.KEY:"postgresql://nova_paper_exit_writer:fixture@localhost/nova_research?sslmode=require"}
    assert m.preflight(env,connect=lambda *a,**k:db)["state"]=="READ_ONLY_READY"
    assert db.calls[0]=="SET TRANSACTION READ ONLY"
    assert m.preflight(dict(env,**{m.FLAG:"1"}))["state"]=="DISABLE_BEFORE_PREFLIGHT"

def test_risk_preflight_read_only_default_disabled():
    assert v.run({})["state"]=="CONFIG_MISSING"
    assert v.run({v.reg.FLAG:"1"})["state"]=="DISABLE_BEFORE_PREFLIGHT"
    class DB:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def execute(self,sql,*a):self.sql=sql;return self
        def fetchone(self):return (True,) if self.sql==v.reg.PERMISSIONS else (0,)
    dsn="postgresql://nova_paper_risk_variant_writer:fixture@localhost/nova_research?sslmode=require"
    assert v.run({v.reg.KEY:dsn},connect=lambda *a,**k:DB())["state"]=="READ_ONLY_READY"

def test_record_cap():
    class DB:
        def execute(self,*a):return self
        def fetchall(self):return [None]*1001
    with pytest.raises(ValueError):m.records(DB(),None,"","")
