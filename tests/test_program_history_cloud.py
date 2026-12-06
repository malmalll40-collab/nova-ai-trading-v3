from datetime import date,datetime
from contextlib import nullcontext
import pytest
import nova_program_history_cloud as m

DAYS=tuple(f"202611{i:02}" for i in range(1,21))
ENV={"NOVA_PROGRAM_CLOUD_ENABLED":"1","NOVA_PROGRAM_PRIVATE_SUMMARY_GRANT":"1","NOVA_PROGRAM_EGRESS_AUTHORIZED":"1","KIWOOM_APP_KEY":"fake-app-key","KIWOOM_APP_SECRET":"fake-secret-key","DATABASE_URL":"fake-dsn"}
def payload():
    return {"stk_daly_prm_trde_trnsn":[dict(dt=d,stex_tp="KRX",prm_buy_qty="100",prm_sell_qty="120",prm_netprps_qty="--20",prm_buy_amt="200",prm_sell_amt="100",prm_netprps_amt="+100") for d in DAYS]}
def test_summary():
    assert m.summarize(payload(),DAYS)==(0,20,20)
def test_scope_and_arithmetic():
    a=payload();a["stk_daly_prm_trde_trnsn"][0]["stex_tp"]="NXT"
    with pytest.raises(ValueError,match="SESSION_OR_SCOPE"):m.summarize(a,DAYS)
    a=payload();a["stk_daly_prm_trde_trnsn"][0]["prm_netprps_amt"]="101"
    with pytest.raises(ValueError,match="ACCOUNTING"):m.summarize(a,DAYS)
def test_plan():
    existing={(m.SYMBOLS[0],date.fromisoformat(DAYS[-1]))}
    assert m.plan(existing,[DAYS],2)==[(m.SYMBOLS[1],DAYS),(m.SYMBOLS[2],DAYS)]
    with pytest.raises(ValueError,match="CALL_CAP"):m.plan(existing,[DAYS],34)
def test_disabled():
    with pytest.raises(ValueError,match="DISABLED"):m.guard({})
    with pytest.raises(ValueError,match="CONFIG_MISSING"):m.guard({k:v for k,v in ENV.items() if k!="KIWOOM_APP_SECRET"})
class Result:
    def __init__(self,rows):self.rows=rows
    def fetchone(self):return self.rows[0]
    def fetchall(self):return self.rows
class Conn:
    def __init__(self,rows=(),lock=True):self.rows=rows;self.lock=lock;self.inserts=[];self.unlocked=False
    def execute(self,sql,args=None):
        if "try_advisory" in sql:return Result([(self.lock,)])
        if "advisory_unlock" in sql:self.unlocked=True;return Result([(True,)])
        if sql.startswith("SELECT symbol"):return Result(self.rows)
        if sql.startswith("INSERT"):self.inserts.append(args);return Result([])
        raise AssertionError(sql)
    def transaction(self):return nullcontext()
def test_batch_checkpoint_and_stop(monkeypatch):
    monkeypatch.setattr(m,"windows",lambda:[DAYS])
    monkeypatch.setattr(m,"issue_token",lambda *a:"fake-token")
    calls=[]
    def post(*a):
        calls.append(a)
        if len(calls)==2:raise ValueError("PROVIDER_REJECTED")
        return b"raw",payload()
    monkeypatch.setattr(m,"post",post)
    c=Conn([(m.SYMBOLS[0],date.fromisoformat(DAYS[-1]),date.fromisoformat(DAYS[0]),1)])
    with pytest.raises(ValueError,match="PROVIDER_REJECTED"):m.batch(c,None,ENV,limit=3,sleep=lambda x:None,clock=lambda:datetime(2026,12,7,6,tzinfo=m.KST))
    assert len(c.inserts)==1 and c.inserts[0][0]==m.SYMBOLS[1] and len(calls)==2 and c.unlocked
def test_busy_and_conflict(monkeypatch):
    monkeypatch.setattr(m,"windows",lambda:[DAYS])
    c=Conn(lock=False)
    with pytest.raises(ValueError,match="BUSY"):m.batch(c,None,ENV)
    c=Conn([(m.SYMBOLS[0],date.fromisoformat(DAYS[-1]),date.fromisoformat(DAYS[0]),2)])
    with pytest.raises(ValueError,match="RECEIPT_CONFLICT"):m.batch(c,None,ENV)
    assert c.unlocked
def test_no_token_when_complete(monkeypatch):
    monkeypatch.setattr(m,"windows",lambda:[DAYS])
    monkeypatch.setattr(m,"issue_token",lambda *a:pytest.fail("token not needed"))
    c=Conn([(s,date.fromisoformat(DAYS[-1]),date.fromisoformat(DAYS[0]),1) for s in m.SYMBOLS])
    assert m.batch(c,None,ENV)["new_windows"]==0 and c.unlocked
