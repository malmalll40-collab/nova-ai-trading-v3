from datetime import datetime,date
import pytest
import nova_sre_independent_night as n

NOW=datetime.fromisoformat("2026-12-11T22:40:00+09:00")
ENV={"NOVA_SRE_NIGHT_ACTIONS_TOKEN":"dummy","NOVA_SRE_NIGHT_CLAIM_DSN":"dummy","NOVA_SRE_NIGHT_DISPATCH_ENABLED":"1"}
def missing(*args):return "NO_RECEIPT_READ_ONLY_FALLBACK"
def kwargs(**kw):
    return dict(dict(env=ENV.copy(),clock=lambda:NOW,is_session=lambda d:True,observer=missing),**kw)
def test_dry_run_never_claims_or_dispatches():
    def fail(*args):raise AssertionError("unexpected action")
    q=n.run("atr",**kwargs(claimant=fail,sender=fail))
    assert q["state"]=="DRY_RUN_AUDIT_MISSING"
    assert q["claim_written"] is False and q["dispatch_requested"] is False
    env=ENV.copy();env["NOVA_SRE_NIGHT_DISPATCH_ENABLED"]="0"
    assert n.run("atr",dispatch=True,**kwargs(env=env,claimant=fail,sender=fail))["state"]=="DRY_RUN_AUDIT_MISSING"

def test_receipt_active_or_unknown_blocks_claim():
    def fail(*args):raise AssertionError("unexpected action")
    for state in ("AUDIT_RECEIPT_EXISTS","ACTIVE_RUN_HOLD","WORKFLOW_UNAVAILABLE"):
        assert n.run("evolution",dispatch=True,**kwargs(observer=lambda *a:state,claimant=fail,sender=fail))["state"]==state
    def bad(*a):raise ValueError("INCOMPLETE_API_PAGE")
    assert n.run("atr",dispatch=True,**kwargs(observer=bad,claimant=fail,sender=fail))["state"]=="READ_OR_CLAIM_UNCONFIRMED"

def test_durable_claim_and_exact_dispatch_scope():
    calls=[];claims=set()
    def claim(dsn,lane,now):
        k=(lane,now.date())
        if k in claims:return False
        claims.add(k);return True
    def send(*a):calls.append(a);return True
    kw=kwargs(claimant=claim,sender=send)
    assert n.run("atr",dispatch=True,**kw)["state"]=="DISPATCH_ACCEPTED_NOT_AUDIT"
    assert n.run("atr",dispatch=True,**kw)["state"]=="DURABLE_CLAIM_EXISTS"
    assert calls==[("dummy","/actions/workflows/nova-atr-guarded-research.yml/dispatches",{"ref":"main","inputs":{"mode":"outcomes","sre_day":"2026-12-11"}})]
    assert n.run("evolution",dispatch=True,**kw)["state"]=="DISPATCH_ACCEPTED_NOT_AUDIT"

def test_race_recheck_and_ambiguous_response():
    states=iter(["NO_RECEIPT_READ_ONLY_FALLBACK","ACTIVE_RUN_HOLD"])
    calls=[]
    q=n.run("atr",dispatch=True,**kwargs(observer=lambda *a:next(states),claimant=lambda *a:True,sender=lambda *a:calls.append(a)))
    assert q["state"]=="CLAIMED_ACTIVE_RUN_HOLD" and q["claim_written"] and not calls
    def timeout(*a):raise TimeoutError
    q=n.run("atr",dispatch=True,**kwargs(claimant=lambda *a:True,sender=timeout))
    assert q["state"]=="CLAIMED_RESULT_UNCONFIRMED" and q["claim_written"] is True
    assert q["automatic_retry"] is False and q["claim_release"] is False

def test_clock_and_receiver_deadline():
    for x in ("2026-12-11T22:34:59+09:00","2026-12-11T23:20:00+09:00"):
        assert n.run("atr",dispatch=True,**kwargs(clock=lambda:datetime.fromisoformat(x)))["state"]=="OUTSIDE_INDEPENDENT_WINDOW"
    assert n.run("atr",**kwargs(clock=lambda:NOW.replace(year=2027)))["state"]=="CALENDAR_EXTENSION_REQUIRED"
    assert n.run("atr",**kwargs(is_session=lambda d:False))["state"]=="NON_SESSION"
    session=lambda d:True
    assert n.dispatched_window("2026-12-11",NOW,"outcomes",session)
    assert not n.dispatched_window("2026-12-10",NOW,"outcomes",session)
    assert not n.dispatched_window("2026-12-11",NOW,"observe",session)
    assert not n.dispatched_window("2026-12-11",NOW.replace(hour=23,minute=45),"outcomes",session)
    assert not n.dispatched_window("2026-12-11",NOW,"outcomes",lambda d:False)

def test_existing_global_active_run_blocks(monkeypatch):
    monkeypatch.setattr(n,"github",lambda t,p:{"state":"active","path":".github/workflows/"+p.split("/")[-1]})
    monkeypatch.setattr(n,"api_get",lambda p,q,t:{"total_count":1})
    assert n.inspect("atr",NOW,"dummy",lambda d:True)=="ACTIVE_RUN_HOLD"
