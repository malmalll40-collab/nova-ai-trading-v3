"""RRE V7: frozen cross-rule priority comparison, research only.

No new entry masks, no retrospective tuning, no live ranking or orders.
One candidate per market/regime/signal day in each matched research arm.
Parent per-rule cooldown remains unchanged; this is not a portfolio simulation.
"""
import json
import math
import os
from collections import defaultdict
from statistics import mean, median

import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v6 as v6
from nova_regime_reversal_v5 import PARENTS
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require
from nova_rre_exit_audit import net as trade_net

START = "20261221"
SIGNAL_SESSIONS = 60
FOLLOWUP = 5
SOURCE_COMMIT = "3ca35b362a17c6bb9bf5b2c247c6bcae07cb4427"
POLICY = dict(
    version="RRE_V7_CROSS_RULE_PRIORITY_V1",
    source_commit=SOURCE_COMMIT, start=START,
    signal_sessions=SIGNAL_SESSIONS, followup_sessions=FOLLOWUP,
    parent_policy_sha256=digest(v6.POLICY), parents=list(PARENTS),
    panel="FIXED_400_PER_MARKET", candidate_identity="market_day_regime_code",
    baseline="highest_risk_normalized_relative5",
    adaptive=["parent_rule_count", "risk_normalized_relative5",
              "signal_close_location", "negative_positive_extension_over_prior_atr"],
    equal_average_rank_weights=True, tie_break="code_ascending",
    slots_per_market_regime_day=1, missing_feature="abstain_both_for_entire_group",
    parent_cooldown_unchanged=True, cost_bps_per_side=50,
    clean="stress_net_gte_3_and_gross_mae_gt_minus5",
    unresolved_stress_sensitivity=-100, no_interim_performance=True,
    no_threshold_retuning=True, portfolio_simulation=False,
    independent_holdout_verified=False, contemporaneous_signal_log=False,
    ranking_authorized=False, signal_authorized=False, orders_enabled=False)
SAFETY = dict(ranking_authorized=False, signal_authorized=False,
              orders_enabled=False, db_write=False, provider_calls=0,
              independent_holdout_verified=False, contemporaneous_signal_log=False,
              portfolio_simulation=False, raw_symbol_identifiers_exported=False)


def scope(days):
    require(days == sorted(set(days)), "WINDOW_CALENDAR")
    future = [d for d in days if d >= START]
    return future[:SIGNAL_SESSIONS], future[:SIGNAL_SESSIONS + FOLLOWUP]


def average_ranks(values):
    """Higher is better; identical values get identical average ranks."""
    n = len(values)
    return [(sum(x < v for x in values) + (sum(x == v for x in values) + 1) / 2) / n
            for v in values]


def choose(candidates):
    """Only pre-entry fields are accepted. No outcomes are passed to this function.

    candidates: code -> (parent rule count, V6 feature tuple or None).
    """
    if not candidates:
        return None, None
    codes = sorted(candidates)
    rows = [candidates[c] for c in codes]
    require(all(n in (1, 2) for n, _ in rows), "PARENT_COUNT")
    if any(f is None or len(f) != 3 or not all(math.isfinite(x) for x in f)
           for _, f in rows):
        return None, None
    matrix = [(n, *f) for n, f in rows]
    ranks = [average_ranks(col) for col in zip(*matrix)]
    scores = [mean(col) for col in zip(*ranks)]
    baseline = min(range(len(codes)), key=lambda i: (-matrix[i][1], codes[i]))
    adaptive = min(range(len(codes)), key=lambda i: (-scores[i], codes[i]))
    return codes[baseline], codes[adaptive]


def metrics(rows):
    known = [r for r in rows if r["status"] == "resolved"]
    stress = [r["stress"] for r in known]
    n = len(rows)
    clean = sum(r["stress"] >= 3 and r["mae"] > -5 for r in known)
    return dict(entries=n, resolved=len(known), unresolved=n-len(known),
                clean_count=clean, clean_lower_bound_pct=100*clean/n if n else None,
                stress_mean_pct=mean(stress) if stress else None,
                stress_median_pct=median(stress) if stress else None,
                stress_unknown_minus100_mean_pct=(sum(stress)-100*(n-len(known)))/n if n else None,
                adverse5_count=sum(r["mae"] <= -5 for r in known))


class Audit:
    def __init__(self, signal_days, idx):
        self.days = set(signal_days)
        self.idx = idx
        self.groups = defaultdict(dict)

    def observe(self, market, code, day, rule, status, net0, mae, g, i, m):
        if day not in self.days or rule not in PARENTS:
            return
        require(status in ("resolved", "unknown", "split_boundary", "pending"), "OUTCOME_STATUS")
        f = v6.components(g, i, self.idx[market])
        stress = None
        if status == "resolved":
            e, x = float(g.open.iloc[i+1]), float(g.close.iloc[i+5])
            require(abs(trade_net(e, x, 30)-float(net0)) < 1e-9 and math.isfinite(mae), "BASELINE")
            stress = float(trade_net(e, x, 50))
        self.add(market, day, v6.TARGETS[rule], code, rule, f, status, stress, mae)

    def add(self, market, day, regime, code, rule, features, status, stress, mae):
        require(day in self.days and rule in PARENTS and v6.TARGETS[rule] == regime, "SCOPE")
        require(status in ("resolved", "unknown", "split_boundary", "pending"), "OUTCOME_STATUS")
        require((status == "resolved" and stress is not None and mae is not None
                 and math.isfinite(stress) and math.isfinite(mae)) or
                (status != "resolved" and stress is None and mae is None), "OUTCOME")
        group = self.groups[(market, day, regime)]
        facts = dict(features=features, status=status,
                     stress=float(stress) if stress is not None else None,
                     mae=float(mae) if mae is not None else None)
        if code in group:
            previous = group[code]
            require(all(previous[k] == v for k,v in facts.items()) and rule not in previous["rules"],
                    "DUPLICATE_CONFLICT")
            previous["rules"].add(rule)
        else:
            group[code] = dict(facts, rules={rule})

    def report(self):
        output = []
        for market in v2.v1.MARKETS:
            for regime in ("D", "S"):
                all_rows, baseline_rows, adaptive_rows = [], [], []
                matched_deltas = []
                group_count = missing = same = 0
                for (mk, day, reg), rows in sorted(self.groups.items()):
                    if (mk, reg) != (market, regime):
                        continue
                    group_count += 1
                    all_rows.extend(rows.values())
                    a, b = choose({c: (len(r["rules"]), r["features"]) for c,r in rows.items()})
                    if a is None:
                        require(b is None, "MATCHED_ABSTENTION")
                        missing += 1
                        continue
                    x, y = rows[a], rows[b]
                    baseline_rows.append(x)
                    adaptive_rows.append(y)
                    same += int(a == b)
                    # Conservative matched sensitivity, not a portfolio return.
                    matched_deltas.append((y["stress"] if y["status"] == "resolved" else -100) -
                                          (x["stress"] if x["status"] == "resolved" else -100))
                require(len(baseline_rows) == len(adaptive_rows) == group_count-missing, "MATCHED_SCOPE")
                u, b, a = map(metrics, (all_rows, baseline_rows, adaptive_rows))
                output.append(dict(market=market, regime=regime, candidate_days=group_count,
                    missing_feature_days=missing, matched_days=len(baseline_rows), same_pick_days=same,
                    union=u, baseline=b, adaptive=a,
                    matched_unknown_penalized_delta_pp=mean(matched_deltas) if matched_deltas else None,
                    adaptive_union_clean_capture_pct=100*a["clean_count"]/u["clean_count"] if u["clean_count"] else None))
        return output


def evaluate(frames, idx, days, *, chosen=None):
    signal, future = scope(days)
    common = dict(policy=POLICY, policy_sha256=digest(POLICY),
                  signal_sessions_available=len(signal), required_signal_sessions=SIGNAL_SESSIONS,
                  future_sessions_available=len(future), required_future_sessions=SIGNAL_SESSIONS+FOLLOWUP,
                  **SAFETY)
    if len(future) < SIGNAL_SESSIONS + FOLLOWUP:
        return dict(common, state="V7_WINDOW_NOT_MATURE", results=None)
    cutoff = future[-1]
    bounded = [d for d in days if d <= cutoff]
    keep = set(bounded)
    f = {m: q[q.day.isin(keep)].copy() for m,q in frames.items()}
    ix = {m: {d: idx[m][d] for d in bounded} for m in idx}
    audit = Audit(signal, ix)
    v2.compare(f, ix, bounded, chosen=chosen, mask_fn=v6.masks, rules=v6.RULES,
               targets=v6.TARGETS, policy=v6.POLICY, observer=audit.observe)
    return dict(common, state="V7_FIXED_WINDOW_REPLAY_COMPLETE", first_signal_day=signal[0],
                last_signal_day=signal[-1], last_outcome_day=cutoff, results=audit.report())


if __name__ == "__main__":
    try:
        dsn = os.getenv("NOVA_ATR_SOURCE_READ_DSN", "")
        require(bool(dsn), "SOURCE_CONFIGURATION")
        source = v2.v1.run(dsn, extra_evaluator=evaluate)
        q = source["reversal_v2"]
        q.update(source_archive_sha256=source["archive_sha256"],
                 missing_or_after_gap=source["missing_or_after_gap"],
                 published_through=source["published_through"])
        print(json.dumps(q, allow_nan=False), flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="V7_RESEARCH_BLOCKED", error_type=type(exc).__name__, **SAFETY)), flush=True)
        raise SystemExit(1) from None
