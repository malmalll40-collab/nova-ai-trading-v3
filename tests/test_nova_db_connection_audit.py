import json
import pytest
from nova_db_connection_audit import audit,read_check,GROUPS

DIRECT="postgresql://fixture:fake@ep-example.us-east-2.aws.neon.tech/db?sslmode=require"
POOLED=DIRECT.replace("ep-example.","ep-example-pooler.")
def ok(dsn):return {"read_status":"READ_OK","sqlstate":None}

def test_classifies_all_render_keys_without_disclosure():
    q=audit("render",env={"DATABASE_URL":POOLED,"NOVA_VOLUME_RESEARCH_DSN":DIRECT},check=ok)
    a,b,c=q["rows"]
    assert a["endpoint_kind"]=="NEON_TRANSACTION_POOLER" and a["read_status"]=="READ_OK"
    assert b["endpoint_kind"]=="NEON_DIRECT_ENDPOINT_HINT" and b["direct_variant_available"]
    assert c["read_status"]=="NOT_CONFIGURED"
    assert not q["db_write"] and not q["execution_authorized"]
    assert all(s not in json.dumps(q) for s in ("fixture","fake","ep-example","postgresql://"))

def test_no_unknown_or_unencrypted_connection():
    def forbidden(_):pytest.fail("unexpected network")
    q=audit("render",env={"DATABASE_URL":DIRECT.replace("sslmode=require","sslmode=disable"),"NOVA_VOLUME_RESEARCH_DSN":DIRECT+"&hostaddr=127.0.0.1","NOVA_PAPER_CLOUD_DSN":"not-a-dsn"},check=forbidden)
    assert all(r["read_status"]=="UNVERIFIED_ENDPOINT_OR_TLS" for r in q["rows"])

def test_actual_configured_address_not_replaced():
    seen=[]
    audit("render",env={"DATABASE_URL":POOLED},check=lambda d:(seen.append(d) or ok(d)))
    assert seen==[POOLED]

def test_error_details_never_exported():
    class Error(Exception):sqlstate="28P01"
    def fail(_):raise Error(DIRECT)
    q=audit("render",env={"DATABASE_URL":DIRECT},check=fail)
    assert q["rows"][0]["sqlstate"]=="28P01"
    assert "fixture" not in json.dumps(q)

def test_untrusted_result_fields_discarded():
    q=audit("render",env={"DATABASE_URL":DIRECT},check=lambda _:{"read_status":DIRECT,"sqlstate":DIRECT,"secret":DIRECT})
    assert q["rows"][0]["read_status"]=="READ_UNVERIFIED"
    assert "fixture" not in json.dumps(q)

def test_fixed_environment_scopes():
    for group in GROUPS:
        q=audit(group,env={"UNRELATED_SECRET":DIRECT},check=lambda _:pytest.fail("unexpected network"))
        assert [r["variable"] for r in q["rows"]]==GROUPS[group]
        assert all(not r["configured"] for r in q["rows"])
    with pytest.raises(ValueError,match="AUDIT_SCOPE"):audit("other")

def test_read_only_query_and_no_prepared_statements():
    events=[]
    class Conn:
        def __enter__(self):return self
        def __exit__(self,*a):events.append("close")
        def cursor(self):return self
        def execute(self,sql):events.append(sql)
        def fetchone(self):return (1,)
    def connect(dsn,**kw):
        assert dsn==POOLED and kw==dict(connect_timeout=5,prepare_threshold=None)
        return Conn()
    assert read_check(POOLED,connect=connect)["read_status"]=="READ_OK"
    assert events[:3]==["SET TRANSACTION READ ONLY","SET LOCAL statement_timeout = '3s'","SELECT 1"]

def test_connection_failure_sanitized():
    class Error(Exception):sqlstate="08006"
    def connect(*a,**kw):raise Error(DIRECT)
    assert read_check(DIRECT,connect=connect)=={"read_status":"READ_OR_CONNECT_FAILED","sqlstate":"08006"}
