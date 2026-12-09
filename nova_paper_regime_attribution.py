"""Selected portfolio attribution by frozen observation-time regime.

No regime-specific capital/return claim: allocations share an arm's cash.
Only settled rounds count. Reconcile selected outcomes with aggregate ledger.
"""
from nova_paper_cloud_ledger import integer, require
from nova_evolution_forward_contract import POLICY
from nova_evolution_forward_outcomes import REGIMES


def empty():
    return {a:{r:dict(selected=0, filled=0, wins=0, no_fill=0, no_fill_rounded=0,
                       no_budget=0, pnl_krw=0, fees_krw=0, win_pct=None)
               for r in REGIMES} for a in POLICY["arms"]}


def summarize(result):
    arms = empty()
    for round_ in result["rounds"]:
        if round_["state"] != "SETTLED_RESEARCH":
            continue
        for arm in POLICY["arms"]:
            for v in round_["arms"][arm]["outcomes"]:
                require(v["regime"] in REGIMES, "REGIME")
                s = arms[arm][v["regime"]]
                s["selected"] += 1
                state = v["status"]
                if state in ("no_fill", "no_fill_rounded"):
                    s[state] += 1
                elif state == "filled":
                    q = v["quantity"]
                    require(integer(q, 0, 1000000), "QUANTITY")
                    if not q:
                        s["no_budget"] += 1
                        continue
                    pnl, fees = v["pnl"], v["fees"]
                    require(type(pnl) is int and integer(fees, 0, 10**12), "PNL")
                    s["filled"] += 1
                    s["wins"] += pnl > 0
                    s["pnl_krw"] += pnl
                    s["fees_krw"] += fees
                else:
                    raise ValueError("SETTLED_OUTCOME")
    for arm, regimes in arms.items():
        t = result["arms"][arm]
        for key in ("filled", "wins", "no_fill", "no_fill_rounded", "no_budget"):
            require(sum(s[key] for s in regimes.values()) == t[key], "ATTRIBUTION_COUNT")
        require(sum(s["pnl_krw"] for s in regimes.values()) == t["cash"]-result["initial_capital"], "ATTRIBUTION_PNL")
        require(sum(s["fees_krw"] for s in regimes.values()) == t["fees"], "ATTRIBUTION_FEES")
        for s in regimes.values():
            require(s["selected"] == sum(s[k] for k in ("filled", "no_fill", "no_fill_rounded", "no_budget")), "ATTRIBUTION_COVERAGE")
            s["win_pct"] = 100*s["wins"]/s["filled"] if s["filled"] else None
    return arms
