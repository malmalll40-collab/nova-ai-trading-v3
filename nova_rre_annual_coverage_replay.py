"""Offline long-history RRE V2–V4 replay. No DB, provider or live changes.
Historical reuse; the older cohort differs from the recent 800-stock cohort.
"""
import argparse
import json
import nova_rebound_annual_archive as archive
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v3 as v3
import nova_regime_reversal_v4 as v4
from nova_paper_cloud_ledger import require


def run(root):
    days, index, frames, counts = archive.load(root, panel_size=100)
    require(len(days) == 1721 and days[0] == "20161128" and
            days[-1] == "20231124", "ANNUAL_COVERAGE")
    idx = {m: dict(zip(q.day, q.close)) for m, q in index.groupby("market")}
    results = {}
    for version, module in (("v2", v2), ("v3", v3), ("v4", v4)):
        policy = dict(module.POLICY, panel="ANNUAL_FIXED_100_PER_MARKET",
                      independent_holdout=False)
        kwargs = {}
        if version == "v4":
            audit = v4.Audit()
            kwargs["observer"] = audit.observe
        result = v2.compare(frames, idx, days, mask_fn=module.masks,
                            rules=module.RULES, targets=module.TARGETS,
                            policy=policy, calendar_cap=2500, **kwargs)
        if version == "v4":
            robustness = audit.report(result["results"])
            # The original gate covers 2024–2026, not this older cohort.
            robustness.pop("annual_gates", None)
            robustness["annual_gate_applicable"] = False
            result["robustness"] = robustness
        results[version] = result
    return dict(state="ANNUAL_RRE_REPLAY_RESEARCH_ONLY",
                first_day=days[0], last_day=days[-1], sessions=len(days),
                source_pins=archive.PINS, raw_counts=counts, results=results,
                separate_recent_cohort=True, uniform_ten_year_panel=False,
                independent_calendar_verified=False,
                adjusted_prices_verified=False, independent_holdout=False,
                ranking_authorized=False, signal_authorized=False,
                orders_enabled=False, provider_calls=0, db_write=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--annual-root", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.annual_root), allow_nan=False), flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="ANNUAL_RRE_REPLAY_BLOCKED",
                              error_type=type(exc).__name__,
                              signal_authorized=False, orders_enabled=False)),
              flush=True)
        raise SystemExit(1) from None
