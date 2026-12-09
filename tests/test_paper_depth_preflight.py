import pytest
import nova_paper_depth_preflight as p

DSN="postgresql://nova_paper_depth_writer:fixture@localhost/nova_research?sslmode=require"

class DB:
    def __init__(self,allowed=True):self.allowed=allowed;self.calls=[]
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def execute(self,sql):self.calls.append(sql);return self
    def fetchone(self):return (self.allowed,)
    def fetchall(self):return []

def test_depth_preflight_disabled_and_missing_do_not_connect():
    def forbidden(*a,**k):pytest.fail("unexpected connection")
    assert p.run({},connect=forbidden)["state"]=="CONFIG_MISSING"
    assert p.run({p.KEY:DSN,p.FLAG:"1"},connect=forbidden)["state"]=="DISABLE_BEFORE_PREFLIGHT"

def test_depth_preflight_wrong_scope_or_insecure_dsn():
    def forbidden(*a,**k):pytest.fail("unexpected connection")
    for dsn in [DSN.replace("nova_research","neondb"),DSN.replace("nova_paper_depth_writer","neondb_owner"),DSN.replace("sslmode=require","sslmode=disable"),"invalid"]:
        assert p.run({p.KEY:dsn},connect=forbidden)["state"]=="CONFIG_INVALID"

def test_depth_preflight_read_only_and_sanitized():
    db=DB()
    got=p.run({p.KEY:DSN},connect=lambda *a,**k:db)
    assert got["state"]=="READ_ONLY_READY"
    assert db.calls[0]=="SET TRANSACTION READ ONLY"
    assert db.calls[-2:]==["SELECT 1 FROM "+p.TABLE+" LIMIT 1","SELECT 1 FROM "+p.PARENT+" LIMIT 1"]
    assert all(got[k] is False for k in ("orders_enabled","execution_authorized","actual_feed_verified","db_write","independent_performance_verified"))
    assert DSN not in str(got)

def test_depth_preflight_scope_failure_and_connection_failure():
    db=DB(False)
    assert p.run({p.KEY:DSN},connect=lambda *a,**k:db)["state"]=="WRITER_SCOPE_BLOCKED"
    assert len(db.calls)==3
    def fail(*a,**k):raise RuntimeError(DSN)
    got=p.run({p.KEY:DSN},connect=fail)
    assert got["state"]=="DATABASE_UNAVAILABLE" and DSN not in str(got)
