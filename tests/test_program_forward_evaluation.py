import hashlib,json
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from nova_program_forward_evaluation import evaluate
KST=ZoneInfo("Asia/Seoul")
DAYS=["2026-12-07","2026-12-08","2026-12-09","2026-12-10","2026-12-11"]
NOW=datetime(2026,12,12,9,tzinfo=KST)
def fixture():
    universe=[f"{i:06}.KS" for i in range(10)]
    p=dict(planned_sessions=DAYS,universe=universe,selected=universe[:7],
           source_report_sha256="a"*64,rule="synthetic",research_only=True,
           live_promotion_authorized=False,orders_enabled=False,
           frozen_at="2026-12-07T05:00:00+09:00",round_trip_cost_fraction="0.003",
           observed=[dict(symbol=s,observed_at="2026-12-07T04:00:00+09:00") for s in universe])
    raw=json.dumps(p).encode()
    r=dict(plan_sha256=hashlib.sha256(raw).hexdigest(),report_sha256="a"*64,
           universe=universe,selected=universe[:7],rule="synthetic",
           recorded_at="2026-12-07T05:05:00+09:00",first_entry_at="2026-12-07T09:00:00+09:00",round_trip_cost="0.003")
    rows=[dict(symbol=s,date=d,open=100,close=110 if s in universe[:7] else 100,low=95,high=112,
               available_at=d+"T18:00:00+09:00") for s in universe for d in DAYS]
    return raw,r,rows
def test_evaluation_and_no_promotion():
    p,r,rows=fixture()
    result=evaluate(p,r,rows,reviewed_sessions=DAYS,now=NOW)
    assert result["groups"]["selected"]["day5_net_mean_pct"]==9.7
    assert result["groups"]["remainder"]["day5_net_mean_pct"]==-0.3
    assert result["selected_minus_remainder_day5_pp"]==10
    assert not result["live_promotion_authorized"]
    assert not result["baseline_nova_comparison_available"]
def test_digest():
    p,r,rows=fixture()
    with pytest.raises(ValueError,match="PLAN_DIGEST"):
        evaluate(p+b" ",r,rows,reviewed_sessions=DAYS,now=NOW)
def test_late_receipt():
    p,r,rows=fixture();r["recorded_at"]="2026-12-07T09:00:00+09:00"
    with pytest.raises(ValueError,match="PRE_ENTRY_RECEIPT"):
        evaluate(p,r,rows,reviewed_sessions=DAYS,now=NOW)
def test_early_outcomes():
    p,r,rows=fixture()
    with pytest.raises(ValueError,match="OUTCOME_NOT_AVAILABLE"):
        evaluate(p,r,rows,reviewed_sessions=DAYS,now=NOW.replace(day=10))
def test_incomplete_panel():
    p,r,rows=fixture()
    with pytest.raises(ValueError,match="INCOMPLETE_PANEL"):
        evaluate(p,r,rows[:-1],reviewed_sessions=DAYS,now=NOW)
def test_calendar_and_availability():
    p,r,rows=fixture()
    with pytest.raises(ValueError,match="CALENDAR"):
        evaluate(p,r,rows,reviewed_sessions=DAYS[:-1],now=NOW)
    rows[0]["available_at"]="2026-12-07T09:00:00+09:00"
    with pytest.raises(ValueError,match="PANEL_AVAILABILITY"):
        evaluate(p,r,rows,reviewed_sessions=DAYS,now=NOW)
