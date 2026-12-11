"""Annual multi-window research gate on a pinned aggregate report.
Not a raw archive validator, trading selector, or independent holdout.
"""
import argparse
import hashlib
import json
import math
from itertools import product
from pathlib import Path

MARKETS = ("KOSPI", "KOSDAQ")
REGIMES = ("A", "D", "S")
COHORTS = ("all_listed", "fixed_2016")
RULES = ("range_breakout", "ema_reclaim", "volume_reversal",
         "compressed_breakout", "lower_wick_reclaim", "higher_floor")
WINDOWS = (1, 3, 5, 7)
YEARS = tuple(range(2017, 2027))
REVIEW = (2024, 2025, 2026)
REPORT_SHA = "fad0228e21a101d8efe3d262a181f38eb803ff0afdbfc34a25294a20c22bec31"
MIN_KNOWN = 100
MIN_COVERAGE = .95


def aggregate(rows):
    k = sum(r["known"] for r in rows)
    u = sum(r["unknown"] for r in rows)
    s = sum(r["stress_sum"] for r in rows)
    return dict(known=k, unknown=u, excluded=sum(r["excluded"] for r in rows),
                coverage=k/(k+u) if k+u else None,
                stress=s/k if k else None,
                conservative=(s-100*u)/(k+u) if k+u else None)


def check(candidate, baseline):
    return (candidate["known"] >= MIN_KNOWN and baseline["known"] >= MIN_KNOWN
            and candidate["coverage"] >= MIN_COVERAGE
            and baseline["coverage"] >= MIN_COVERAGE
            and candidate["conservative"] > 0
            and candidate["conservative"] > baseline["conservative"])


def validate(report):
    if (report.get("state") != "EXPLORATORY_10_YEAR_OPPORTUNITY_RESEARCH"
        or report.get("sessions") != 2450 or report.get("first") != 20161128
        or report.get("last") != 20261125
        or report.get("independent_holdout") is not False
        or report.get("signal_authorized") is not False):
        raise ValueError("REPORT_SCOPE")
    expected = set(product(MARKETS, COHORTS, REGIMES, YEARS, ("all_eligible", *RULES)))
    rows = {}
    for row in report["rows"]:
        key = tuple(row[x] for x in ("market","cohort","regime","year","rule"))
        if key not in expected or key in rows:
            raise ValueError("ROW_IDENTITY")
        for name in ("known","unknown","excluded","signals"):
            if type(row[name]) is not int or row[name] < 0:
                raise ValueError("COUNTS")
        if row["signals"] != sum(row[k] for k in ("known","unknown","excluded")):
            raise ValueError("DENOMINATOR")
        v = row["stress_sum"]
        if type(v) not in (int,float) or not math.isfinite(v) or (not row["known"] and v != 0):
            raise ValueError("OUTCOMES")
        rows[key] = row
    if rows.keys() != expected:
        raise ValueError("INCOMPLETE_GRID")
    for (m,c,g,y,r), row in rows.items():
        base = rows[m,c,g,y,"all_eligible"]
        if any(row[k] > base[k] for k in ("known","unknown","excluded","signals")):
            raise ValueError("CANDIDATE_SCOPE")
    return rows


def choose(rows, m, c, g, year):
    checks = []
    for rule in RULES:
        detail = {}
        for w in WINDOWS:
            years = range(year-w,year)
            a = aggregate([rows[m,c,g,y,rule] for y in years])
            base = aggregate([rows[m,c,g,y,"all_eligible"] for y in years])
            detail[str(w)] = dict(candidate=a,baseline=base,passed=check(a,base))
        checks.append(dict(rule=rule,windows=detail,
                           passed=all(v["passed"] for v in detail.values())))
    eligible = [v for v in checks if v["passed"]]
    selected = min(eligible,key=lambda v:(-v["windows"]["1"]["candidate"]["conservative"],v["rule"]))["rule"] if eligible else None
    return selected, checks


def replay(report):
    rows = validate(report)
    trace = []
    for m,c,g,y in product(MARKETS,COHORTS,REGIMES,REVIEW):
        selected, checks = choose(rows,m,c,g,y)
        trace.append(dict(market=m,cohort=c,regime=g,year=y,
                          selected=selected,checks=checks,
                          evaluation=aggregate([rows[m,c,g,y,selected]]) if selected else None))
    return dict(state="ADAPTIVE_MULTIWINDOW_RESEARCH_ONLY",windows=list(WINDOWS),
                selected_cells=sum(v["selected"] is not None for v in trace),
                abstained_cells=sum(v["selected"] is None for v in trace),
                trace=trace,source_raw_verified_by_module=False,
                adjusted_prices_verified=False,calendar_independently_verified=False,
                independent_holdout=False,portfolio_simulation=False,
                signal_authorized=False,ranking_authorized=False,orders_enabled=False)


def load(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != REPORT_SHA:
        raise ValueError("REPORT_HASH")
    return json.loads(raw)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("report")
    a = p.parse_args()
    print(json.dumps(replay(load(a.report)), allow_nan=False))
