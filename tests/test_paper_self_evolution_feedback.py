from datetime import date,timedelta
import copy
import pytest
import nova_paper_self_evolution_feedback as m
import nova_paper_depth_outcomes as a

def sample(n=12,*,loss=False,missing=False):
    z=a.base("DEPTH_OUTCOMES_RESEARCH_ONLY")
    z.update(parent_batches=n+int(missing),entry_records=n,settled_rounds=n,
             pending_rounds=0,blocked_rounds=0,missing_entry_rounds=int(missing))
    for i in range(n):
        arms={}
        for j,arm in enumerate(m.ARMS):
            pnl=(-20000 if loss else 10000) if j==0 else 30000
            dd=-6. if loss and j==0 else -1.
            arms[arm]=dict(filled=3,unfilled=1,wins=0 if pnl<0 else 2,
                           pnl_krw=pnl,fees_krw=3000,daily_mark_mdd_pct=dd,
                           round_return_pct=100*pnl/a.CAPITAL)
        z["rounds"].append(dict(entry_day=(date(2026,12,11)+timedelta(days=7*i)).isoformat(),
                                 state="SETTLED_RESEARCH_ONLY",arms=arms))
    for arm in m.ARMS:
        q=[r["arms"][arm] for r in z["rounds"]]
        s=z["arms"][arm]
        for k in ("filled","unfilled","wins","pnl_krw","fees_krw"):s[k]=sum(x[k] for x in q)
        s["settled_rounds"]=n
        s["worst_round_daily_mdd_pct"]=min((x["daily_mark_mdd_pct"] for x in q),default=None)
    if missing:
        z["state"]="INCOMPLETE_DEPTH_RESEARCH"
        z["rounds"].append(dict(entry_day=(date(2026,12,11)+timedelta(days=7*n)).isoformat(),state="MISSING_ENTRY_RECORD"))
    return z

def test_feedback_empty_and_sparse():
    for n in (0,5):
        q=m.evaluate(sample(n))
        assert q["state"]=="COLLECTING" and q["proposals"]==[] and q["adoption"]=="HOLD"
        assert q["orders_enabled"] is False and q["auto_apply"] is False

def test_feedback_paired_proposals_frozen_and_no_promotion():
    x=sample()
    q=m.evaluate(x)
    assert q["state"]=="DISCOVERY_REVIEW_ONLY" and len(q["proposals"])==2
    assert all(p["kind"]=="COMPARE_EXISTING_CHALLENGER" for p in q["proposals"])
    for p in q["proposals"]:
        assert p["proposal_sha256"]==m.digest({k:v for k,v in p.items() if k!="proposal_sha256"})
        assert p["future_validation_required"] is True and p["adoption"]=="HOLD"
    assert q["paired_comparison"][m.ARMS[1]]["mean_difference_pp"]==pytest.approx(.2)
    assert m.evaluate(x)==q and q["production_mutation"] is False

def test_feedback_risk_proposal_and_fee_diagnostic():
    q=m.evaluate(sample(loss=True))
    assert any(p["kind"]=="TEST_RISK_REDUCTION" for p in q["proposals"])
    assert q["diagnostics"][m.BASELINE]["negative_rounds"]==12
    assert q["diagnostics"][m.BASELINE]["fee_drag_per_round_pct"]==pytest.approx(.03)
    assert q["diagnostics"][m.BASELINE]["cause_verified"] is False

def test_feedback_missing_record_blocks_even_positive():
    q=m.evaluate(sample(missing=True))
    assert q["state"]=="DATA_QUALITY_HOLD" and q["proposals"]==[]

def test_feedback_rejects_tampered_or_duplicate_data():
    for edit in ("aggregate","duplicate","scope","return"):
        x=sample()
        if edit=="aggregate":x["arms"][m.BASELINE]["pnl_krw"]+=1
        if edit=="duplicate":x["rounds"][1]["entry_day"]=x["rounds"][0]["entry_day"]
        if edit=="scope":x["orders_enabled"]=True
        if edit=="return":x["rounds"][0]["arms"][m.BASELINE]["round_return_pct"]=999.
        assert m.safe_evaluate(x)["state"]=="FEEDBACK_BLOCKED"
