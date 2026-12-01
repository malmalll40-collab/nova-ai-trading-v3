"""Frozen-proposal readiness audit. Descriptive checks only; never authorizes activation."""
from research_energy_pro.cloud_runner import EXPECTED
from research_energy_pro.selector import PROTOCOL

def check(name, value, requirement, passed):
    return dict(name=name,value=value,requirement=requirement,
                status="NOT_EVALUABLE" if passed is None else "MET" if passed else "NOT_MET")

def at_least(v, x):
    return None if v is None else v>=x

def at_most(v, x):
    return None if v is None else v<=x

def positive(v):
    return None if v is None else v>0

def audit(report):
    if report.get("prospective_receipt") is not False or report.get("orders_enabled") is not False:
        raise ValueError("only exploratory evidence allowed")
    if report.get("formal_validation_ready") is not False:
        raise ValueError("unexpected formal status")
    m=report["strategies"]["5d_60bps"]
    p,e=m["pro"],m["energy"]
    paired=report["paired"]["5d_60bps"]
    cost=report["paired"]["5d_30bps"]
    risk=None if p["adverse_pct"] is None or e["adverse_pct"] is None else p["adverse_pct"]-e["adverse_pct"]
    rows=[
      check("pro_mature_signals",p["mature"],">=30",p["mature"]>=30),
      check("pro_mature_signal_days",paired["pro_signal_days"],">=20",paired["pro_signal_days"]>=20),
      check("energy_mature_signals",e["mature"],">=60",e["mature"]>=60),
      check("pro_unknown_pct",p["unknown_pct"],"<=5",at_most(p["unknown_pct"],5)),
      check("energy_unknown_pct",e["unknown_pct"],"<=5",at_most(e["unknown_pct"],5)),
      check("precision_gain_pp",paired["precision_gain_pp"],">=10",at_least(paired["precision_gain_pp"],10)),
      check("conservative_adverse_delta_pp",risk,"<=0",at_most(risk,0)),
      check("pro_stress_unknown_zero_pct",p["stress_mean_unknown_zero_pct"],">0",positive(p["stress_mean_unknown_zero_pct"])),
      check("pro_stress_unknown_minus100_pct",p["stress_mean_unknown_minus100_pct"],">0",positive(p["stress_mean_unknown_minus100_pct"])),
      check("30bps_precision_gain_pp",cost["precision_gain_pp"],">=0",at_least(cost["precision_gain_pp"],0)),
      check("paired_lower95_gain_pp",paired["exploratory_lower95_gain_pp"],">0",positive(paired["exploratory_lower95_gain_pp"]))]
    # Separate real provenance obligations from descriptive numerical comparisons.
    # None of the current unanchored drafts counts as a formal prospective receipt.
    blockers=[
      "NO_EXTERNAL_PRE_SESSION_TIMESTAMP_PROOF",
      "NO_ACTIVATED_FORMAL_PROSPECTIVE_PROTOCOL",
      "OFFICIAL_CALENDAR_INDEPENDENTLY_UNVERIFIED",
      "INDEPENDENT_STOCK_INVENTORY_UNVERIFIED",
      "SOURCE_AUTHORIZATION_AND_PUBLICATION_CONTINUITY_NOT_ESTABLISHED",
      "FORMAL_250_SESSION_COHORT_AND_20_SESSION_FOLLOWUP_NOT_ESTABLISHED",
      "FORMAL_OUTCOME_EVIDENCE_NOT_ESTABLISHED"]
    return dict(protocol=PROTOCOL,status="HOLD",formal_validation_ready=False,
        orders_enabled=False,automatic_adoption=False,
        configured_research_sessions=len(EXPECTED[1:]),
        formal_required_consecutive_sessions=250,formal_required_outcome_followup_sessions=20,
        formal_receipts_counted=0,unanchored_recorded_sessions=report["recorded_sessions"],
        missing_research_sessions=report["missing_draft_sessions"],formal_blockers=blockers,
        numerical_diagnostics=rows,
        numerical_diagnostics_all_met=all(r["status"]=="MET" for r in rows),
        note="Numerical diagnostics are exploratory, not acceptance tests for a formal cohort. Current calendar cannot meet 250 consecutive sessions; no calendar extension or activation. Later checks may require independent protocol interpretation.")

def self_test():
    from research_energy_pro.comparison import compare
    day=EXPECTED[1]
    r=compare(dict(status="NO_DRAFTS",draft_count=0,prospective_receipt=False,orders_enabled=False),[day],day)
    a=audit(r)
    assert a["formal_receipts_counted"]==0 and a["status"]=="HOLD"
    assert a["configured_research_sessions"]<250 and a["formal_blockers"]
    assert not a["numerical_diagnostics_all_met"]
    assert next(x for x in a["numerical_diagnostics"] if x["name"]=="precision_gain_pp")["status"]=="NOT_EVALUABLE"
    p=dict(mature=40,unknown_pct=0,adverse_pct=5,stress_mean_unknown_zero_pct=4,stress_mean_unknown_minus100_pct=4)
    e=dict(p,mature=80,adverse_pct=10)
    r["strategies"]["5d_60bps"].update(pro=p,energy=e)
    r["paired"]["5d_60bps"].update(pro_signal_days=22,precision_gain_pp=12,exploratory_lower95_gain_pp=1)
    r["paired"]["5d_30bps"]["precision_gain_pp"]=1
    b=audit(r)
    assert b["numerical_diagnostics_all_met"] and not b["formal_validation_ready"]
    assert b["status"]=="HOLD" and not b["automatic_adoption"] and not b["orders_enabled"]
    try:audit(dict(r,prospective_receipt=True))
    except ValueError:pass
    else:raise AssertionError("formal evidence accepted by exploratory audit")
    print("READINESS_SYNTHETIC_OK; no promotion or prospective evidence")

if __name__=="__main__":self_test()
