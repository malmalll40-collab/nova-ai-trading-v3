import pytest
import nova_paper_challenger_preflight as p

DSN="postgresql://nova_paper_challenger_writer:test_only@localhost/nova_research?sslmode=require"
ENV={p.KEY:DSN}
def forbidden(*a,**k):
    pytest.fail("unexpected connection")

def test_preflight_disabled_or_missing_no_connection():
    for env,state in [({},"CONFIG_MISSING"),({p.FLAG:"1",p.KEY:DSN},"DISABLE_BEFORE_PREFLIGHT")]:
        assert p.run(env,connect=forbidden)["state"]==state

def test_preflight_wrong_database_role_or_tls_blocked():
    for dsn in [DSN.replace("nova_research","neondb"),DSN.replace("nova_paper_challenger_writer","neondb_owner"),DSN.replace("sslmode=require","sslmode=disable")]:
        assert p.run({p.KEY:dsn},connect=forbidden)["state"]=="CONFIG_INVALID"

class DB:
    def __init__(self,readonly="on",permitted=True,n=0):
        self.ro=readonly;self.permitted=permitted;self.n=n;self.calls=[];self.value=None
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def execute(self,sql):
        self.calls.append(sql)
        if sql.startswith("SELECT current_setting"):self.value=(self.ro,)
        elif sql==p.PERMISSIONS:self.value=(self.permitted,)
        elif sql.startswith("SELECT count(*)"):self.value=(self.n,)
        return self
    def fetchone(self):return self.value

def test_preflight_readonly_zero_records():
    d=DB()
    q=p.run(ENV,connect=lambda *a,**k:d)
    assert q["state"]=="READ_ONLY_READY" and q["registered_records"]==0
    assert q["db_write"] is False and q["orders_enabled"] is False
    assert q["execution_authorized"] is False
    assert d.calls[0]=="SET TRANSACTION READ ONLY" and len(d.calls)==5

def test_preflight_failclosed_permissions_and_count():
    for d,state in [(DB(readonly="off"),"READ_ONLY_BLOCKED"),(DB(permitted=False),"WRITER_SCOPE_BLOCKED"),(DB(n=17),"REGISTRY_CAP_BLOCKED")]:
        assert p.run(ENV,connect=lambda *a,**k:d)["state"]==state

def test_preflight_sanitizes_connection_error():
    def fail(*a,**k):raise RuntimeError("secret fixture")
    q=p.run(ENV,connect=fail)
    assert q["state"]=="DATABASE_UNAVAILABLE" and "secret" not in str(q)
