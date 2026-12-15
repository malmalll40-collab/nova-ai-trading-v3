from datetime import date
import pytest
from nova_sre_evidence_readback import GROUPS,inspect,audit

D=date(2026,12,16)
SPEC=GROUPS["research"][0]
URL="postgresql://fixture:fake@ep-example.us-east-2.aws.neon.tech/db?sslmode=require"

class Cursor:
    def __init__(self,row):self.row=row
    def fetchone(self):return self.row

class Conn:
    def __init__(self,row=(2,D,1,0,0),role="nova_atr_writer"):
        self.row=row
        self.role=role
        self.sql=[]
    def execute(self,sql,args=None):
        self.sql.append(sql)
        if sql.startswith("SET "):return Cursor(None)
        if sql.startswith("SELECT current_database"):return Cursor(("nova_research",self.role,self.role))
        if sql.startswith("SELECT (clock_timestamp"):return Cursor((D,))
        if sql.startswith("SELECT count(*)"):return Cursor(self.row)
        raise AssertionError("unexpected SQL")
    def __enter__(self):return self
    def __exit__(self,*args):pass

def test_actual_row_not_due_or_independence_proof():
    c=Conn()
    q=inspect(c,SPEC)
    assert q["state"]=="TODAY_ROW_PRESENT" and q["today_rows"]==1
    assert q["recent_rows"]==2 and not q["due_day_verified"] and not q["content_digest_verified"]
    assert "READ ONLY" in c.sql[0] and "packed" not in c.sql[-1]

def test_empty_row_not_failed_schedule():
    q=inspect(Conn(row=(0,None,0,0,0)),SPEC)
    assert q["state"]=="NO_TODAY_ROW" and q["latest_day"] is None

def test_late_or_future_metadata_detected():
    for row in ((2,D,1,0,1),(2,date(2026,12,17),1,1,0)):
        assert inspect(Conn(row=row),SPEC)["state"]=="METADATA_ANOMALY"

def test_nonpreopen_lane_has_no_false_timing_requirement():
    s=GROUPS["research"][3]
    q=inspect(Conn(row=(1,D,1,0,None),role=s[2]),s)
    assert q["state"]=="TODAY_ROW_PRESENT" and q["preopen_timestamp_violations"] is None

def test_wrong_role_and_untrusted_scope_rejected():
    with pytest.raises(ValueError,match="IDENTITY"):inspect(Conn(role="other"),SPEC)
    with pytest.raises(ValueError,match="SCOPE"):inspect(Conn(),("x","x","x","evil","x",False))

def test_sanitized_failure_and_no_new_authority():
    def fail(*args,**kwargs):raise RuntimeError(URL)
    r=audit("research",env={"NOVA_ATR_WRITER_DSN":URL},connect=fail)
    assert r["state"]=="METADATA_REVIEW_REQUIRED"
    assert r["lanes"][0]["state"]=="READBACK_BLOCKED"
    assert "fixture" not in str(r) and not r["db_write"] and not r["recovery_authorized"]
