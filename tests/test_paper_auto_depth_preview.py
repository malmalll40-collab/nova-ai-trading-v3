from datetime import datetime
import copy
import nova_paper_auto_depth_preview as p
import nova_evolution_forward_contract as f

OPEN = "2026-12-11T09:00:00+09:00"
NOW = datetime.fromisoformat("2026-12-11T09:00:01+09:00")
SYMBOL = "005930.KS"


def round_():
    arms = {}
    for arm in f.POLICY["arms"]:
        c = dict(market="KOSPI", code="005930", receipt_sha256="a"*64,
                 observed_at="2026-12-11T08:40:00+09:00", next_open_at=OPEN,
                 reference=10000, atr=400, arm=arm)
        arms[arm] = dict(candidates=[c])
    return dict(entry_day="2026-12-11", cohort_complete=True,
                batch_digest="b"*64, arms=arms)


def book():
    return dict(symbol=SYMBOL, exchange="KRX", symbol_verified=True,
                exchange_verified=True, session_verified=True,
                quantity_shares_verified=True, price_krw_verified=True,
                source_verified=True, observed_at=NOW.isoformat(),
                reference_time=NOW.isoformat(),
                bids=[dict(price=9700, shares=100)],
                asks=[dict(price=9800, shares=3), dict(price=9900, shares=100)])


def test_auto_depth_preview_fixed_budget_and_partial_limit():
    got = p.preview_round(round_(), NOW, {SYMBOL:book()})
    a = got["arms"]["breakout_next_open"]
    b = got["arms"]["breakout_limit_half_atr"]
    assert got["slot_budget"] == 2000000
    assert a["candidates"][0]["filled"] == 103
    assert b["candidates"][0]["filled"] == 3
    assert a["preview_cost"] <= got["slot_budget"]
    assert b["preview_cost"] <= got["slot_budget"]
    assert got["orders_enabled"] is False and got["db_write"] is False
    assert got["comparison_order"] == [] and not got["actual_fill_verified"]


def test_auto_depth_preview_rejects_unverified_book():
    q = book()
    q["source_verified"] = False
    got = p.preview_round(round_(), NOW, {SYMBOL:q})
    assert all(v["candidates"][0]["state"] == "UNVERIFIED_BOOK"
               and v["preview_cost"] == 0 for v in got["arms"].values())


def test_auto_depth_preview_missing_and_stale_books():
    got = p.preview_round(round_(), NOW, {})
    assert all(v["candidates"][0]["state"] == "NO_BOOK" for v in got["arms"].values())
    q = book()
    q["reference_time"] = "2026-12-11T08:59:59+09:00"
    got = p.preview_round(round_(), NOW, {SYMBOL:q})
    assert all(v["candidates"][0]["state"] == "STALE_OR_PREORDER_BOOK"
               for v in got["arms"].values())


def test_auto_depth_preview_calendar_and_cohort_block():
    r = round_()
    r["cohort_complete"] = False
    assert p.preview_round(r, NOW, {})["state"] == "INCOMPLETE_COHORT"
    r = round_()
    assert p.preview_round(r, datetime.fromisoformat("2026-12-12T09:00:00+09:00"), {})["state"] == "OUTSIDE_ENTRY_DAY"
    t = datetime.fromisoformat("2026-12-11T09:01:01+09:00")
    got = p.preview_round(r, t, {SYMBOL:book()})
    assert all(v["candidates"][0]["state"] == "OUTSIDE_PREVIEW_WINDOW" for v in got["arms"].values())


def test_auto_depth_preview_no_observations_and_bridge(monkeypatch):
    calls = []
    def build(*args):
        calls.append(args)
        return dict(rounds=[])
    monkeypatch.setattr(p.bridge, "build", build)
    got = p.preview([], [], NOW, [], {}, {})
    assert len(calls) == 1 and got["state"] == "NO_OBSERVATION_BATCHES"
    assert got["arms"] == {} and got["provider_calls"] == 0


def test_auto_depth_preview_repeatable_no_mutation():
    r, q = round_(), book()
    before = copy.deepcopy((r,q))
    first = p.preview_round(r, NOW, {SYMBOL:q})
    assert first == p.preview_round(r, NOW, {SYMBOL:q})
    assert (r,q) == before and not first["account_mutation"]
