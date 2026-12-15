from datetime import date
import pytest
from nova_db_research_integrity import inspect,run,MAX_TOTAL_BYTES

D=date(2026,12,14)
URL="postgresql://fixture:fake@ep-example.us-east-2.aws.neon.tech/db?sslmode=require"

class Cursor:
    def __init__(self,rows):self.rows=rows
    def fetchone(self):return self.rows[0]
    def fetchall(self):return self.rows

class Conn:
    def __init__(self,*,manifest=None,stocks=None,indexes=None,identity=None):
        self.manifest=[(D,False)] if manifest is None else manifest
        self.stocks=[(D,3,150)] if stocks is None else stocks
        self.indexes=[(D,2,50)] if indexes is None else indexes
        self.identity=identity or ("nova_research","nova_volume_collector","nova_volume_collector")
        self.sql=[]
    def execute(self,sql,args=None):
        self.sql.append(sql)
        if sql.startswith("SET "):return Cursor([])
        if sql.startswith("SELECT current_database"):return Cursor([self.identity])
        if "snapshot" in sql:return Cursor(self.manifest)
        if "market_index" in sql:return Cursor(self.indexes)
        if "stock" in sql:return Cursor(self.stocks)
        raise AssertionError("unexpected SQL")
    def __enter__(self):return self
    def __exit__(self,*args):pass

def ok(conn,day):
    assert day==D.isoformat()
    return {"stock_rows":3,"index_rows":2,"payload_sha256":"never emitted"}

def test_reuses_verifier_and_returns_counts_only():
    c=Conn()
    r=inspect(c,verifier=ok)
    assert r["state"]=="STORED_PAYLOAD_DIGESTS_OK" and r["days_checked"]==1
    assert r["stock_rows"]==3 and r["index_rows"]==2 and r["payload_bytes"]==200
    assert c.sql[0]=="SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
    assert "never emitted" not in str(r) and not r["inventory_certified"]
    assert not r["db_write"] and not r["orders_enabled"]

def test_empty_and_wrong_identity_fail_closed():
    assert inspect(Conn(manifest=[]),verifier=ok)["state"]=="NO_COMPLETED_SNAPSHOTS"
    with pytest.raises(ValueError,match="IDENTITY"):
        inspect(Conn(identity=("wrong","nova_volume_collector","nova_volume_collector")),verifier=ok)

def test_incomplete_or_oversize_rows_not_read():
    def forbidden(*a):pytest.fail("unexpected payload read")
    for c in (Conn(stocks=[]),Conn(stocks=[(D,5001,1)]),Conn(indexes=[(D,3,10)])):
        with pytest.raises(ValueError):
            inspect(c,verifier=forbidden)
    r=inspect(Conn(stocks=[(D,3,MAX_TOTAL_BYTES)]),verifier=forbidden)
    assert r["state"]=="PAYLOAD_LIMIT_EXCEEDED"

def test_certified_manifest_not_silently_relaxed():
    r=inspect(Conn(manifest=[(D,True)]),verifier=lambda *a:pytest.fail("unexpected payload read"))
    assert r["state"]=="UNSUPPORTED_CERTIFIED_MANIFEST" and not r["inventory_certified"]

def test_mismatched_count_blocks():
    with pytest.raises(ValueError,match="READBACK_COUNT"):
        inspect(Conn(),verifier=lambda *a:{"stock_rows":4,"index_rows":2})

def test_connection_and_raw_error_are_sanitized():
    assert run("bad",connect=lambda *a,**kw:pytest.fail("unexpected connection"))["state"]=="CONNECTION_UNVERIFIED"
    def fail(*a,**kw):raise RuntimeError(URL)
    q=run(URL,connect=fail)
    assert q["state"]=="AUDIT_BLOCKED" and "fixture" not in str(q)
