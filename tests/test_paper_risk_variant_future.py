from datetime import datetime,time,timedelta
import pytest
from krx_publication import KST
import nova_paper_risk_variant_future as m

def fixture(n):
    # Synthetic calendar only; production caller must supply reviewed sessions.
    ds=[];day=m.f.ANCHOR
    while len(ds)<=5*n:
        if day.weekday()<5:ds.append(day)
        day+=timedelta(days=1)
    now=datetime.combine(ds[-1],time(8,45),tzinfo=KST)
    rounds=[]
    for i in range(n):
        a=dict(filled=3,unfilled=1,pnl_krw=10000,fees_krw=1000,
            round_return_pct=.1,daily_mark_mdd_pct=-1.)
        v=dict(filled=3,unfilled=1,excluded=0,pnl_krw=40000,fees_krw=1000,
            return_pct=.4,daily_mark_mdd_pct=-.8)
        rounds.append(dict(entry_day=ds[5*i].isoformat(),baseline=a,
            variants={name:dict(v) for name in m.risk.VARIANTS}))
    return m.risk.base("VARIANT_DISCOVERY_REVIEW_ONLY",settled_rounds=n,rounds=rounds),ds,now

def frozen():
    q,ds,now=fixture(12)
    return m.freeze(q,"half_slot",now,ds),q

def test_freeze_requires_discovery_gate_and_hash():
    f,q=frozen()
    assert f["discovery_rounds"]==12 and m.f.valid_hash(f["freeze_sha256"])
    small,ds,now=fixture(11)
    with pytest.raises(ValueError):m.freeze(small,"half_slot",now,ds)

def test_collecting_does_not_credit_freeze_day():
    f,q=frozen();latest,ds,now=fixture(14)
    z=m.review(f,q,latest,ds,now)
    assert z["future_rounds"]==1 and z["state"]=="VARIANT_FUTURE_COLLECTING"
    assert z["auto_apply"] is False and z["durable_freeze_verified"] is False

def test_complete_future_gate_and_monitoring():
    f,q=frozen();latest,ds,now=fixture(48)
    z=m.review(f,q,latest,ds,now)
    assert z["state"]=="VARIANT_FUTURE_REVIEW_READY"
    assert z["gate_metrics"]["rounds"]==30 and z["monitoring_rounds"]==5
    assert not z["orders_enabled"] and not z["independent_performance_verified"]

def test_no_mature_coverage_or_revised_discovery():
    f,q=frozen();latest,ds,now=fixture(14)
    latest["rounds"].pop(1);latest["settled_rounds"]-=1
    assert m.safe_review(f,q,latest,ds,now)["state"]=="VARIANT_FUTURE_BLOCKED"
    latest,ds,now=fixture(14)
    latest["rounds"][0]["variants"]["half_slot"]["fees_krw"]+=1
    assert m.safe_review(f,q,latest,ds,now)["state"]=="VARIANT_FUTURE_BLOCKED"

def test_bad_accounting_and_candidate_scope():
    f,q=frozen();latest,ds,now=fixture(14)
    latest["rounds"][-1]["variants"]["half_slot"]["return_pct"]=100
    assert m.safe_review(f,q,latest,ds,now)["state"]=="VARIANT_FUTURE_BLOCKED"
    latest,ds,now=fixture(14)
    latest["rounds"][-1]["variants"]["half_slot"]["excluded"]=1
    assert m.safe_review(f,q,latest,ds,now)["state"]=="VARIANT_FUTURE_BLOCKED"

def test_future_gate_failure():
    f,q=frozen();latest,ds,now=fixture(43)
    for r in latest["rounds"][13:]:
        r["variants"]["half_slot"].update(pnl_krw=-10000,return_pct=-.1)
    z=m.review(f,q,latest,ds,now)
    assert z["state"]=="VARIANT_FUTURE_GATE_FAILED" and z["fallback_required"]

def test_monitoring_breach_remains_latched():
    f,q=frozen();latest,ds,now=fixture(49)
    latest["rounds"][43]["variants"]["half_slot"]["daily_mark_mdd_pct"]=-6.
    z=m.review(f,q,latest,ds,now)
    assert z["state"]=="VARIANT_ROLLBACK_REVIEW" and z["fallback_required"]
    assert z["breaches"][0]["reason"]=="SEVERE_DRAWDOWN"
    assert z["auto_apply"] is False and z["production_mutation"] is False

def test_wrong_freeze_digest_refused():
    f,q=frozen();latest,ds,now=fixture(14)
    f["freeze_sha256"]="0"*64
    assert m.safe_review(f,q,latest,ds,now)["state"]=="VARIANT_FUTURE_BLOCKED"
