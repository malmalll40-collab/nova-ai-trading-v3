"""Run four frozen historical diagnostics with one verified archive load.

No persistent raw cache, new signal, database write, or forward-proof claim.
Each lane receives its own frame copies to prevent cross-lane mutations.
"""
import argparse
import json
import os
from unittest.mock import patch

from research_energy_pro.historical_replay import load
from research_tradingview import matched_comparison, hybrid_x, hybrid_x_v2, signal_dna

LANES = (
    ("matched_comparison", matched_comparison.run),
    ("hybrid_x", hybrid_x.run),
    ("hybrid_x_v2", hybrid_x_v2.run),
    ("signal_dna", signal_dna.run),
)


def run(dsn, *, loader=None, lanes=None):
    loader = load if loader is None else loader
    lanes = LANES if lanes is None else lanes
    raw, ix, days = loader(dsn)
    results = {}
    reference = None
    for name, lane in lanes:
        result = lane(None, snapshot=(raw.copy(deep=True), ix.copy(deep=True), list(days)))
        if reference is None:
            reference = result["parity"]
        elif reference != result["parity"]:
            raise ValueError("cross-lane baseline parity")
        if result.get("live_adoption") is not False or result.get("orders_enabled") is not False:
            raise ValueError("research-only safety flags")
        results[name] = result
    return {
        "status": "SHARED_HISTORICAL_DIAGNOSTICS_ONLY",
        "archive_loads": 1,
        "parity": reference,
        "results": results,
        "live_adoption": False,
        "independent_holdout": False,
        "prospective_receipt": False,
        "orders_enabled": False,
        "note": "One logical verified input load, not one SQL query. Reviewed historical periods only; no measured transfer saving or prospective superiority claim.",
    }


def self_test():
    import pandas as pd
    calls = []
    def loader(dsn):
        calls.append(dsn)
        return pd.DataFrame({"value": [1]}), pd.DataFrame({"close": [2]}), ["20260101"]
    def first(dsn, *, snapshot):
        assert dsn is None
        raw, ix, days = snapshot
        raw.loc[0, "value"] = 99
        ix.loc[0, "close"] = 99
        days.append("changed")
        return {"parity": {"rows": 1}, "live_adoption": False, "orders_enabled": False}
    def second(dsn, *, snapshot):
        raw, ix, days = snapshot
        assert raw.loc[0, "value"] == 1 and ix.loc[0, "close"] == 2
        assert days == ["20260101"]
        return {"parity": {"rows": 1}, "live_adoption": False, "orders_enabled": False}
    report = run("dummy", loader=loader, lanes=(("first", first), ("second", second)))
    assert calls == ["dummy"] and report["archive_loads"] == 1
    assert list(report["results"]) == ["first", "second"]
    def mismatch(dsn, *, snapshot):
        return dict(second(dsn, snapshot=snapshot), parity={"rows": 2})
    try:
        run("dummy", loader=loader, lanes=(("first", first), ("bad", mismatch)))
    except ValueError as exc:
        assert str(exc) == "cross-lane baseline parity"
    else:
        raise AssertionError("parity mismatch accepted")
    # Provided input must bypass all lane-level database loaders.
    for module in (matched_comparison, hybrid_x, hybrid_x_v2, signal_dna):
        with patch.object(module, "load", side_effect=AssertionError("unexpected archive load")):
            with patch.object(module, "top_pools", side_effect=ValueError("snapshot reached")):
                try:
                    module.run(None, snapshot=loader("fixture"))
                except ValueError as exc:
                    assert str(exc) == "snapshot reached"
                else:
                    raise AssertionError("snapshot not used")
        module.self_test()
    print("Shared replay self-test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]), ensure_ascii=False, allow_nan=False))
