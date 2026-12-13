from datetime import date,timedelta
import copy
import pytest
import nova_unified_multiday_review as m
from nova_unified_signal_forward import POLICY,digest

DAYS=[(date(2026,12,14)+timedelta(days=i)).strftime("%Y%m%d") for i in range(40)]
EXPECTED=DAYS[:30]

def arm(k=0,u=0,clean=0,adverse=0,mean=None):
    n=k+u
    return dict(signals=n,known=k,unknown=u,clean=clean,adverse5=adverse,
                stress_mean=mean,conservative=((mean or 0)*k-100*u)/n if n else None)

def daily(i):
    out={k:arm() for k in m.ARMS}
    out["core_pps_up_baseline"]=arm(8,0,2,2,-1.)
    out["core_pps_up_candidate"]=arm(4,0,2,1,1.)
    return dict(state="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY",receipt_verified=True,
        policy_sha256=digest(POLICY),decision_day=DAYS[i],entry_day=DAYS[i+1],exit_day=DAYS[i+5],
        run_id=100+i,capture_artifact_id=200+i,capture_artifact_sha256="a"*64,
        results=out,independent_performance_verified=False,**m.cloud.SAFETY)

def test_supported_candidate_review_only():
    r=m.aggregate([daily(i) for i in range(30)],DAYS,EXPECTED)
    assert r["results"]["core_pps_up"]["state"]=="REVIEW_READY_NOT_PROMOTION"
    assert r["results"]["core_pps_up"]["candidate"]["known"]==120
    assert r["results"]["relative_turn_down"]["state"]=="HOLD"
    assert r["adoption"]=="HOLD" and r["signal_authorized"] is False

def test_missing_and_calendar_extension_block():
    r=m.aggregate([daily(i) for i in range(29)],DAYS,EXPECTED)
    assert r["missing"]==[DAYS[29]]
    assert "MISSING_MATURE_DAYS" in r["results"]["core_pps_up"]["reasons"]
    r=m.aggregate([daily(i) for i in range(30)],DAYS,EXPECTED,calendar_extension_required=True)
    assert "CALENDAR_EXTENSION_REQUIRED" in r["results"]["core_pps_up"]["reasons"]

def test_duplicate_conflict_and_source_identity():
    q=daily(0)
    assert m.aggregate([q,q],DAYS,EXPECTED)["verified"]==[DAYS[0]]
    x=copy.deepcopy(q);x["run_id"]=999
    with pytest.raises(ValueError,match="CONFLICTING_DAY"):m.aggregate([q,x],DAYS,EXPECTED)
    x=daily(1);x["capture_artifact_id"]=q["capture_artifact_id"]
    with pytest.raises(ValueError,match="DUPLICATE_SOURCE"):m.aggregate([q,x],DAYS,EXPECTED)

def test_unknown_penalty_and_denominator():
    q=daily(0);q["results"]["core_pps_up_baseline"]=arm(8,1,2,2,-1.)
    q["results"]["core_pps_up_candidate"]=arm(4,1,2,1,1.)
    r=m.aggregate([q],DAYS,EXPECTED)
    assert r["results"]["core_pps_up"]["candidate"]["conservative"]==-19.2
    q["results"]["core_pps_up_candidate"]["conservative"]=1.
    with pytest.raises(ValueError,match="PENALTY"):m.aggregate([q],DAYS,EXPECTED)

def test_empty_and_wrong_horizon():
    r=m.aggregate([],DAYS,[])
    assert all(x["state"]=="HOLD" for x in r["results"].values())
    q=daily(0);q["exit_day"]=DAYS[4]
    with pytest.raises(ValueError,match="HORIZON"):m.aggregate([q],DAYS,EXPECTED)
