from datetime import date,datetime,timedelta
import copy
import pytest
import nova_paper_challenger_validation as v
import nova_paper_self_evolution_feedback as f
import nova_paper_depth_outcomes as a

def report(n,*,bad=False):
    q=a.base("DEPTH_OUTCOMES_RESEARCH_ONLY")
    q.update(parent_batches=n,entry_records=n,settled_rounds=n,pending_rounds=0,
             blocked_rounds=0,missing_entry_rounds=0)
    for i in range(n):
        arms={}
        for j,k in enumerate(f.ARMS):
            pnl=10000 if j==0 else -10000 if bad and i>=12 else 40000
            arms[k]=dict(filled=3,unfilled=0,wins=2 if pnl>0 else 1,pnl_krw=pnl,
                fees_krw=2000,daily_mark_mdd_pct=-1.,round_return_pct=100*pnl/a.CAPITAL)
        q["rounds"].append(dict(entry_day=(date(2026,12,11)+timedelta(days=7*i)).isoformat(),
            state="SETTLED_RESEARCH_ONLY",arms=arms))
    for k in f.ARMS:
        x=[r["arms"][k] for r in q["rounds"]]
        for name in ("filled","unfilled","wins","pnl_krw","fees_krw"):
            q["arms"][k][name]=sum(y[name] for y in x)
        q["arms"][k].update(settled_rounds=n,worst_round_daily_mdd_pct=-1. if n else None)
    return q

T=datetime.fromisoformat("2027-03-05T21:25:00+09:00")
NOW=datetime.fromisoformat("2028-01-01T21:25:00+09:00")

def frozen():
    d=report(12)
    p=f.evaluate(d)["proposals"][0]
    return d,v.freeze(d,p["proposal_sha256"],T)

def test_validation_only_after_freeze_date():
    d,z=frozen()
    # A round on March 5 is excluded, as are all discovery rounds.
    out=v.review(z,d,report(43),NOW)
    assert out["future_rounds"]==30
    assert out["state"]=="DESCRIPTIVE_GATE_PASSED_REVIEW_REQUIRED"
    assert out["metrics"]["baseline_fills"]==90
    assert out["auto_apply"] is False and out["durable_freeze_verified"] is False
    assert out["independent_performance_verified"] is False and out["adoption"]=="HOLD"

def test_validation_waits_for_minimum_and_rejects_loss():
    d,z=frozen()
    assert v.review(z,d,report(20),NOW)["state"]=="COLLECTING_FUTURE_ROUNDS"
    assert v.review(z,d,report(43,bad=True),NOW)["state"]=="DESCRIPTIVE_GATE_FAILED"

def test_validation_rejects_modified_freeze_and_removed_history():
    d,z=frozen()
    bad=dict(z,challenger=f.ARMS[-1])
    assert v.safe_review(bad,d,report(43),NOW)["state"]=="VALIDATION_BLOCKED"
    assert v.safe_review(z,d,report(11),NOW)["state"]=="VALIDATION_BLOCKED"

def test_freeze_reject_future_discovery_or_unknown_proposal():
    d=report(12);p=f.evaluate(d)["proposals"][0]
    with pytest.raises(ValueError,match="FUTURE_DISCOVERY"):
        v.freeze(d,p["proposal_sha256"],datetime.fromisoformat("2026-12-11T21:25:00+09:00"))
    with pytest.raises(ValueError,match="PROPOSAL_IDENTITY"):
        v.freeze(d,"0"*64,T)

def test_validation_rejects_revised_settled_discovery():
    d,z=frozen()
    q=report(43);k=f.BASELINE
    q["rounds"][0]["arms"][k]["pnl_krw"]+=100
    q["rounds"][0]["arms"][k]["round_return_pct"]+=.001
    q["arms"][k]["pnl_krw"]+=100
    assert v.safe_review(z,d,q,NOW)["state"]=="VALIDATION_BLOCKED"
