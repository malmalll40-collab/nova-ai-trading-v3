from datetime import datetime
from zoneinfo import ZoneInfo
import nova_sre_live_preflight as p
from nova_sre_incident_memory import SAFETY
from nova_sre_supervisor import DIGEST
NOW=datetime(2026,12,11,6,30,tzinfo=ZoneInfo("Asia/Seoul"))
def test_missing_credentials_never_connect(monkeypatch):
    def forbidden(*args):raise AssertionError("connection")
    for name in ("stage_review","memory_review","scoped_broker","night_review"):
        monkeypatch.setattr(p,name,forbidden)
    q=p.run({},NOW)
    assert q["connection_checks"]["memory"]=="MISSING_CREDENTIAL" and q["state"]=="PARTIAL_REVIEW_BLOCKED" and not q["live_complete"]
def test_stage_only_readback_stays_partial(monkeypatch):
    monkeypatch.setattr(p,"stage_review",lambda _:dict(SAFETY,state="REVIEWED_HISTORICAL_REPAIR_READBACK_OK",stock_rows=2770,index_rows=2,digest=DIGEST,claim_preserved=True,prospective_receipt=False))
    q=p.run({"NOVA_VOLUME_RESEARCH_DSN":"fixture"},NOW)
    assert q["stage"]=="REVIEWED_HISTORICAL_REPAIR_READBACK_OK" and q["connection_checks"]["stage"]=="RETURNED"
    assert q["memory"]=="MEMORY_UNAVAILABLE" and not q["automatic_memory_enabled"] and not q["recovery_authorized"]
def test_auth_failure_closed_without_leaking_secret():
    class E(Exception):sqlstate="28P01"
    def fail(_):raise E("secret-fixture")
    value,state=p.probe(fail,"secret-fixture")
    assert value is None and state=="AUTHENTICATION"
def test_optional_night_failure_not_ignored(monkeypatch):
    def fail(*_):raise ConnectionError("hidden")
    monkeypatch.setattr(p,"night_review",fail)
    q=p.run({"NOVA_SRE_ACTIONS_READ_TOKEN":"fixture"},NOW)
    assert q["night"]=={"atr":"REVIEW_BLOCKED","evolution":"REVIEW_BLOCKED"} and not q["live_complete"]
