import copy
from itertools import product
import pytest
import nova_adaptive_multiwindow_research as amr


def sample():
    rows = []
    for m,c,g,y,r in product(amr.MARKETS,amr.COHORTS,amr.REGIMES,
                              amr.YEARS,("all_eligible",*amr.RULES)):
        base = r == "all_eligible"
        rows.append(dict(market=m,cohort=c,regime=g,year=y,rule=r,
                         known=200 if base else 100,unknown=0,excluded=0,
                         signals=200 if base else 100,
                         stress_sum=-200.0 if base else 100.0))
    return dict(state="EXPLORATORY_10_YEAR_OPPORTUNITY_RESEARCH",sessions=2450,
                first=20161128,last=20261125,independent_holdout=False,
                signal_authorized=False,rows=rows)


def test_positive_all_windows():
    out = amr.replay(sample())
    assert out["selected_cells"] == 36
    assert not out["signal_authorized"]
    assert not out["independent_holdout"]


def test_long_window_blocks_recent_positive():
    s = sample()
    for r in s["rows"]:
        if r["rule"] != "all_eligible" and r["year"] < 2023:
            r["stress_sum"] = -500.
    assert amr.replay(s)["selected_cells"] == 0


def test_future_year_does_not_change_selection():
    s = sample()
    rows = amr.validate(s)
    before = amr.choose(rows,"KOSPI","all_listed","D",2024)
    for r in s["rows"]:
        if r["year"] >= 2024:
            r["stress_sum"] = -9000.
    after = amr.choose(amr.validate(s),"KOSPI","all_listed","D",2024)
    assert before == after


def test_unknown_penalty_blocks_positive_observed():
    a = amr.aggregate([dict(known=100,unknown=2,excluded=0,stress_sum=100.)])
    b = amr.aggregate([dict(known=200,unknown=0,excluded=0,stress_sum=-200.)])
    assert a["stress"] == 1.0
    assert a["conservative"] < 0
    assert not amr.check(a,b)


def test_invalid_grid_and_counts_fail_closed():
    s = sample()
    missing = copy.deepcopy(s)
    missing["rows"].pop()
    with pytest.raises(ValueError,match="INCOMPLETE_GRID"):
        amr.validate(missing)
    s["rows"][0]["signals"] += 1
    with pytest.raises(ValueError,match="DENOMINATOR"):
        amr.validate(s)


def test_report_hash_guard(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{}")
    with pytest.raises(ValueError,match="REPORT_HASH"):
        amr.load(p)
