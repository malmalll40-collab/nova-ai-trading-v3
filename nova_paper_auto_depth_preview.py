"""Read-only automatic virtual entry preview from persisted evolution receipts.

This is a separate depth snapshot experiment, NOT the frozen next-open
strategy result. No broker/API, database writes, account changes or scheduler.
The trusted caller must independently verify archives, calendar, clock and
normalized books. Repeating a preview does not consume real liquidity.
"""
from datetime import datetime
from math import floor, isfinite
from zoneinfo import ZoneInfo

from nova_paper_cloud_ledger import integer, require, stamp
from nova_paper_league_rounds import _quantity
from nova_paper_depth_model import simulate
import nova_paper_evolution_bridge as bridge
import nova_evolution_forward_contract as contract

KST = ZoneInfo("Asia/Seoul")
CAPITAL = 10000000
SLOTS = 5
BPS = 30
WINDOW_SECONDS = 60


def base(state):
    return dict(state=state, virtual_only=True, orders_enabled=False,
                execution_authorized=False, signal_authorized=False,
                actual_fill_verified=False, performance_verified=False,
                provider_calls=0, db_write=False, account_mutation=False,
                comparison_order=[], arms={},
                model="POST_OPEN_DEPTH_PREVIEW_NOT_AUCTION_OR_PORTFOLIO_RETURN",
                budget_policy="FIXED_EQUAL_SLOTS_NO_REUSE")


def preview_round(round_, now, books, *, capital=CAPITAL):
    """Internal adapter; round_ must originate from the validated bridge."""
    require(isinstance(now, datetime) and now.utcoffset() is not None, "CLOCK")
    require(integer(capital, 100000, 10**12), "CAPITAL")
    require(isinstance(books, dict) and len(books) <= 15, "BOOK_CAP")
    require(isinstance(round_, dict), "ROUND")
    if round_.get("cohort_complete") is not True:
        return base("INCOMPLETE_COHORT")
    if round_.get("entry_day") != now.astimezone(KST).date().isoformat():
        return base("OUTSIDE_ENTRY_DAY")
    require(set(round_["arms"]) == set(contract.POLICY["arms"]), "ARMS")
    budget = capital // SLOTS
    report = base("DEPTH_PREVIEW_ONLY")
    report.update(entry_day=round_["entry_day"], slot_budget=budget,
                  batch_digest=round_["batch_digest"])
    for arm in contract.POLICY["arms"]:
        candidates = round_["arms"][arm]["candidates"]
        require(isinstance(candidates, list) and len(candidates) <= SLOTS, "POSITION_CAP")
        seen = set()
        items = []
        for c in candidates:
            require(c["arm"] == arm and c["market"] in ("KOSPI", "KOSDAQ")
                    and contract.valid_hash(c["receipt_sha256"]), "CANDIDATE")
            symbol = c["code"] + (".KS" if c["market"] == "KOSPI" else ".KQ")
            require(symbol not in seen, "DUPLICATE_SYMBOL")
            seen.add(symbol)
            item = dict(symbol=symbol, receipt_sha256=c["receipt_sha256"],
                        virtual_only=True, state="NO_BOOK", filled=0, notional=0, fee=0)
            op = stamp(c["next_open_at"])
            require(stamp(c["observed_at"]) < op, "OBSERVATION_CLOCK")
            if op.astimezone(KST).date().isoformat() != round_["entry_day"]:
                raise ValueError("ENTRY_SCOPE")
            if not 0 <= (now-op).total_seconds() <= WINDOW_SECONDS:
                item["state"] = "OUTSIDE_PREVIEW_WINDOW"
            elif symbol in books:
                book = books[symbol]
                limit = None
                if arm == "breakout_limit_half_atr":
                    ref, atr = c["reference"], c["atr"]
                    require(isfinite(ref) and isfinite(atr) and ref > 0 and atr > 0, "ATR")
                    limit = floor(ref - .5 * atr)
                    if not integer(limit, 1, 100000000):
                        item["state"] = "INVALID_LIMIT"
                        items.append(item)
                        continue
                # First validate the entire book using the existing model.
                check = simulate(symbol=symbol, side="buy", quantity=1, limit=limit,
                                 created_at=op.isoformat(), now=now.isoformat(), book=book, bps=BPS)
                item["state"] = check["state"]
                if check["filled"]:
                    # Use the highest displayed eligible price for conservative
                    # whole-share sizing, not the best ask or future price.
                    eligible = [v["price"] for v in book["asks"]
                                if limit is None or v["price"] <= limit]
                    qty = _quantity(budget, max(eligible), BPS)
                    if qty == 0:
                        item["state"] = "NO_BUDGET"
                    else:
                        sim = simulate(symbol=symbol, side="buy", quantity=qty, limit=limit,
                                       created_at=op.isoformat(), now=now.isoformat(), book=book, bps=BPS)
                        require(sim["notional"]+sim["fee"] <= budget, "BUDGET")
                        item.update(state=sim["state"], requested=qty, filled=sim["filled"],
                                    notional=sim["notional"], fee=sim["fee"], levels=sim["levels"])
            items.append(item)
        total = sum(x["notional"]+x["fee"] for x in items)
        require(total <= capital, "CAPITAL")
        report["arms"][arm] = dict(initial_capital=capital, preview_cost=total,
                                   unallocated_cash=capital-total, candidates=items)
    return report


def preview(rows, sessions, now, source_days, source_times, books, *, capital=CAPITAL):
    """Validate stored observations with existing bridge before any preview."""
    validated = bridge.build(rows, sessions, now, source_days, source_times)
    if not validated["rounds"]:
        return base("NO_OBSERVATION_BATCHES")
    return preview_round(validated["rounds"][-1], now, books, capital=capital)
