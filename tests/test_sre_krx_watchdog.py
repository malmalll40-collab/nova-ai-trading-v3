from datetime import date, datetime
from pathlib import Path
from nova_sre_krx_watchdog import decision, claim, run
from krx_publication import KST

DAY = date(2026,12,11)
SESSIONS = [date(2026,12,10), DAY]
NOW = datetime(2026,12,11,8,31,tzinfo=KST)
def test_decision_holds():
    assert decision(NOW, SESSIONS, 2770, [], []) == "ARCHIVE_EXISTS_VERIFY_STAGE"
    assert decision(NOW, SESSIONS, 0, ["failed"], []) == "EXISTING_DURABLE_SLOT_HOLD"
    assert decision(NOW, SESSIONS, 0, [], [{"event":"schedule","status":"queued"}]) == "ACTIVE_RUN_HOLD"
    assert decision(NOW, SESSIONS, 0, [], [{"event":"workflow_dispatch","status":"completed"}]) == "EXISTING_RUN_HOLD"
    assert decision(NOW, SESSIONS, 0, [], [{}]) == "EVIDENCE_UNVERIFIED"
    assert decision(NOW.replace(minute=40), SESSIONS, 0, [], []) == "OUTSIDE_RECOVERY_WINDOW"
    assert decision(NOW, SESSIONS, 0, [], []) == "ELIGIBLE_DISPATCH_ONLY"

def test_durable_claim(tmp_path):
    path = str(tmp_path/"claim.db")
    assert claim(path, DAY.isoformat())
    assert not claim(path, DAY.isoformat())

def test_dispatch_disabled_and_repeat(tmp_path):
    calls = []
    env = {"NOVA_KRX_WATCHDOG_ACTIONS_TOKEN":"fake", "NOVA_KRX_WATCHDOG_READ_DSN":"fake",
           "NOVA_KRX_WATCHDOG_CLAIM_PATH":str(tmp_path/"claim.db")}
    kw = dict(env=env,clock=lambda:NOW,session_reader=lambda a,b:SESSIONS,
              observer=lambda *a:"ELIGIBLE_DISPATCH_ONLY",
              sender=lambda *a:calls.append(a) or True)
    assert run(dispatch=True, **kw)["state"] == "DRY_RUN_ELIGIBLE"
    assert calls == []
    env["NOVA_KRX_WATCHDOG_ENABLED"] = "1"
    assert run(dispatch=True, **kw)["state"] == "DISPATCH_ACCEPTED"
    assert run(dispatch=True, **kw)["state"] == "LOCAL_CLAIM_EXISTS"
    assert len(calls) == 1

def test_ambiguous_dispatch_never_retries(tmp_path):
    env = {"NOVA_KRX_WATCHDOG_ACTIONS_TOKEN":"fake", "NOVA_KRX_WATCHDOG_READ_DSN":"fake",
           "NOVA_KRX_WATCHDOG_ENABLED":"1","NOVA_KRX_WATCHDOG_CLAIM_PATH":str(tmp_path/"claim.db")}
    def error(*a):
        raise TimeoutError
    kw = dict(dispatch=True,env=env,clock=lambda:NOW,session_reader=lambda a,b:SESSIONS,
              observer=lambda *a:"ELIGIBLE_DISPATCH_ONLY",sender=error)
    assert run(**kw)["state"] == "DISPATCH_UNCONFIRMED"
    assert run(**kw)["state"] == "LOCAL_CLAIM_EXISTS"

def test_race_holds(tmp_path):
    env = {"NOVA_KRX_WATCHDOG_ACTIONS_TOKEN":"fake", "NOVA_KRX_WATCHDOG_READ_DSN":"fake",
           "NOVA_KRX_WATCHDOG_ENABLED":"1","NOVA_KRX_WATCHDOG_CLAIM_PATH":str(tmp_path/"claim.db")}
    states = iter(["ELIGIBLE_DISPATCH_ONLY","ACTIVE_RUN_HOLD"])
    calls = []
    q = run(dispatch=True,env=env,clock=lambda:NOW,session_reader=lambda a,b:SESSIONS,
            observer=lambda *a:next(states),sender=lambda *a:calls.append(a))
    assert q["state"] == "CLAIMED_ACTIVE_RUN_HOLD"
    assert calls == []
