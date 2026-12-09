"""Deterministic research-only receipt for a complete virtual depth-entry round.

The trusted caller must independently establish source identity, native units,
exchange, calendar, actual observation clock and persistence time. Hashes bind
supplied evidence, not its truth. No retrospective recording, storage, orders,
provider calls, account mutation or automatic execution is implemented here.
"""
from datetime import datetime
from nova_paper_cloud_ledger import require, stamp, SYMBOL
import nova_evolution_forward_contract as f
import nova_paper_evolution_bridge as bridge
import nova_paper_auto_depth_preview as depth

POLICY = dict(version="PAPER_DEPTH_RECEIPT_V1", window_seconds=depth.WINDOW_SECONDS,
              slots=depth.SLOTS, bps=depth.BPS, capital=depth.CAPITAL,
              complete_cohort=True, contiguous_rounds=True,
              model="POST_OPEN_DEPTH_ONLY_NOT_FROZEN_OHLC_RESULT")
POLICY_SHA = f.digest(POLICY)
BOOK_KEYS = {"symbol", "exchange", "symbol_verified", "exchange_verified",
             "session_verified", "quantity_shares_verified", "price_krw_verified",
             "source_verified", "observed_at", "reference_time", "bids", "asks"}
VALID_STATES = {"SNAPSHOT_FULL", "SNAPSHOT_PARTIAL", "SNAPSHOT_NO_FILL", "NO_BUDGET"}


def base(state):
    return dict(state=state, virtual_only=True, orders_enabled=False,
                provider_calls=0, db_write=False, account_mutation=False,
                execution_authorized=False, performance_verified=False,
                persistence_verified=False, actual_fill_verified=False)


def freeze(rows, sessions, now, source_days, source_times, books):
    """Use only a validated current round. Never credit missing books as no-fill."""
    require(isinstance(now, datetime) and now.utcoffset() is not None, "CLOCK")
    require(isinstance(books, dict) and len(books) <= 15, "BOOK_CAP")
    v = bridge.build(rows, sessions, now, source_days, source_times)
    if not v["rounds"]:
        return base("NO_OBSERVATION_BATCHES")
    ds = f.days_checked(sessions)
    expected = ds.index(f.ANCHOR)
    for row in rows:
        if ds.index(row[0]) != expected:
            return base("MISSING_PRIOR_ROUND")
        expected += f.POLICY["step_sessions"]
    rd = v["rounds"][-1]
    if rd.get("cohort_complete") is not True:
        return base("INCOMPLETE_COHORT")
    opening = rows[-1][2]
    require(isinstance(opening, datetime) and opening.utcoffset() is not None, "OPEN_CLOCK")
    if not 0 <= (now-opening).total_seconds() <= depth.WINDOW_SECONDS:
        return base("OUTSIDE_PREVIEW_WINDOW")
    symbols = set()
    for arm in f.POLICY["arms"]:
        for c in rd["arms"][arm]["candidates"]:
            require(c["market"] in ("KOSPI","KOSDAQ"), "MARKET")
            symbol = c["code"]+(".KS" if c["market"]=="KOSPI" else ".KQ")
            require(SYMBOL.fullmatch(symbol) is not None, "SYMBOL")
            require(stamp(c["next_open_at"])==opening, "OPEN_SCOPE")
            symbols.add(symbol)
    if set(books) != symbols:
        return base("BOOK_COVERAGE_BLOCKED")
    # Reject additional fields and unverifiable native-only pilot snapshots.
    if any(not isinstance(b,dict) or set(b)!=BOOK_KEYS for b in books.values()):
        return base("BOOK_SCHEMA_BLOCKED")
    report = depth.preview_round(rd, now, books, capital=POLICY["capital"])
    if report["state"]!="DEPTH_PREVIEW_ONLY":
        return base(report["state"])
    if any(c["state"] not in VALID_STATES for a in report["arms"].values() for c in a["candidates"]):
        return base("BOOK_VALIDATION_BLOCKED")
    require(f.valid_hash(rd["batch_digest"]), "BATCH_DIGEST")
    evidence = dict(policy_sha256=POLICY_SHA, batch_digest=rd["batch_digest"],
                    entry_day=rd["entry_day"], observed_at=now.isoformat(),
                    books_sha256=f.digest(books), preview=report)
    receipt = dict(evidence, receipt_sha256=f.digest(evidence))
    return dict(base("RESEARCH_RECEIPT_READY"), receipt=receipt,
                selected_symbols=len(symbols))


def verify(receipt, rows, sessions, source_days, source_times, books):
    """Recompute exact inputs. This does not attest original persistence time."""
    try:
        if not isinstance(receipt,dict):
            return base("RECEIPT_BLOCKED")
        now=stamp(receipt["observed_at"])
        # Normalize to the original offset string for deterministic receipt replay.
        now=datetime.fromisoformat(receipt["observed_at"])
        fresh=freeze(rows,sessions,now,source_days,source_times,books)
        if fresh.get("receipt")!=receipt:
            return base("RECEIPT_BLOCKED")
        return dict(base("RECEIPT_MATCH"), receipt_sha256=receipt["receipt_sha256"])
    except (ValueError, TypeError, KeyError, OverflowError):
        return base("RECEIPT_BLOCKED")
