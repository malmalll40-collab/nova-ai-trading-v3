"""Bounded paper league report using the existing verified audit snapshot.
No additional connections, writes, scheduler, provider calls or user account.
"""
from nova_evolution_forward_contract import POLICY as EVOLUTION_POLICY
from nova_paper_regime_attribution import empty as empty_attribution, summarize as regime_attribution
CAPITAL=10000000
METRICS=("cash","rounds","filled","wins","fees","no_fill","no_fill_rounded","no_budget","net_pct","win_pct","round_end_mdd_pct")
def base(state):
    return dict(state=state,virtual_only=True,orders_enabled=False,signal_authorized=False,ranking_authorized=False,
                independent_performance_verified=False,provider_calls=0,db_write=False,initial_capital=CAPITAL,
                drawdown_scope="ROUND_END_ONLY_NOT_DAILY_MDD",comparison_order=[],arms={})
def empty():
    r=base("NO_OBSERVATION_BATCHES");r["observed_batches"]=0
    r["arms"]={a:dict(cash=CAPITAL,rounds=0,filled=0,wins=0,fees=0,no_fill=0,no_fill_rounded=0,
                     no_budget=0,net_pct=None,win_pct=None,round_end_mdd_pct=None) for a in EVOLUTION_POLICY["arms"]}
    r["regime_attribution"]=empty_attribution()
    r["regime_basis"]="FROZEN_OBSERVATION_TIME_SELECTED_PNL_NOT_REGIME_RETURN"
    return r
def compact(result):
    if result["orders_enabled"] is not False or result["ranking_authorized"] is not False or result["independent_performance_verified"] is not False:
        raise ValueError("REPORT_SCOPE")
    r=base(result["state"]);r["observed_batches"]=result["observed_batches"]
    r["missing_mature_round"]=result["missing_mature_round"];r["policy_sha256"]=result["policy_sha256"]
    r["arms"]={a:{k:(s[k] if k!="round_end_mdd_pct" or s["rounds"] else None) for k in METRICS} for a,s in result["arms"].items()}
    r["regime_attribution"]=regime_attribution(result)
    r["regime_basis"]="FROZEN_OBSERVATION_TIME_SELECTED_PNL_NOT_REGIME_RETURN"
    r["round_status"]=[dict(entry_day=x["entry_day"],state=x["state"],unavailable=x["unavailable"]) for x in result["rounds"]]
    return r
def evaluate(rows,frames,sessions,now,hashes,times):
    if not rows:return empty()
    from nova_paper_evolution_portfolio import evaluate as portfolio
    try:
        return compact(portfolio(rows,frames,sessions,now,hashes,times,capital=CAPITAL))
    except Exception as e:
        return dict(base("PAPER_REPORT_BLOCKED"),observed_batches=len(rows),error_type=type(e).__name__)
