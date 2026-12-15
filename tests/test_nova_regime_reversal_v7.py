import json
from datetime import date, timedelta
import pytest
import numpy as np
import nova_regime_reversal_v7 as v7


def test_equal_rank_ties():
    assert v7.average_ranks([1, 3, 3]) == [1/3, 2.5/3, 2.5/3]


def test_adaptive_distinct_from_relative_only():
    c = {"A": (1, (3, .1, -4)), "B": (2, (2, .9, -1))}
    assert v7.choose(c) == ("A", "B")


def test_missing_feature_matched_abstention():
    assert v7.choose({"A": (1, (3, .1, -4)), "B": (1, None)}) == (None, None)
    assert v7.choose({"A": (1, (float("nan"), 1, 0))}) == (None, None)


def test_stable_tie_and_singleton():
    assert v7.choose({"B": (1, (1, 1, 0)), "A": (1, (1, 1, 0))}) == ("A", "A")
    assert v7.choose({"B": (1, (1, 1, 0))}) == ("B", "B")


def test_deduplicate_and_compare_without_outcome_selection():
    d = v7.START
    a = v7.Audit([d], {})
    a.add("KOSPI", d, "D", "A", "down_failed_break", (3, .1, -4), "resolved", np.float64(9.), np.float64(-1.))
    a.add("KOSPI", d, "D", "B", "down_failed_break", (2, .9, -1), "unknown", None, None)
    a.add("KOSPI", d, "D", "B", "down_relative_turn", (2, .9, -1), "unknown", None, None)
    q = next(r for r in a.report() if r["market"]=="KOSPI" and r["regime"]=="D")
    assert q["union"]["entries"] == 2
    assert q["baseline"]["resolved"] == 1 and q["adaptive"]["unresolved"] == 1
    assert q["matched_unknown_penalized_delta_pp"] == -109
    json.dumps(q, allow_nan=False)


def test_conflicting_duplicate_rejected():
    d = v7.START
    a = v7.Audit([d], {})
    a.add("KOSPI", d, "D", "A", "down_failed_break", (1, 1, 0), "resolved", 3., -1.)
    with pytest.raises(Exception, match="DUPLICATE_CONFLICT"):
        a.add("KOSPI", d, "D", "A", "down_relative_turn", (1, 1, 0), "resolved", 4., -1.)


def test_future_window_hides_interim_results(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("interim replay")
    monkeypatch.setattr(v7.v2, "compare", forbidden)
    days = [(date(2026,12,21)+timedelta(days=i)).strftime("%Y%m%d") for i in range(64)]
    q = v7.evaluate({}, {}, days)
    assert q["state"] == "V7_WINDOW_NOT_MATURE"
    assert q["results"] is None and q["signal_sessions_available"] == 60
    assert not q["signal_authorized"] and not q["orders_enabled"]


def test_future_scope_fixed_no_extension():
    days = [(date(2026,12,20)+timedelta(days=i)).strftime("%Y%m%d") for i in range(80)]
    signal, future = v7.scope(days)
    assert len(signal)==60 and len(future)==65
    assert signal[0]==v7.START and signal[-1]==future[59]
    assert future[-1] < days[-1]
