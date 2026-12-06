"""Offline experimental program-flow features; never a production price source.

Native quantities and amounts are retained separately from KRX reference prices.
A price mismatch quarantines the provider price and blocks verified promotion.
No transport, DB writes, trading or production signal dependencies.
"""
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
import re

def native_int(value, *, net=False):
    if type(value) not in (int, str):
        raise ValueError("NATIVE_INTEGER")
    value = str(value).strip()
    if net and re.fullmatch(r"--[0-9]{1,20}", value):
        value = value[1:]
    if not re.fullmatch(r"[+-]?[0-9]{1,20}", value):
        raise ValueError("NATIVE_INTEGER")
    number = int(value)
    if not net and number < 0:
        raise ValueError("NEGATIVE_GROSS")
    return number

def research_features(rows, reference, *, sessions, observed_at, decision_at):
    """Reference is independently sourced KRX OHLCV/turnover for exact sessions.
    Caller must establish calendar, provenance and scope separately.
    Candidate amount conversion (million KRW) is not an attestation.
    """
    if any(not isinstance(t, datetime) or t.utcoffset() is None
           for t in (observed_at, decision_at)):
        raise ValueError("CLOCK")
    if observed_at > decision_at:
        raise ValueError("LOOKAHEAD")
    days = tuple(sessions)
    if len(days) != 5 or days != tuple(sorted(set(days))) or any(
        not isinstance(d, str) or not re.fullmatch(r"[0-9]{8}", d)
        or date.fromisoformat(d).weekday() >= 5 for d in days):
        raise ValueError("SESSIONS")
    if date.fromisoformat(days[-1]) >= observed_at.astimezone(ZoneInfo('Asia/Seoul')).date():
        raise ValueError("FUTURE_SESSION")
    if not isinstance(rows, list) or len(rows) != 5 or not isinstance(reference, dict):
        raise ValueError("COVERAGE")
    if set(reference) != set(days):
        raise ValueError("REFERENCE_COVERAGE")
    by_day = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('ROW')
        d = row.get("dt")
        if d not in days or d in by_day or row.get("stex_tp") != "KRX":
            raise ValueError("DATE_OR_EXCHANGE")
        by_day[d] = row
    nets, amounts, gross, mismatches, vol_mismatches = [], [], [], [], []
    scale_checks = []
    for d in days:
        row, ref = by_day[d], reference[d]
        if not isinstance(ref, dict):
            raise ValueError('REFERENCE')
        b,s,n = (native_int(row.get("prm_"+k+"_qty"), net=k=="netprps")
                 for k in ("buy","sell","netprps"))
        ba,sa,na = (native_int(row.get("prm_"+k+"_amt"), net=k=="netprps")
                    for k in ("buy","sell","netprps"))
        if b-s != n or ba-sa != na:
            raise ValueError("ACCOUNTING")
        lo,hi,close,volume,turnover = (
            native_int(ref.get(k)) for k in ("low","high","close","volume","turnover"))
        if not (0 < lo <= close <= hi and volume > 0 and turnover > 0):
            raise ValueError("REFERENCE")
        try:
            price = abs(native_int(row.get("cur_prc"), net=True))
        except ValueError:
            price = None
        if price != close:
            mismatches.append(d)
        try:
            provider_volume = native_int(row.get("trde_qty"))
        except ValueError:
            provider_volume = None
        if provider_volume != volume:
            vol_mismatches.append(d)
        # Exact candidate-unit plausibility allowing one native amount unit of rounding.
        for qty,amt in ((b,ba),(s,sa)):
            value = amt * 1000000
            scale_checks.append(qty <= volume and value <= turnover + 1000000
                and qty*lo <= value+1000000 and qty*hi >= value-1000000)
        nets.append(n); amounts.append(na); gross.append(b+s)
    def ratio(a,b):
        return str(Decimal(a)/Decimal(b)) if b else None
    return {
        "research_only": True, "program_data_verified": False,
        "scope_independently_verified": False, "historical_availability_verified": False,
        "live_promotion_authorized": False, "orders_enabled": False,
        "observed_at": observed_at.isoformat(), "decision_at": decision_at.isoformat(),
        "price_source": "KRX_REFERENCE_ONLY",
        "provider_price_quarantined": bool(mismatches),
        "price_mismatch_sessions": mismatches, "volume_mismatch_sessions": vol_mismatches,
        "candidate_scale_consistent": all(scale_checks),
        "positive_days": sum(n>0 for n in nets),
        "native_net_qty_5d": sum(nets),
        "native_net_amount_5d": sum(amounts),
        "native_net_to_gross_5d": ratio(sum(nets),sum(gross)),
        "net_turn_positive": nets[-2] <= 0 < nets[-1],
        # Ratios across providers remain blocked until scope is independently verified.
        "cross_source_volume_ratio": None, "cross_source_turnover_ratio": None,
    }
