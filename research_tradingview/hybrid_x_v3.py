"""Hybrid X v3: PRO-preserving confirmation ablations, research only.

Rules selected after reviewed historical results. Never a forward validation or
a production trading rule. Existing frozen Signal DNA protocol is untouched.
"""
import argparse
import json
import os
import math

from research_energy_pro.historical_replay import load, top_pools, selections, PARITY
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics
from research_tradingview.hybrid_x_v2 import feature_map, self_test as v2_test

LANES = ("atr", "energy", "pro", "pro_quality", "pro_persistence",
         "pro_quality_persistence", "pro_all_positive", "pro_all_regime")
H = 5


def choose(base, days, fmap):
    out = {}
    for day in days:
        s = {k: list(base[day][k]) for k in LANES[:3]}
        s.update({k: [] for k in LANES[3:]})
        for code in s["pro"]:
            f = fmap.get((day, code))
            if not f or not all(math.isfinite(f[k]) for k in ("density", "quality", "persistence")):
                continue
            q, p, d = f["quality"] > 0, f["persistence"] > 0, f["density"] > 0
            flags = (q, p, q and p, q and p and d, q and p and d and f["regime"] is True)
            for name, flag in zip(LANES[3:], flags):
                if flag:
                    s[name].append(code)
        if any(len(v) > 2 or len(v) != len(set(v)) for v in s.values()):
            raise ValueError("cap")
        if any(not set(s[k]) <= set(s["pro"]) for k in LANES[3:]):
            raise ValueError("PRO subset")
        out[day] = s
    return out


def summarize(selected, days, bars, fee, period):
    out = {}
    for lane in LANES:
        daily = [[outcome(day, code, days, bars, H, fee) for code in selected[day][lane]] for day in period]
        rows = [r for a in daily for r in a]
        if any(r["state"] == "PENDING" for r in rows):
            raise ValueError("pending")
        m = metrics(rows)
        known = [r for r in rows if r["state"] == "KNOWN"]
        slots = 2 * len(period)
        net = sum(r["net_pct"] for r in known)
        out[lane] = dict(m, signal_days=sum(bool(a) for a in daily),
                         evaluation_days=len(period),
                         positive_known_pct=100 * sum(r["net_pct"] > 0 for r in known) / len(known) if known else None,
                         net_per_slot_unknown_zero_pct=net / slots if slots else None,
                         net_per_slot_unknown_minus100_pct=(net - 100 * m["unknown"]) / slots if slots else None,
                         adverse_per_slot_pct=100 * m["adverse_conservative"] / slots if slots else None)
    pro = out["pro"]["selected"]
    for k in LANES[3:]:
        out[k]["pro_retention_pct"] = 100 * out[k]["selected"] / pro if pro else None
        out[k]["sample_floor_met"] = out[k]["mature"] >= 30 and out[k]["signal_days"] >= 20 and out[k]["unknown_pct"] is not None and out[k]["unknown_pct"] <= 5
    return out


def run(dsn, *, snapshot=None):
    raw, ix, days = load(dsn) if snapshot is None else snapshot
    top, eligible = top_pools(raw, ix, days)
    base = selections(top, days)
    parity = dict(raw_rows=len(raw), sessions=len(days), eligible=eligible, top300=len(top))
    for key in ("atr", "energy", "pro", "exploratory_pair", "missing_pro_features"):
        parity[key] = sum(len(v[key]) for v in base.values())
    if parity != PARITY:
        raise ValueError("baseline parity")
    fmap = feature_map(raw, ix, days, top)
    selected = choose(base, days, fmap)
    codes = {c for s in selected.values() for v in s.values() for c in v}
    stocks = {d: q.to_dict("records") for d, q in raw[raw.ISU_CD.isin(codes)].groupby("BAS_DD", sort=False)}
    bars = bar_map({d: stocks.get(d, []) for d in days}, days, codes)
    early = [d for i, d in enumerate(days[:-H]) if i >= 144 and days[i+H] < "20260101"]
    late = [d for d in days[144:-H] if d >= "20260101"]
    results = {f"{fee}bps_per_side": {name: summarize(selected, days, bars, fee, ds)
               for name, ds in (("early_purged", early), ("late_2026_reviewed", late))} for fee in (30,60)}
    return dict(status="HYBRID_X_V3_EXPLORATORY_ONLY", parity=parity, results=results,
                horizon=H, slots_per_day=2, live_adoption=False, independent_holdout=False,
                prospective_receipt=False, orders_enabled=False,
                note="Fixed zero-threshold PRO subset ablations, not fitted weights. Report lost opportunities as well as precision. Missing features excluded only from new lanes. Reviewed historical periods; descriptive sample floors, not an adoption gate.")


def self_test():
    v2_test()
    day = "20260102"
    base = {day: dict(atr=["000001","000002"], energy=["000001","000002"], pro=["000001","000002"])}
    f = {(day,"000001"): dict(quality=.2,persistence=.1,density=.1,regime=True),
         (day,"000002"): dict(quality=.2,persistence=-.1,density=.1,regime=False),
         (day,"000003"): dict(quality=.2,persistence=.1,density=.1,regime=True)}
    s = choose(base,[day],f)[day]
    assert s["pro"] == base[day]["pro"] and s["pro_quality"] == s["pro"]
    assert s["pro_all_regime"] == s["pro_persistence"] == ["000001"]
    assert choose(base,[day],{})[day]["pro_quality"] == []
    f[(day,"000001")]["density"] = float("nan")
    assert choose(base,[day],f)[day]["pro_persistence"] == []
    print("HYBRID_X_V3_PRO_SUBSET_MISSING_FEATURES_OK")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    a = p.parse_args()
    if a.self_test:
        self_test()
    else:
        print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]), allow_nan=False))
