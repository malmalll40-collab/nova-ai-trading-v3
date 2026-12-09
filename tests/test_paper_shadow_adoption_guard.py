from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
import nova_paper_shadow_adoption_guard as g
from test_paper_challenger_validation import frozen,report

def calendar(n):
    start=date(2026,12,11)
    stop=start+timedelta(days=7*n)
    ds=[start+timedelta(days=i) for i in range((stop-start).days+1)
        if (start+timedelta(days=i)).weekday()<5]
    return ds,datetime.combine(stop,datetime.min.time(),tzinfo=ZoneInfo("Asia/Seoul")).replace(hour=21)

def test_shadow_fixed_gate_and_post_gate_monitoring():
    d,z=frozen()
    for n,state in ((20,"SHADOW_COLLECTING"),(43,"SHADOW_MONITORING"),(48,"SHADOW_REVIEW_READY")):
        ds,now=calendar(n)
        q=g.review(z,d,report(n),ds,now)
        assert q["state"]==state,q
        assert q["adoption"]=="HOLD" and q["auto_apply"] is False
        assert q["production_policy_unchanged"] is True
        if n>=43:
            assert q["gate_metrics"]["rounds"]==30
            assert q["gate_last_entry_day"]==report(43)["rounds"][-1]["entry_day"]

def test_shadow_fixed_gate_failure():
    d,z=frozen();ds,now=calendar(48)
    q=g.review(z,d,report(48,bad=True),ds,now)
    assert q["state"]=="SHADOW_GATE_FAILED"
    assert q["fallback_required"] is True

def test_shadow_missing_mature_round_blocks():
    d,z=frozen();ds,now=calendar(44)
    q=g.review(z,d,report(43),ds,now)
    assert q["state"]=="SHADOW_MATURE_COVERAGE_HOLD"
    assert q["missing_mature_rounds"] and q["fallback_required"] is True

def test_shadow_severe_drawdown_latches_even_after_recovery():
    d,z=frozen();ds,now=calendar(49)
    x=report(49);arm=z["challenger"]
    x["rounds"][43]["arms"][arm]["daily_mark_mdd_pct"]=-5.1
    x["arms"][arm]["worst_round_daily_mdd_pct"]=-5.1
    q=g.review(z,d,x,ds,now)
    assert q["state"]=="SHADOW_ROLLBACK_RECOMMENDED"
    assert q["breaches"][0]["reason"]=="SEVERE_DRAWDOWN"
    assert q["gate_metrics"]["challenger_worst_daily_mark_mdd_pct"]==-1.

def test_shadow_off_cadence_or_immature_blocked():
    d,z=frozen();ds,now=calendar(42)
    q=g.safe_review(z,d,report(43),ds,now)
    assert q["state"]=="SHADOW_BLOCKED" and q["fallback_required"]
